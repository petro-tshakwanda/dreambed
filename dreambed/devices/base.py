"""What every device shares: site MQTT session, signed telemetry, access to the physical channel."""
import hashlib, hmac, json, os, threading, time
import numpy as np
import paho.mqtt.client as mqtt
from ..common import *
from ..process import Phys


def secret(cfg, name): return open(f"{cfg['runtime_dir']}/secrets/{name}").read().strip()
def seal(key, body): return hmac.new(key.encode(), canon(body), hashlib.sha256).hexdigest()[:32]


class Device:
    def __init__(self, name):
        self.cfg = load(); self.name = name; self.site, self.spec = find_device(self.cfg, name); self.ip = dev_ip(self.cfg, self.site, self.spec)
        self.edge = edge_ip(self.cfg, self.site); self.key = secret(self.cfg, name); self.phys = Phys(self.cfg); self.speed = float(self.cfg["time_scale"])
        self.rng = np.random.default_rng(int(sha(name)[:8], 16) ^ int(os.environ.get("DREAMBED_SEED", 0))); self.seq = int(time.time() * 1000); self.lock = threading.Lock(); self.on_order = None
        c = self.mq = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=name); c.username_pw_set(name, self.key); c.reconnect_delay_set(.5, 3)
        c.on_connect = lambda cl, *a: cl.subscribe(f"dream/{self.site}/{name}/order", 1); c.on_message = lambda cl, u, m: self.on_order and self.on_order(json.loads(m.payload))
        c.connect_async(self.edge, 1883, keepalive=10); c.loop_start()

    def telemetry(self, **v):
        """Authenticated, replay-protected sample: the MAC covers a strictly increasing sequence number and the source time."""
        with self.lock: self.seq += 1; b = dict(dev=self.name, seq=self.seq, t=time.time(), v=v)
        self.mq.publish(f"dream/{self.site}/{self.name}/telemetry", json.dumps({**b, "mac": seal(self.key, b)}), qos=0)

    def every(self, period, f):
        def loop():
            while True:
                try: f()
                except Exception as e: log("device_error", dev=self.name, error=repr(e))
                time.sleep(period * self.rng.uniform(.95, 1.05))
        threading.Thread(target=loop, daemon=True).start()

    def wait(self, machine_seconds): time.sleep(machine_seconds / self.speed)
