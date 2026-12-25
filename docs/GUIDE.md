# Step-by-step guide

**Where to run:** everything on this page runs in a terminal on **one** Ubuntu 24.04 machine or VM (the *emulation host*), as root
or through `sudo`. Nothing is installed on campus equipment. Use a dedicated VM: the testbed creates network namespaces and OVS
bridges. A container without `CAP_NET_ADMIN` or `/dev/net/tun` is not enough. WSL2 and macOS are not tested.

## 0. Requirements

2 CPU cores, 8 GB RAM (the full testbed uses about 2 GB), 5 GB disk, kernel with `tun`, `veth`, `vxlan`, `sch_htb`, `cls_u32`,
`xt_dscp`, `xt_mark` (standard in Ubuntu). `sch_netem`, the OVS kernel module and the WireGuard kernel module are **not** needed.

## 1. Install

```bash
git clone https://github.com/petro-tshakwanda/dreambed.git
cd dreambed
sudo scripts/setup_host.sh
source .venv/bin/activate
alias db="sudo -E env PATH=$PATH dreambed"      # the rest of this page uses "db"
```

`setup_host.sh` installs Open vSwitch, WireGuard-go, FRR, Mosquitto, iproute2 and iperf3, creates `.venv`, installs the Python
package and compiles `src/dreamlink`. Check with `python -m pytest -q tests` (no root needed).

## 2. Train the quality model (once)

```bash
db train
# {'macro_f1': 0.9164, 'thresholds': [2, 2]}
```

## 3. Start the four campuses

```bash
db up
# up in 25 s: 4 campuses, 35 devices, interconnect 'dream'
db status
```

`status` prints, per campus: number of twins and age of the oldest, ledger height and state digest (equal on all campuses), and
the measured round-trip time of every tunnel. Then open the dashboard. It listens inside the emulated cloud, so forward it:

```bash
sudo ip netns exec cloud python3 -c "import urllib.request as u;print(u.urlopen('http://10.1.0.20:9000/twins').read()[:300])"
sudo scripts/dashboard.sh          # serves http://localhost:9000 on the host
```

## 4. Produce parts

```bash
db order                      # one polymer coupon: print, pick, measure, certify
db order --finish             # adds transport, milling and annealing
db order --metal              # laser powder bed at NTU over OPC UA
db order --n 16               # sixteen orders, distributed over the campuses by trust, load and twin freshness
db trace J1a2b3c4d            # provenance of a job, read from each campus ledger separately
```

Machine time runs 60 times faster than real time (`time_scale` in `config/testbed.yaml`); the network never does.

## 5. Break things

```bash
db fault link ntu-re down               # hard cut of a link:  <site>-re (terrestrial) or <site>-ntn (satellite)
db fault link ntu-re up
db fault link nmsu-re set loss=0.1 burst=3      # brownout; also delay_ms=, jitter_ms=, rate_mbit=
db fault link nmsu-re reset
db fault printer nmt-k1 flow=0.6 from_layer=3   # partial clog: watch the camera abort the job and the order move elsewhere
db fault printer nmt-k1 overheat=60             # thermal runaway
db fault printer nmt-k1                         # clear
db fault host nmt-env quarantine                # OpenFlow quarantine; "release" undoes it
```

Attacks are in `dreambed/attacks.py`; `experiments/e4_security.py` runs all of them.

Where to look: `/run/dreambed/log/` holds one log per process (JSON lines). `edge-<site>.log` has inspections, alarms and aborts,
`pathd-<site>.log` every route change with its reason, `ledger-<site>.jsonl` every block.

## 6. Look inside

```bash
sudo ip netns list
sudo ip netns exec gw-ntu ip route show table 101          # routes of the control slice at NTU
sudo ip netns exec gw-ntu tc -s class show dev wgrentu     # slice queues
sudo ovs-ofctl -O OpenFlow13 dump-flows br-nmt             # zero-trust policy at NMT
sudo ip netns exec d-nmt-k1 ping -c1 10.3.1.2              # printer to printer: must fail
sudo ip netns exec gw-ntu tcpdump -ni wan1 -c 5            # what an outsider sees: WireGuard only
```

## 7. Compare interconnect designs

```bash
db down
sudo -E env PATH=$PATH DREAMBED_SET=fabric.mode=ospf-bfd dreambed up     # hub | mesh | ospf | ospf-bfd | ospf-tuned | dream
```

Any value of the configuration can be overridden the same way, e.g. `DREAMBED_SET=time_scale=120,fabric.gray_loss=0.02`.

## 8. Export data

```bash
db export ./graph        # nodes.csv, edges.csv: cyber-physical event graph with ground-truth attack labels
```

## 9. Reproduce the paper

```bash
db down
sudo -E env PATH=$PATH PYTHON=$(which python) experiments/run_all.sh        # all, about 4 h
sudo -E env PATH=$PATH PYTHON=$(which python) experiments/run_all.sh e2_slicing e7_commands     # or some
python experiments/analyze.py                    # paper/numbers.tex, paper/tables, paper/figures, results/summary.json
# with the LaTeX sources of the paper in paper/:  cd paper && latexmk -pdf main.tex
```

To repeat everything on your own computer and compare it with the published numbers automatically, see [REPRODUCE.md](REPRODUCE.md).

## 10. Stop

```bash
db down
```

## Troubleshooting

| Symptom | Cause and remedy |
|---|---|
| `Operation not permitted` from `ip` | Not root, or a container without `CAP_NET_ADMIN` |
| `dreamlink` fails with `tun` | `sudo modprobe tun` |
| `paths not ready after 30 s` | Read `/run/dreambed/log/wg-*.log`; a leftover run: `db down`, then `db up` |
| Jobs wait in `SCHEDULING` | No fresh twin of a free printer: `db status`, then `edge-<site>.log` |
| High P99 latencies | Host overloaded. Fewer devices, or a lower `time_scale` |
