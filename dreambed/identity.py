"""Identities, revocable credentials and role-based access.

Each campus runs its own issuer (Ed25519). A credential binds a holder key to a pseudonym and a role for a limited time;
revocation is a ledger transaction, so every campus enforces it without asking the issuer. The credential is pseudonymous,
not anonymous: the class is the plug-in point for delegatable anonymous credentials.
"""
import base64, json, os, time
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
from .common import *

ROLES = {                                              # role -> permitted actions
    "customer": {"order"}, "operator": {"print", "machine", "anneal", "pick", "transport", "measure", "pause", "cancel", "status"},
    "orchestrator": {"print", "machine", "anneal", "pick", "transport", "measure", "pause", "cancel", "status", "upload"},
    "inspector": {"measure", "status", "rate"}, "maintainer": {"firmware", "status"}, "issuer": {"revoke"}, "validator": {"vote"}}


class Key:
    def __init__(s, raw=None): s.k = Ed25519PrivateKey.from_private_bytes(raw) if raw else Ed25519PrivateKey.generate(); s.pub = s.k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    def raw(s): return s.k.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())
    def sign(s, o): return base64.b64encode(s.k.sign(canon(o))).decode()


_pk = {}
def check(pub, o, sig):
    try:
        if pub not in _pk: _pk[pub] = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub))
        _pk[pub].verify(base64.b64decode(sig), canon(o)); return True
    except (InvalidSignature, ValueError, TypeError): return False


def provision(cfg):
    """Create issuers, node keys and device secrets for one run. Private keys stay in <runtime>/secrets (mode 700)."""
    d = f"{run_dir(cfg)}/secrets"; os.makedirs(d, 0o700, exist_ok=True); pub = {}
    names = [f"ca-{s}" for s in sites(cfg)] + [f"node-{s}" for s in sites(cfg)] + ["cloud"] + [f"operator-{s}" for s in sites(cfg)] + ["customer"]
    for n in names: k = Key(); open(f"{d}/{n}.key", "wb").write(k.raw()); pub[n] = k.pub
    for ds in cfg["devices"].values():
        for x in ds: open(f"{d}/{x['name']}", "w").write(os.urandom(16).hex())
    json.dump(pub, open(f"{cfg['runtime_dir']}/pub.json", "w"))
    for n, role, s in [("cloud", "orchestrator", cfg["cloud_site"]), ("customer", "customer", cfg["cloud_site"])] + [(f"operator-{s}", "operator", s) for s in sites(cfg)]:
        json.dump(issue(cfg, s, pub[n], role), open(f"{d}/{n}.cred", "w"))


def key(cfg, n): return Key(open(f"{cfg['runtime_dir']}/secrets/{n}.key", "rb").read())
def cred(cfg, n): return json.load(open(f"{cfg['runtime_dir']}/secrets/{n}.cred"))
def pubs(cfg): return json.load(open(f"{cfg['runtime_dir']}/pub.json"))


def issue(cfg, site, holder, role, ttl=86400):
    c = dict(iss=site, holder=holder, nym=sha(holder + site)[:16], role=role, exp=time.time() + ttl, id=os.urandom(8).hex()); return dict(c=c, sig=key(cfg, f"ca-{site}").sign(c))


class Verifier:
    def __init__(s, cfg): s.p = pubs(cfg); s.revoked = set()
    def allow(s, req, action, now=None):
        """req = {body, sig, cred}: signature by the holder, valid credential, not revoked, role permits the action."""
        c = req["cred"]["c"]; now = now or time.time()
        if not check(s.p.get(f"ca-{c['iss']}", ""), c, req["cred"]["sig"]): return "bad credential"
        if c["exp"] < now: return "credential expired"
        if c["id"] in s.revoked: return "credential revoked"
        if action not in ROLES.get(c["role"], ()): return f"role {c['role']} may not {action}"
        return None if check(c["holder"], req["body"], req["sig"]) else "bad signature"


def signed(k, cr, body): return dict(body=body, sig=k.sign(body), cred=cr)
