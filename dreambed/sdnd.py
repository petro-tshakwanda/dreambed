"""Campus SDN controller (OpenFlow 1.3, os-ken). One instance per campus, so a WAN partition never removes local control.

Table 0  admission   port quarantine, source-address binding, ARP
Table 1  policy      who may talk to whom; the slice (DSCP) of device traffic is set here, never trusted from the device
Table 2  forwarding  local hosts by address, everything else to the gateway

Northbound API: one JSON object per connection on <runtime>/sdn-<site>.sock
  {"op":"quarantine","host":"nmt-k1"} {"op":"release","host":..} {"op":"stats"} {"op":"denied"}
"""
import json, os, sys, time
from os_ken.base import app_manager
from os_ken.controller import ofp_event
from os_ken.controller.handler import CONFIG_DISPATCHER, DEAD_DISPATCHER, MAIN_DISPATCHER, set_ev_cls
from os_ken.lib import hub
from os_ken.lib.packet import ethernet, ipv4, packet, tcp, udp
from os_ken.ofproto import ofproto_v1_3
from dreambed.common import *
from dreambed.topo import hosts

SITE = os.environ.get("DREAMBED_SITE", "unm")
POLICY = os.environ.get("DREAMBED_POLICY", "zero-trust")      # or "flat": a conventional shop-floor LAN, for ablation
EDGE_TCP = {"device": [1883, 8000], "hmi": [8000], "gw": [8000, 7000, 5300]}  # broker, edge API, ledger peer port, measurement


class CampusController(app_manager.OSKenApp):
    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *a, **k):
        super().__init__(*a, **k); self.cfg = load(); self.dp = None; self.denied = {}; self.recent = []; self.stats = []; self.quar = {}
        self.H = {(n[2:] if n.startswith("d-") else n): dict(netns=n, ip=ip, port=of, role=role) for n, ip, of, role in hosts(self.cfg, SITE)}
        self.by_port = {h["port"]: n for n, h in self.H.items()}
        self.kind = {d["name"]: d["kind"] for d in self.cfg["devices"].get(SITE, [])}
        hub.spawn(self.api); hub.spawn(self.poll)

    # --- OpenFlow helpers
    def flow(self, table, prio, match, inst, cookie=0, cmd=None):
        o, p = self.dp.ofproto, self.dp.ofproto_parser
        self.dp.send_msg(p.OFPFlowMod(datapath=self.dp, table_id=table, priority=prio, match=p.OFPMatch(**match), instructions=inst, cookie=cookie,
                                      command=o.OFPFC_ADD if cmd is None else cmd, out_port=o.OFPP_ANY, out_group=o.OFPG_ANY))

    def go(self, table, acts=()):
        p, o = self.dp.ofproto_parser, self.dp.ofproto
        return ([p.OFPInstructionActions(o.OFPIT_APPLY_ACTIONS, list(acts))] if acts else []) + [p.OFPInstructionGotoTable(table)]

    def out(self, port, n=65535):
        p, o = self.dp.ofproto_parser, self.dp.ofproto; return [p.OFPInstructionActions(o.OFPIT_APPLY_ACTIONS, [p.OFPActionOutput(port, n)])]

    @set_ev_cls(ofp_event.EventOFPSwitchFeatures, CONFIG_DISPATCHER)
    def connected(self, ev):
        self.dp = ev.msg.datapath; o, p = self.dp.ofproto, self.dp.ofproto_parser; self.flow(0, 0, {}, [], cmd=o.OFPFC_DELETE)
        for t in (0, 1, 2): self.flow(t, 0, {}, [], cmd=o.OFPFC_DELETE)
        for n, h in self.H.items():
            pt, ip = h["port"], h["ip"]
            if h["role"] == "gw": self.flow(0, 10, dict(in_port=pt), self.go(1)); self.flow(0, 20, dict(in_port=pt, eth_type=0x806), self.out(o.OFPP_NORMAL))
            else:
                self.flow(0, 20, dict(in_port=pt, eth_type=0x806, arp_spa=ip), self.out(o.OFPP_NORMAL))
                self.flow(0, 10, dict(in_port=pt, eth_type=0x800, ipv4_src=ip), self.go(1))
            self.flow(2, 10, dict(eth_type=0x800, ipv4_dst=ip), self.out(pt))
        self.flow(2, 1, {}, self.out(self.H[f"gw-{SITE}"]["port"]))
        if POLICY == "flat": self.flow(0, 5, {}, self.go(1)); self.flow(1, 1, {}, self.go(2))
        else: self.zero_trust()
        for t in (0, 1): self.flow(t, 0, {}, self.out(o.OFPP_CONTROLLER, 128))            # table miss: drop and report
        for n in list(self.quar): self.quarantine(n)
        log("sdn_ready", site=SITE, policy=POLICY)

    def zero_trust(self):
        p = self.dp.ofproto_parser; edge, gw = self.H[f"edge-{SITE}"], self.H[f"gw-{SITE}"]; cl = self.H.get("cloud")
        def pair(a, b, port, slice_=None):
            """a may open TCP to b:port; replies are allowed back. slice_ overrides the DSCP in the a->b direction."""
            m = dict(eth_type=0x800, ip_proto=6); acts = [p.OFPActionSetField(ip_dscp=DSCP[slice_])] if slice_ else []
            self.flow(1, 50, dict(m, in_port=a["port"], ipv4_dst=b["ip"], tcp_dst=port), self.go(2, acts))
            self.flow(1, 50, dict(m, in_port=b["port"], ipv4_dst=a["ip"], tcp_src=port), self.go(2))
        for n, h in self.H.items():
            if h["role"] == "device":
                for q in EDGE_TCP["device"]: pair(h, edge, q, "media" if self.kind[n] == "camera" else "telemetry")
                self.flow(1, 40, dict(eth_type=0x800, ip_proto=6, in_port=edge["port"], ipv4_dst=h["ip"]), self.go(2))   # edge drives the device
                self.flow(1, 40, dict(eth_type=0x800, ip_proto=6, in_port=h["port"], ipv4_dst=edge["ip"], tcp_flags=(0x10, 0x10)), self.go(2))
            elif h["role"] == "hmi": pair(h, edge, 8000)
        for h in [edge] + ([cl] if cl else []): self.flow(1, 30, dict(eth_type=0x800, in_port=h["port"]), self.go(2))      # trusted hosts may leave
        for h, ports in [(edge, EDGE_TCP["gw"])] + ([(cl, [9000, 5300])] if cl else []):
            for q in ports: self.flow(1, 30, dict(eth_type=0x800, ip_proto=6, in_port=gw["port"], ipv4_dst=h["ip"], tcp_dst=q), self.go(2))
            self.flow(1, 29, dict(eth_type=0x800, ip_proto=6, in_port=gw["port"], ipv4_dst=h["ip"], tcp_flags=(0x10, 0x10)), self.go(2))
            self.flow(1, 29, dict(eth_type=0x800, ip_proto=17, in_port=gw["port"], ipv4_dst=h["ip"], udp_dst=5300), self.go(2))  # measurement port
            self.flow(1, 28, dict(eth_type=0x800, ip_proto=1, in_port=gw["port"], ipv4_dst=h["ip"]), self.go(2))

    def quarantine(self, n):
        h = self.H[n]; self.quar[n] = time.time()
        self.flow(0, 100, dict(in_port=h["port"]), []); self.flow(2, 100, dict(eth_type=0x800, ipv4_dst=h["ip"]), [])
        self.dp.send_msg(self.dp.ofproto_parser.OFPBarrierRequest(self.dp))

    def release(self, n):
        h = self.H[n]; self.quar.pop(n, None); c = self.dp.ofproto.OFPFC_DELETE_STRICT
        self.flow(0, 100, dict(in_port=h["port"]), [], cmd=c); self.flow(2, 100, dict(eth_type=0x800, ipv4_dst=h["ip"]), [], cmd=c)

    @set_ev_cls(ofp_event.EventOFPPacketIn, MAIN_DISPATCHER)
    def missed(self, ev):
        n = self.by_port.get(ev.msg.match["in_port"], "?"); pk = packet.Packet(ev.msg.data); ip = pk.get_protocol(ipv4.ipv4); l4 = pk.get_protocol(tcp.tcp) or pk.get_protocol(udp.udp)
        self.denied[n] = self.denied.get(n, 0) + 1
        if ip:
            self.recent.append(dict(t=time.time(), host=n, src=ip.src, dst=ip.dst, proto=ip.proto, dport=getattr(l4, "dst_port", 0))); del self.recent[:-5000]

    @set_ev_cls(ofp_event.EventOFPFlowStatsReply, MAIN_DISPATCHER)
    def got_stats(self, ev):
        self.stats = [dict(host=self.by_port.get(f.match.get("in_port"), "?"), dst=f.match.get("ipv4_dst"), dport=f.match.get("tcp_dst"), pkts=f.packet_count, bytes=f.byte_count) for f in ev.msg.body if f.packet_count]

    @set_ev_cls(ofp_event.EventOFPStateChange, DEAD_DISPATCHER)
    def lost(self, ev): log("sdn_switch_lost", site=SITE)

    def poll(self):
        while True:
            hub.sleep(5)
            if self.dp and self.dp.is_active: p = self.dp.ofproto_parser; self.dp.send_msg(p.OFPFlowStatsRequest(self.dp, table_id=1))

    def api(self):
        f = f"{run_dir(self.cfg)}/sdn-{SITE}.sock"
        if os.path.exists(f): os.unlink(f)
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM); s.bind(f); s.listen(16)
        while True:
            c, _ = s.accept(); hub.spawn(self.one, c)

    def one(self, c):
        try:
            q = json.loads(c.recv(65536)); op = q["op"]
            if op == "quarantine": self.quarantine(q["host"]); r = {"ok": True}
            elif op == "release": self.release(q["host"]); r = {"ok": True}
            elif op == "stats": r = self.stats
            elif op == "denied": r = dict(count=self.denied, recent=[x for x in self.recent if x["t"] > q.get("since", 0)], quarantined=self.quar)
            elif op == "ping": r = {"ok": self.dp is not None}
            else: r = {"error": "unknown op"}
        except Exception as e: r = {"error": str(e)}
        c.sendall(json.dumps(r).encode()); c.close()


def ask(cfg, site, timeout=3, **q):
    """Client side of the northbound API."""
    s = socket.socket(socket.AF_UNIX); s.settimeout(timeout); s.connect(f"{cfg['runtime_dir']}/sdn-{site}.sock"); s.sendall(json.dumps(q).encode()); b = b""
    while (d := s.recv(1 << 16)): b += d
    s.close(); return json.loads(b)


if __name__ == "__main__":
    from os_ken import cfg as ocfg
    ocfg.CONF(["--ofp-tcp-listen-port", open(f"{load()['runtime_dir']}/ofp-{SITE}").read(), "--ofp-listen-host", "127.0.0.1"], project="os_ken", version="1")
    app_manager.AppManager.run_apps(["dreambed.sdnd"])
