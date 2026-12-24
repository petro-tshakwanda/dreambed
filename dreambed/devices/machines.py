"""Post-processing, handling and inspection equipment."""
import asyncio, socketserver, struct, sys
from .base import *


class CNC(Device):
    """Milling machine with an MTConnect agent. MTConnect is read-only, so cycle start is a separate endpoint, as on real cells."""
    def main(self):
        self.st, self.tool, self.spin, self.prog = "READY", 1, 0, ""
        def cycle(r):
            q = r.json()
            if self.st != "READY": return 409, {"error": "not ready"}
            def go():
                self.st, self.prog = "ACTIVE", q["program"]; self.spin = 9000; self.wait(240); m, a = self.phys.get(f"part-{q['part']}")
                if m: m["finish"] = 1.6; self.phys.put(f"part-{q['part']}", m)
                self.spin = 0; self.st = "READY"
            threading.Thread(target=go, daemon=True).start(); return 202, {"ok": True}
        def current(r):
            t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            return 200, (f'<?xml version="1.0"?><MTConnectStreams xmlns="urn:mtconnect.org:MTConnectStreams:1.8"><Header sender="{self.name}" creationTime="{t}" version="1.8"/><Streams><DeviceStream name="{self.name}"><ComponentStream component="Controller">'
                f'<Events><Execution dataItemId="exec" timestamp="{t}">{self.st}</Execution><Program dataItemId="pgm" timestamp="{t}">{self.prog}</Program></Events><Samples><SpindleSpeed dataItemId="s1" timestamp="{t}">{self.spin}</SpindleSpeed></Samples></ComponentStream></DeviceStream></Streams></MTConnectStreams>').encode(), "text/xml"
        self.every(1, lambda: self.telemetry(state=self.st, spindle=self.spin, vib=round(abs(self.rng.normal(.6 if self.spin else .03, .05)), 3)))
        serve(self.ip, 7878, {("GET", "/current"): current, ("POST", "/cycle"): cycle}, "telemetry")


class PLC(Device):
    """Annealing furnace behind Modbus/TCP. Holding registers 0 set point, 1 minutes, 2 start; input registers 0 temperature, 1 state."""
    def main(self):
        self.hr = [0] * 16; self.temp = 23.; self.st = 0; D_ = self
        def proc():
            while True:
                if self.hr[2] == 1 and self.st == 0:
                    self.st, self.hr[2] = 1, 0; sp = self.hr[0]
                    while self.temp < sp - 1: self.temp += (sp + 15 - self.temp) * .08; self.wait(15)
                    self.wait(self.hr[1] * 60); self.st = 0
                elif self.temp > 24: self.temp += (23 - self.temp) * .1
                time.sleep(.1)
        threading.Thread(target=proc, daemon=True).start()
        class H(socketserver.BaseRequestHandler):
            def handle(s):
                while True:
                    h = s.request.recv(7, socket.MSG_WAITALL)
                    if len(h) < 7: return
                    tid, _, ln, unit = struct.unpack(">HHHB", h); p = s.request.recv(ln - 1, socket.MSG_WAITALL); fc = p[0]
                    if fc in (3, 4): a, n = struct.unpack(">HH", p[1:5]); src = D_.hr if fc == 3 else [int(D_.temp * 10), D_.st]; v = src[a:a + n]; r = struct.pack(">BB", fc, 2 * len(v)) + b"".join(struct.pack(">H", x) for x in v) if len(v) == n else bytes([fc | 128, 2])
                    elif fc == 6: a, v = struct.unpack(">HH", p[1:5]); D_.hr[a] = v; r = p[:5]
                    elif fc == 16: a, n, _b = struct.unpack(">HHB", p[1:6]); D_.hr[a:a + n] = struct.unpack(f">{n}H", p[6:6 + 2 * n]); r = p[:5]
                    else: r = bytes([fc | 128, 1])
                    s.request.sendall(struct.pack(">HHHB", tid, 0, len(r) + 1, unit) + r)
        self.every(1, lambda: self.telemetry(state=("IDLE", "ACTIVE")[self.st], temp=round(self.temp + self.rng.normal(0, .4), 1), setpoint=self.hr[0]))
        socketserver.ThreadingTCPServer.allow_reuse_address = True; socketserver.ThreadingTCPServer((self.ip, 502), H).serve_forever()


class LPBF(Device):
    """Metal laser powder-bed machine with an OPC UA information model. Representative of the class, not of one product."""
    def main(self):
        self.s = dict(State="Idle", Layer=0, Oxygen=.08, LaserPower=0., MeltPoolTemp=23., Job=""); self.every(1, lambda: self.telemetry(state=self.s["State"], layer=self.s["Layer"], o2=round(self.s["Oxygen"], 4), laser=self.s["LaserPower"], melt=round(self.s["MeltPoolTemp"], 1))); asyncio.run(self.ua())
    async def ua(self):
        from asyncua import Server as UA, ua, uamethod
        s = UA(); await s.init(); s.set_endpoint(f"opc.tcp://{self.ip}:4840/dream"); s.set_security_policy([ua.SecurityPolicyType.NoSecurity]); ix = await s.register_namespace("urn:dream:lpbf"); o = await s.nodes.objects.add_object(ix, "LPBF"); V = {k: await o.add_variable(ix, k, v) for k, v in self.s.items()}
        async def build(job, layers):
            self.s.update(State="Active", Job=job)
            for l in range(layers):
                self.s.update(Layer=l, LaserPower=float(self.rng.normal(195, 2)), MeltPoolTemp=float(self.rng.normal(1650, 25)), Oxygen=float(abs(self.rng.normal(.08, .01)))); await asyncio.sleep(40 / self.speed)
            self.phys.put(f"part-{job}", dict(job=job, printer=self.name, x=float(36 * (1 + self.rng.normal(0, .001))), y=float(36 * (1 + self.rng.normal(0, .001))), finish=9.)); self.s.update(State="Idle", LaserPower=0., MeltPoolTemp=23.)
        @uamethod
        async def start(parent, job, layers):
            if self.s["State"] != "Idle": return False
            self.s["State"] = "Active"; asyncio.get_running_loop().create_task(build(job, int(layers))); return True
        await o.add_method(ix, "StartBuild", start, [ua.Argument.scalar(ua.NodeIds.String), ua.Argument.scalar(ua.NodeIds.Int64)], [ua.Argument.scalar(ua.NodeIds.Boolean)])
        async with s:
            while True:
                for k, v in V.items(): await v.write_value(self.s[k])
                await asyncio.sleep(.5)


class Robot(Device):
    """Four-axis arm with a line protocol. Like the vendor servers in the field it reports queue length, not completion."""
    def main(self):
        import queue; q = queue.Queue(); self.moves = 0; self.pos = [0., 0., 0.]; me = self
        def mover():
            while True:
                l = q.get(); a = {t[0]: float(t[1:]) for t in l.split()[1:]}
                if l.startswith(("G0", "G28")): me.moves += 1; me.wait(20); me.pos = [a.get(k, 0.) for k in "XYZ"]
                else: me.wait(1)
        threading.Thread(target=mover, daemon=True).start()
        class H(socketserver.StreamRequestHandler):
            def handle(s):
                for l in s.rfile:
                    l = l.decode().strip()
                    if l == "S12": s.wfile.write(f"S12 K{q.qsize()}\n".encode())
                    elif l: q.put(l); s.wfile.write(b"ok\n")
        self.every(1, lambda: self.telemetry(state="ACTIVE" if q.qsize() else "READY", x=self.pos[0], y=self.pos[1], z=self.pos[2], moves=self.moves))
        socketserver.ThreadingTCPServer.allow_reuse_address = True; socketserver.ThreadingTCPServer((self.ip, 5000), H).serve_forever()


class AGV(Device):
    """Transport vehicle: VDA 5050-style orders and state over MQTT."""
    def main(self):
        self.pos, self.oid, self.bat, self.busy = "dock", "", 96., False
        def order(o):
            if self.busy: return
            def go():
                self.busy, self.oid = True, o["orderId"]
                for n in o["nodes"]: self.wait(25); self.pos = n["nodeId"]; self.bat -= .2; self.st()
                self.busy = False; self.st()
            threading.Thread(target=go, daemon=True).start()
        self.on_order = order; self.every(1, self.st); threading.Event().wait()
    def st(self): self.telemetry(state="ACTIVE" if self.busy else "READY", lastNodeId=self.pos, orderId=self.oid, battery=round(self.bat, 1), driving=self.busy)


class CMM(Device):
    """Coordinate measuring cell."""
    def main(self):
        def measure(r):
            m, _ = self.phys.get(f"part-{r.json()['part']}")
            if not m: return 404, {"error": "no part on the table"}
            self.wait(60); return 200, dict(x=round(m["x"] + self.rng.normal(0, .01), 3), y=round(m["y"] + self.rng.normal(0, .01), 3), Ra=round(m["finish"] * self.rng.uniform(.95, 1.05), 2))
        self.every(1, lambda: self.telemetry(state="READY")); serve(self.ip, 8080, {("POST", "/measure"): measure}, "telemetry")


if __name__ == "__main__": dict(cnc=CNC, plc=PLC, lpbf=LPBF, robot=Robot, agv=AGV, cmm=CMM)[sys.argv[2]](sys.argv[1]).main()
