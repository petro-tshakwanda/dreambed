"""FFF printer: Marlin-like executor behind an OctoPrint-compatible REST API, so a twin cannot tell it from real hardware."""
import re, sys
from .base import *
from .. import process as pr


class Printer(Device):
    def __init__(self, name):
        super().__init__(name); self.M = pr.MODELS[self.spec["model"]]; self.files = {}; self.st = "Operational"; self.job = None; self.prog = 0.0; self.layer = -1
        self.T = dict(tool0=[23., 0.], bed=[23., 0.]); self.fault = {}; self.cancel = self.paused = False; self.starts = 0
        self.fw = "dream-fw-1.4.2"; self.every(1, self.report); self.every(.2, self.heat)

    # --- physics
    def heat(self):
        dt = .2 * self.speed; hot = self.fault.get("overheat", 0)
        for k, tau in (("tool0", 40), ("bed", 90)):
            cur, tgt = self.T[k]; goal = (tgt or 23) + (hot if k == "tool0" and tgt else 0); self.T[k][0] = goal + (cur - goal) * np.exp(-dt / tau)

    def report(self):
        self.telemetry(state=self.st, hot=round(self.T["tool0"][0] + self.rng.normal(0, .3), 2), hot_target=self.T["tool0"][1], bed=round(self.T["bed"][0] + self.rng.normal(0, .15), 2),
                       bed_target=self.T["bed"][1], progress=round(self.prog, 3), layer=self.layer, job=self.job or "", vib=round(abs(self.rng.normal(.35 if self.st == "Printing" else .02, .04)) + self.fault.get("vibration", 0), 3))

    def run(self, fname):
        g = self.files[fname].decode(errors="replace"); L = pr.parse(g); self.starts += 1; tgt = lambda c, d: float((re.search(rf"^{c} S(\d+)", g, re.M) or [0, d])[1])
        self.st, self.job, self.prog, self.layer, self.cancel = "Printing", fname, 0., -1, False; self.T["tool0"][1], self.T["bed"][1] = tgt("M109", self.M["hot"]), tgt("M190", self.M["bed"])
        log("print_start", dev=self.name, file=fname, layers=len(L)); first = None
        while (abs(self.T["tool0"][0] - self.T["tool0"][1] - self.fault.get("overheat", 0)) > 2 or abs(self.T["bed"][0] - self.T["bed"][1]) > .5) and not self.cancel: time.sleep(.05)
        for l, (seg, travel) in enumerate(L):
            if len(seg) == 0: continue
            f = self.fault; on = l >= f.get("from_layer", 0); kw = dict(rng=self.rng, noise=self.M["flow"]); strings = 0
            if on and "flow" in f: kw["flow"] = f["flow"]
            if on and "shift" in f: kw["dx"] = f["shift"]
            if on and "void" in f: x, y, w = f["void"]; kw["keep"] = lambda X, Y: (abs(X - x) > w / 2) | (abs(Y - y) > w / 2)
            if on and "strings" in f: strings = f["strings"]
            sc = self.M["speed"] / 60; T = pr.layer_time(seg, travel, sc); t0 = time.monotonic()
            while time.monotonic() - t0 < T / self.speed or self.paused:
                if self.cancel: break
                self.prog = (l + min(1, (time.monotonic() - t0) * self.speed / T)) / len(L); time.sleep(.02)
            if self.cancel: break
            dep = pr.raster(seg, **kw); area = dep.sum() / max(1, pr.raster(seg).sum()); fed = seg[:, 4].sum() * min(1, area) * (1 + self.rng.normal(0, .004))
            E = pr.layer_energy(T * (1 + self.rng.normal(0, .003)), fed, self.T["tool0"][0], self.T["bed"][0]); im, _ = pr.photograph(dep, self.M["look"], self.rng, strings)
            self.layer = l; self.phys.put(self.name, dict(printer=self.name, job=fname, layer=l, layers=len(L), t=time.time(), energy=E, seconds=T), image=im, dep=dep.astype(np.uint8))
            if l == 0: first = dep
        ok = not self.cancel; self.T["tool0"][1] = self.T["bed"][1] = 0.
        if ok:                                              # the part leaves the printer as a physical object
            ex = np.argwhere(first); k = 1 + self.rng.normal(0, .0015); self.phys.put(f"part-{fname}", dict(job=fname, printer=self.name, x=float((np.ptp(ex[:, 1]) + 1) * pr.PX * k), y=float((np.ptp(ex[:, 0]) + 1) * pr.PX * k), finish=6.3))
        self.prog = 1.0 if ok else self.prog; self.st = "Operational"; log("print_end", dev=self.name, file=fname, ok=ok); self.job = None if not ok else self.job

    # --- OctoPrint REST API (the subset the edge adapter uses)
    def auth(self, r): return r.headers.get("X-Api-Key") == self.key
    def api(self):
        J = lambda f: (lambda r: f(r) if self.auth(r) else (403, {"error": "You don't have the permission"}))
        def upload(r):
            b = r.headers["Content-Type"].split("boundary=")[1].encode(); part = next(p for p in r.body.split(b"--" + b) if b'name="file"' in p); h, d = part.split(b"\r\n\r\n", 1)
            n = re.search(rb'filename="([\w.\-]+)"', h)[1].decode(); self.files[n] = d[:-2]; return 201, {"files": {"local": {"name": n, "origin": "local"}}, "done": True}
        def select(r):
            n = r.path.rsplit("/", 1)[1]; c = r.json()
            if n not in self.files: return 404, {"error": "file not found"}
            if self.st != "Operational": return 409, {"error": "printer is busy"}
            if c.get("print"): self.st = "Starting"; threading.Thread(target=self.run, args=(n,), daemon=True).start()
            return 204, b""
        def job(r):
            c = r.json()
            if self.st not in ("Printing", "Starting", "Paused"): return 409, {"error": "no active job"}
            if c["command"] == "cancel": self.cancel = True
            elif c["command"] == "pause": self.paused = c.get("action", "pause") != "resume"; self.st = "Paused" if self.paused else "Printing"
            return 204, b""
        fl = lambda: dict(text=self.st, flags=dict(operational=True, ready=self.st == "Operational", printing=self.st in ("Printing", "Starting"), paused=self.st == "Paused", error=False))
        return {("GET", "/api/version"): J(lambda r: (200, dict(api="0.1", server="1.10.2-emu", text="OctoPrint (DREAMBED emulator)", firmware=self.fw))),
                ("GET", "/api/printer"): J(lambda r: (200, dict(state=fl(), temperature={k: dict(actual=round(v[0], 1), target=v[1]) for k, v in self.T.items()}))),
                ("GET", "/api/job"): J(lambda r: (200, dict(job=dict(file=dict(name=self.job)), progress=dict(completion=self.prog * 100), state=self.st, starts=self.starts))),
                ("POST", "/api/files/local"): J(upload), ("POST", "/api/files/local/*"): J(select), ("POST", "/api/job"): J(job),
                ("POST", "/emu/fault"): self.set_fault}
    def set_fault(self, r): self.fault = r.json(); return 200, {"fault": self.fault}       # emulator only: physical fault injection


if __name__ == "__main__":
    p = Printer(sys.argv[1]); serve(p.ip, 5000, p.api(), "telemetry")
