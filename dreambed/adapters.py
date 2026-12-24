"""Edge-side drivers: one class per machine protocol. OctoPrint works unchanged against a physical printer."""
import json, re, socket, struct, time
from .common import *


class OctoPrint:
    """REST driver for FFF printers. host/port/key come from the inventory, so real hardware is a configuration change."""
    def __init__(s, host, port, key): s.h, s.p, s.k = host, port, {"X-Api-Key": key}
    def _(s, m, path, b=None, h=None, t=5): return http(m, s.h, s.p, path, b, "control", t, {**s.k, **(h or {})})
    def ready(s): c, r = s._("GET", "/api/printer"); return c == 200 and r["state"]["flags"]["ready"]
    def upload(s, name, data):
        b = b"dreambed7f3a"; body = b"--" + b + b'\r\nContent-Disposition: form-data; name="file"; filename="' + name.encode() + b'"\r\nContent-Type: application/octet-stream\r\n\r\n' + data + b"\r\n--" + b + b"--\r\n"
        return s._("POST", "/api/files/local", body, {"Content-Type": "multipart/form-data; boundary=" + b.decode()}, 15)[0] == 201
    def start(s, name): return s._("POST", f"/api/files/local/{name}", {"command": "select", "print": True})[0] == 204
    def job(s): return s._("GET", "/api/job")[1]
    def cancel(s): return s._("POST", "/api/job", {"command": "cancel"})[0] == 204
    def pause(s, on=True): return s._("POST", "/api/job", {"command": "pause", "action": "pause" if on else "resume"})[0] == 204


class MTConnect:
    def __init__(s, host): s.h = host
    def state(s): return re.search(r"<Execution[^>]*>(\w+)<", http("GET", s.h, 7878, "/current", slice_="control", raw=True)[1].decode())[1]
    def cycle(s, program, part): return http("POST", s.h, 7878, "/cycle", dict(program=program, part=part), "control")[0] == 202


class Modbus:
    def __init__(s, host, port=502): s.a = (host, port); s.t = 0
    def _(s, pdu):
        s.t = (s.t + 1) & 0xFFFF
        with mark(socket.socket(), "control") as k:
            k.settimeout(3); k.connect(s.a); k.sendall(struct.pack(">HHHB", s.t, 0, len(pdu) + 1, 1) + pdu); h = k.recv(7, socket.MSG_WAITALL); r = k.recv(struct.unpack(">H", h[4:6])[0] - 1, socket.MSG_WAITALL)
        if r[0] & 128: raise ValueError(f"modbus exception {r[1]}")
        return r
    def inputs(s, a, n): r = s._(struct.pack(">BHH", 4, a, n)); return list(struct.unpack(f">{n}H", r[2:]))
    def write(s, a, v): s._(struct.pack(">BHH", 6, a, v))


class RobotLine:
    def __init__(s, host): s.a = (host, 5000)
    def move(s, points, timeout=20):
        """Completion evidence: a dwell is queued behind the motion, so the queue empties only when the motion is over."""
        with mark(socket.socket(), "control") as k:
            k.settimeout(3); k.connect(s.a); f = k.makefile("rwb")
            for p in points: f.write(("G0 X%g Y%g Z%g\n" % tuple(p)).encode()); f.flush(); f.readline()
            f.write(b"G4 P1\n"); f.flush(); f.readline(); end = time.time() + timeout; seen = False
            while time.time() < end:
                f.write(b"S12\n"); f.flush(); q = int(f.readline().split(b"K")[1]); seen |= q > 0
                if seen and q == 0: return True
                time.sleep(.05)
        return None


class LPBFUA:
    def __init__(s, host): s.u = f"opc.tcp://{host}:4840/dream"
    def _(s, f):
        from asyncua.sync import Client
        with Client(s.u, timeout=6) as c: ix = c.get_namespace_index("urn:dream:lpbf"); return f(c.nodes.objects.get_child_from_string(f"{ix}:LPBF"), ix)
    def state(s): return s._(lambda o, i: o.get_child_from_string(f"{i}:State").read_value())
    def start(s, job, layers):
        r = s._(lambda o, i: o.call_method(o.get_child_from_string(f"{i}:StartBuild").nodeid, job, layers)); return bool(r[0] if isinstance(r, (list, tuple)) else r)
