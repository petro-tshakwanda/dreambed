"""Shared helpers: configuration, addressing, shell, slice-marked sockets, small HTTP client/server."""
import copy, hashlib, json, math, os, socket, subprocess, threading, time
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join(ROOT, "config", "testbed.yaml")


def load(path=None):
    cfg = yaml.safe_load(open(path or os.environ.get("DREAMBED_CONFIG", DEFAULT_CONFIG)))
    over = os.environ.get("DREAMBED_SET", "")          # e.g. "fabric.mode=ospf,time_scale=120"
    for kv in filter(None, over.split(",")):
        k, v = kv.split("=", 1); d = cfg; ks = k.split(".")
        for p in ks[:-1]: d = d[p]
        d[ks[-1]] = yaml.safe_load(v)
    return cfg


def sites(cfg): return list(cfg["sites"])
def sid(cfg, s): return cfg["sites"][s]["id"]
def lan(cfg, s): return f"10.{sid(cfg, s)}.0.0/16"
def gw_ip(cfg, s): return f"10.{sid(cfg, s)}.0.1"
def edge_ip(cfg, s): return f"10.{sid(cfg, s)}.0.10"
def hmi_ip(cfg, s): return f"10.{sid(cfg, s)}.0.30"
def cloud_ip(cfg): return f"10.{sid(cfg, cfg['cloud_site'])}.0.20"
def dev_ip(cfg, s, d): return f"10.{sid(cfg, s)}.1.{d['n']}"
def site_of_ip(cfg, ip): return next((s for s in cfg["sites"] if sid(cfg, s) == int(ip.split('.')[1])), None)


def find_device(cfg, name):
    for s, ds in cfg["devices"].items():
        for d in ds:
            if d["name"] == name: return s, d
    raise KeyError(name)


def haversine_km(a, b):
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"]); dl = math.radians(b["lon"] - a["lon"])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def link_params(cfg, u, s):
    """Emulated access link of site s on underlay u: base values, then per-site overrides."""
    U = copy.deepcopy(cfg["underlays"][u]); U.update(U.pop("site", {}).get(s, {}))
    if "delay_ms" not in U:
        U["delay_ms"] = haversine_km(cfg["sites"][s], U["hub"]) * U["route_factor"] * 0.005 + U["equipment_ms"]
    return {k: U.get(k, d) for k, d in dict(rate_mbit=50, delay_ms=1, jitter_ms=0, loss=0, burst=1, buf_ms=100).items()}


def sh(cmd, check=True, **kw):
    r = subprocess.run(cmd, shell=isinstance(cmd, str), capture_output=True, text=True, **kw)
    if check and r.returncode: raise RuntimeError(f"{cmd}\n{r.stdout}{r.stderr}")
    return r.stdout


def run_dir(cfg): os.makedirs(cfg["runtime_dir"], exist_ok=True); return cfg["runtime_dir"]


def link_ctl(cfg, msg):
    """Send one command to dreamlink (see src/dreamlink/dreamlink.c)."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM); me = f"{run_dir(cfg)}/lc-{os.getpid()}-{threading.get_ident()}"
    try:
        s.bind(me); s.settimeout(2); s.sendto(msg.encode(), f"{cfg['runtime_dir']}/dreamlink.sock"); r = s.recv(512).decode()
    finally:
        s.close(); os.path.exists(me) and os.unlink(me)
    if r.startswith("error"): raise RuntimeError(r)
    return r


# ------------------------------------------------------------------ slices
DSCP = {"control": 46, "telemetry": 18, "media": 34, "best": 0}


def mark(sock, slice_):
    """Put a socket into a slice: the DSCP is what the fabric classifies on."""
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_TOS, DSCP[slice_] << 2); return sock


class _Conn(HTTPConnection):
    def __init__(self, host, port, timeout, slice_): super().__init__(host, port, timeout=timeout); self.slice_ = slice_

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM); mark(self.sock, self.slice_)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.sock.settimeout(self.timeout); self.sock.connect((self.host, self.port))


def http(method, host, port, path, body=None, slice_="best", timeout=5, headers=None, raw=False):
    """One request. Returns (status, parsed JSON or bytes). Raises OSError when the peer cannot be reached."""
    c = _Conn(host, port, timeout, slice_); h = dict(headers or {})
    if body is not None and not isinstance(body, (bytes, bytearray)):
        body = json.dumps(body).encode(); h.setdefault("Content-Type", "application/json")
    try:
        c.request(method, path, body, h); r = c.getresponse(); d = r.read()
        return r.status, (d if raw else (json.loads(d) if d else None))
    finally: c.close()


class Server(ThreadingHTTPServer):
    daemon_threads = True; request_queue_size = 128; allow_reuse_address = True


def serve(ip, port, routes, slice_="control", block=True):
    """routes: {("GET", "/path"): f(request)->(status, json|bytes[, content-type])}. A key ending in '*' matches a prefix."""
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *a): pass
        def _go(self):
            mark(self.connection, slice_); self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            n = int(self.headers.get("Content-Length") or 0); self.body = self.rfile.read(n) if n else b""
            p = self.path.split("?")[0]; f = routes.get((self.command, p))
            if not f: f = next((g for (m, k), g in routes.items() if m == self.command and k.endswith("*") and p.startswith(k[:-1])), None)
            try: r = f(self) if f else (404, {"error": "not found"})
            except (KeyError, ValueError, TypeError) as e: r = (400, {"error": f"{type(e).__name__}: {e}"})
            st, b, ct = r if len(r) == 3 else (*r, "application/json")
            if not isinstance(b, (bytes, bytearray)): b = json.dumps(b).encode()
            self.send_response(st); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        do_GET = do_POST = do_PUT = do_DELETE = _go
        def json(self): return json.loads(self.body or b"{}")
    s = Server((ip, port), H)
    if block: s.serve_forever()
    threading.Thread(target=s.serve_forever, daemon=True).start(); return s


def sha(b): return hashlib.sha256(b if isinstance(b, (bytes, bytearray)) else b.encode()).hexdigest()
def canon(o): return json.dumps(o, sort_keys=True, separators=(",", ":")).encode()


def log(kind, **kw): print(json.dumps({"t": round(time.time(), 4), "kind": kind, **kw}), flush=True)
