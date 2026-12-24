"""Unit tests that need neither root nor a network."""
import asyncio, os, subprocess, sys, time
import numpy as np, pytest
from dreambed import common, identity, ledger, pathd, process as pr, qc, semantic, slicing_env, supply


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = common.load(); c["runtime_dir"] = str(tmp_path); identity.provision(c); return c


def test_addresses_and_links():
    c = common.load(); assert common.edge_ip(c, "nmsu") == "10.2.0.10"; assert common.site_of_ip(c, "10.4.1.2") == "ntu"
    d = {s: common.link_params(c, "re", s)["delay_ms"] for s in c["sites"]}; assert d["unm"] < d["nmt"] < d["nmsu"] and d["ntu"] < d["nmsu"]
    n = [x["name"] for v in c["devices"].values() for x in v]; assert len(n) == len(set(n)) == 35


def test_coupon_roundtrip():
    L = pr.parse(pr.coupon(36, 5, 8)); assert len(L) == 8; r = pr.raster(L[0][0]); w = np.argwhere(r); assert abs((np.ptp(w[:, 1]) + 1) * pr.PX - 36) <= 1
    v = pr.raster(L[0][0], keep=lambda X, Y: (abs(X - 24) > 4) | (abs(Y - 24) > 4)); assert 200 < r.sum() - v.sum() < 330


def test_verifiable_inference():
    q = qc.quantise(qc.init(1)); X, _ = qc.dataset(["ender3"], 2, 0); s, t = qc.infer(q, X); assert qc.verify(q, X, s, t); r = np.random.default_rng(0)
    for _ in range(50): b = dict(t); b["a"] = t["a"].copy(); b["a"][r.integers(len(X)), r.integers(qc.HID)] += 1; assert not qc.verify(q, X, s, b)
    s2 = s.copy(); s2[0, 0] += 1; assert not qc.verify(q, X, s2, t)


def test_credentials(cfg):
    v = identity.Verifier(cfg); k, c = identity.key(cfg, "operator-nmt"), identity.cred(cfg, "operator-nmt"); r = identity.signed(k, c, {"x": 1})
    assert v.allow(r, "print") is None and "may not" in v.allow(r, "order"); assert v.allow({**r, "body": {"x": 2}}, "print") == "bad signature"
    assert v.allow(identity.signed(identity.key(cfg, "customer"), c, {"x": 1}), "print") == "bad signature"; assert v.allow(r, "print", time.time() + 1e6) == "credential expired"; v.revoked.add(c["c"]["id"]); assert v.allow(r, "print") == "credential revoked"


def test_contracts():
    s = ledger.State(["a", "b", "c", "d"]); n = [0]
    def ap(org, **b): n[0] += 1; return s.apply(dict(id=str(n[0]), b=dict(org=org, t=0, **b)), n[0])
    assert ap("a", type="rate", subject="a", dim="quality", v=1, job="j") == "self rating"; assert ap("a", type="rate", subject="b", dim="quality", v=1, job="j") == "ok"; assert ap("a", type="rate", subject="b", dim="quality", v=1, job="j") == "duplicate rating"
    assert s.score("b", "quality")["score"] > .5; assert ap("a", type="register", name="fw", hash="1") == "ok" and ap("b", type="register", name="fw", hash="2") == "already registered"
    ap("a", type="propose", change=dict(type="register", name="fw", hash="2")); p = str(n[0]); ap("b", type="vote", proposal=p); assert s.reg["fw"]["hash"] == "1"; ap("c", type="vote", proposal=p); assert s.reg["fw"]["hash"] == "2"


def test_quorum(cfg):
    n = ledger.Node(cfg, "unm"); assert (len(n.V), n.q) == (4, 3); assert ledger.Node(cfg, "unm", "central").q == 1


def test_forged_commit_is_refused(cfg):
    a = ledger.Node(cfg, "unm"); b = dict(h=1, prev="", app=a.st.digest(), t=0, by="unm", txs=[]); i = common.sha(common.canon(b)); vote = lambda f, signer: {**(m := dict(k="pc", h=1, r=0, id=i, f=f)), "s": identity.key(cfg, f"node-{signer}").sign(m)}
    a.adopt(dict(id=i, block=b, r=0, cert=[vote("unm", "unm"), vote("nmsu", "nmsu"), vote("nmt", "nmsu")])); assert a.h == 1            # third signature is false
    a.adopt(dict(id=i, block=b, r=0, cert=[vote("unm", "unm"), vote("unm", "unm"), vote("nmsu", "nmsu")])); assert a.h == 1            # a vote counts once
    a.adopt(dict(id=i, block=b, r=0, cert=[vote(s, s) for s in ("unm", "nmsu", "nmt")])); assert a.h == 2


def test_spf_loop_free():
    r = np.random.default_rng(0); S = ["unm", "nmsu", "nmt", "ntu"]
    for _ in range(300):
        db = {a: {"l": {b: {"control": float(r.uniform(1, 60))} for b in S if b != a and r.random() > .35}} for a in S}
        for s in S:
            for d, (c, fh) in pathd.spf(db, s, "control").items():
                x, hops = s, 0
                while x != d: x = pathd.spf(db, x, "control")[d][1]; hops += 1; assert hops < 5


def test_semantic_gate():
    t = {"p": dict(v=dict(state="Operational", hot=250., job="J1"), seq=1, t=0.)}; g = semantic.build(t, {"p": "printer"}); assert len(semantic.query(g, semantic.CQ["jobs_with_hot_nozzle"])) == 1; assert semantic.query(g, semantic.CQ["idle_printers"]) == [["urn:dream:p"]]
    for bad in ("DELETE WHERE { ?s ?p ?o }", "CLEAR ALL", "SELECT * WHERE { SERVICE <http://x> { ?s ?p ?o } }"):
        with pytest.raises(Exception): semantic.query(g, bad)
    assert len(g) > 5


def test_models_run():
    assert len(slicing_env.evaluate(slicing_env.static, 2)) == 2; a = supply.simulate("twin", 0, days=20, seed=1); assert a["n"] > 50 and a["mean"] > 5


def test_dreamlink_compiles(tmp_path): subprocess.run(["gcc", "-O2", "-Wall", "-Werror", "-o", str(tmp_path / "d"), f"{common.ROOT}/src/dreamlink/dreamlink.c"], check=True)
