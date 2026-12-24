"""Observation equipment: layer camera, clamp power meter, environment node."""
import sys
from .base import *

PAD_KB = 200                              # emulated size of a raw layer image; the pixels the models use are 96 x 96


class Camera(Device):
    def main(self):
        seen = {}; self.shots = 0; pad = os.urandom(PAD_KB * 1024)
        def look():
            for p in self.spec["watch"]:
                m, a = self.phys.get(p)
                if not m or seen.get(p) == (m["job"], m["layer"], m["t"]): continue
                seen[p] = (m["job"], m["layer"], m["t"]); h = {"X-Meta": json.dumps(dict(cam=self.name, printer=p, job=m["job"], layer=m["layer"], t=m["t"]))}; im = a["image"].tobytes(); h["X-Mac"] = seal(self.key, dict(h=sha(im), m=h["X-Meta"]))
                try: http("POST", self.edge, 8000, "/qc/layer", im + pad, "media", 5, h); self.shots += 1
                except OSError as e: seen.pop(p); log("camera_retry", error=str(e))
        self.every(1, lambda: self.telemetry(state="READY", shots=self.shots)); self.every(.1, look); threading.Event().wait()


class Power(Device):
    """Side channel for supervisory monitoring: energy per layer, 0.5 % meter noise."""
    def main(self):
        seen = {}
        def clamp():
            for p in self.spec["watch"]:
                m, _ = self.phys.get(p)
                if m and seen.get(p) != m["t"]: seen[p] = m["t"]; self.telemetry(state="READY", printer=p, job=m["job"], layer=m["layer"], energy=round(m["energy"] * (1 + self.rng.normal(0, .005)), 1))
        self.every(.1, clamp); self.every(1, lambda: self.telemetry(state="READY")); threading.Event().wait()


class Env(Device):
    def main(self): self.every(1, lambda: self.telemetry(state="READY", temp=round(self.rng.normal(23, .2), 2), rh=round(self.rng.normal(28, .5), 1), pm25=round(abs(self.rng.normal(6, 1)), 1))); threading.Event().wait()


if __name__ == "__main__": dict(camera=Camera, power=Power, env=Env)[sys.argv[2]](sys.argv[1]).main()
