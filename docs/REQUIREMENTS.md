# Requirements

| | Minimum | Computer used for the paper |
|---|---|---|
| Processor | 2 cores, x86-64 | Intel Core Ultra 9 185H, 16 cores |
| Memory | 8 GB (4 GB free) | 32 GB |
| Free disk | 5 GB | |
| Graphics processor | not needed | present, not used |
| System | Ubuntu 24.04, kernel with `tun`, `veth`, `vxlan`, `sch_htb`, `cls_u32`, `xt_dscp`, `xt_mark` | Ubuntu 24.04.5, kernel 7.0 |
| Rights | root (`sudo`) | |
| Python | 3.12 or newer | 3.12.3 |

Not enough: containers without `CAP_NET_ADMIN` or `/dev/net/tun`. Not tested: WSL2, macOS, ARM.

**Installed by `scripts/setup_host.sh`:** Open vSwitch, WireGuard tools and wireguard-go, FRRouting, Mosquitto, iproute2, iptables, ethtool, iperf3,
tcpdump, gcc, python3-venv. **Python packages** (versions in `requirements.lock`): numpy, scipy, matplotlib, PyYAML, cryptography, os-ken,
paho-mqtt, asyncua, rdflib.

| Run | Duration on the laptop |
|---|---|
| start of the four campuses | 7 s |
| one part, from order to certificate | 14 to 20 s |
| `reproduce.sh --quick` | 1 h 46 min |
| `reproduce.sh --full` | 3 h 34 min |

The testbed runs in its own network namespaces. It coexists with Docker, libvirt, a WireGuard tunnel of the host, and other SDN controllers.
