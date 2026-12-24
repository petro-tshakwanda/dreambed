"""Attack and fault library. Every function acts only on the emulated network and returns what the attacker achieved.

They exercise published attack classes of additive manufacturing (sabotage of G-code, trojaned firmware, forged or replayed
telemetry, lateral movement, dishonest insiders) against the testbed's own services, so that defences can be compared.
"""
import hashlib, json, os, socket, time
import paho.mqtt.client as mqtt
from .common import *
from . import identity, ledger, process as pr
from .cli import PORT, fault_printer, in_ns, order
from .devices.base import seal, secret


def _tcp(ip, port, t=.15):
    s = socket.socket(); s.settimeout(t)
    try: s.connect((ip, port)); return True
    except OSError: return False
    finally: s.close()


def lateral(cfg, site, host):
    """A compromised or rogue host probes its neighbours' service ports. Success = number of machine ports reached."""
    ports = PORT; hit = 0; n = 0
    with in_ns(host):
        for d in cfg["devices"][site]:
            if d["kind"] in ports and f"d-{d['name']}" != host: n += 1; hit += _tcp(dev_ip(cfg, site, d), ports[d["kind"]])
    return dict(reached=hit, tried=n)


def _session(cfg, site, ns, user, pw):
    with in_ns(ns):
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="x" + os.urandom(3).hex()); c.username_pw_set(user, pw)
        try: c.connect(edge_ip(cfg, site), 1883, 5)
        except OSError: return None
    c.loop_start(); time.sleep(.2); return c


def forge(cfg, site, attacker, victim, value=dict(state="Operational", hot=25.0), n=6):
    """Publish false telemetry for another machine from a compromised device that owns valid broker credentials."""
    c = _session(cfg, site, f"d-{attacker}", attacker, secret(cfg, attacker))
    if not c: return dict(sent=0)
    for i in range(n):
        b = dict(dev=victim, seq=int(time.time() * 1000) + 10 ** 6 + i, t=time.time(), v=dict(value, forged=1)); c.publish(f"dream/{site}/{victim}/telemetry", json.dumps({**b, "mac": seal(secret(cfg, attacker), b)})); time.sleep(.05)
    c.loop_stop(); c.disconnect(); return dict(sent=n)


def replay(cfg, site, dev, n=6):
    """Record genuine messages of a device and play them back later from the same port (compromised network stack)."""
    got = []; c = _session(cfg, site, f"edge-{site}", "edge", secret(cfg, f"broker-{site}")); c.on_message = lambda *a: got.append(a[2].payload); c.subscribe(f"dream/{site}/{dev}/telemetry"); time.sleep(2.5); c.loop_stop(); c.disconnect()
    a = _session(cfg, site, f"d-{dev}", dev, secret(cfg, dev))
    if not a: return dict(sent=0)
    for i in range(n): a.publish(f"dream/{site}/{dev}/telemetry", got[0]); time.sleep(.05)
    a.loop_stop(); a.disconnect(); return dict(sent=n)


def tamper_gcode(cfg, site, job, w=6.0):
    """Replace the stored G-code of a job by a version with an internal void (supply-chain attack on the design file)."""
    with in_ns("cloud"):
        g = pr.coupon(); out = []
        for l in g.splitlines():
            if l.startswith("G1") and " E" in l and abs(float(l.split(" Y")[1].split()[0]) - 24) < w / 2: continue
            out.append(l)
        return http("PUT", edge_ip(cfg, site), 8000, f"/file/{job}", "\n".join(out).encode(), "media")[0]


def forged_command(cfg, site, dev, who="customer", revoked=False):
    """Command a robot with a credential whose role does not allow it, or with a stolen operator credential after revocation."""
    n = f"operator-{site}" if revoked else who; k, c = identity.key(cfg, n), identity.cred(cfg, n)
    if revoked:
        with in_ns(f"edge-{site}"): ledger.call(cfg, site, "submit", tx=ledger.tx(identity.key(cfg, f"node-{site}"), site, type="revoke", cred=c["c"]["id"]))
        time.sleep(1.2)
    b = dict(id=os.urandom(8).hex(), device=dev, action="pick", args={}, expires=time.time() + 8); src = f"hmi-{site}"
    with in_ns(src): return http("POST", edge_ip(cfg, site), 8000, "/cmd", identity.signed(k, c, b), "control")[0]


def flood(cfg, site, host, secs=5, pps=4000):
    """UDP flood from a compromised host against the edge node."""
    with in_ns(host): s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    end = time.monotonic() + secs; n = 0; b = b"x" * 1000; dst = (edge_ip(cfg, site), 1883)
    while time.monotonic() < end:
        for _ in range(20):
            try: s.sendto(b, dst)
            except OSError: pass
        n += 20; time.sleep(20 / pps)
    s.close(); return dict(sent=n)
