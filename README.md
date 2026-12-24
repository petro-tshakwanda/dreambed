# DREAMBED

**An open, reproducible testbed for distributed intelligent additive manufacturing (DIAM) across four New Mexico campuses.**

DREAMBED puts UNM (Albuquerque), NMSU (Las Cruces), New Mexico Tech (Socorro) and Navajo Technical University (Crownpoint)
on one Linux host: 35 emulated machines and sensors speaking their native industrial protocols, a real network stack between
them, and the cloud, edge, ledger, learning and security services of a distributed factory on top. It was built in the NSF-funded
DREAM Research Center (award OIA-2417062).

What is **real**: Linux routing, WireGuard, VXLAN, HTB, Open vSwitch with OpenFlow 1.3, FRR, Mosquitto, OPC UA, Modbus/TCP,
MTConnect, the OctoPrint API, BFT consensus with Ed25519 signatures, federated training, every byte that crosses a "campus".
What is **emulated**: the wide-area links (delay, rate, loss) and the machines' physics. No result in this repository comes
from a physical printer; `docs/HARDWARE.md` shows how to attach one.

## Quick start (Ubuntu 24.04, 2 cores, 8 GB RAM, root)

```bash
git clone https://github.com/petro-tshakwanda/dreambed.git && cd dreambed
sudo scripts/setup_host.sh                 # packages, Python environment, link emulator (about 5 min)
source .venv/bin/activate
sudo -E env PATH=$PATH dreambed train      # quality model, 20 s
sudo -E env PATH=$PATH dreambed up         # four campuses, about 25 s
sudo -E env PATH=$PATH dreambed status
sudo -E env PATH=$PATH dreambed order --finish      # G-code -> print -> inspect -> mill -> anneal -> measure -> certificate
sudo -E env PATH=$PATH dreambed fault link ntu-re down     # cut Crownpoint's terrestrial link; production goes on over LEO
sudo -E env PATH=$PATH dreambed down
```

![Dashboard during ten orders](docs/dashboard.png)

Project page: <https://petro-tshakwanda.github.io/dreambed/>

Full walk-through: [docs/GUIDE.md](docs/GUIDE.md).

## Documentation

| File | Content |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | Step by step: what to type, where, and what you should see |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, addressing, slices, interconnect and why it was chosen |
| [docs/STATUS.md](docs/STATUS.md) | What is measured, what is a stand-in, what is open |
| [docs/HARDWARE.md](docs/HARDWARE.md) | Attaching real printers and machines |
| [docs/DISTRIBUTED_DEPLOYMENT.md](docs/DISTRIBUTED_DEPLOYMENT.md) | From one host to four real campuses |
| [docs/EXTENDING.md](docs/EXTENDING.md) | New devices, sites, attacks, interconnects, algorithms |

## Reproducing the paper

`sudo -E env PATH=$PATH PYTHON=$(which python) experiments/run_all.sh` regenerates `results/*.jsonl` (about 4 h on two cores);
`python experiments/analyze.py` rebuilds every number, table and figure of the paper from those files.

## Citing

See `CITATION.cff`. License: Apache-2.0.
