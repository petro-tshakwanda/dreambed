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

## Quick start (Ubuntu 24.04, 2 cores, 8 GB RAM, root; see [requirements](docs/REQUIREMENTS.md))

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

## How it fits together

![Network of the testbed](docs/network.png)

![Code map](docs/code_map.png)

Details: [network](docs/NETWORK.md), [code map and course of a run](docs/CODE_MAP.md), [algorithms](docs/ALGORITHMS.md).

![Dashboard during ten orders](docs/dashboard.png)

Project page: <https://petro-tshakwanda.github.io/dreambed/>

Full walk-through: [docs/GUIDE.md](docs/GUIDE.md).

## Documentation

| File | Content |
|---|---|
| [docs/GUIDE.md](docs/GUIDE.md) | Step by step: what to type, where, and what you should see |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Components, addressing, slices, interconnect and why it was chosen |
| [docs/CODE_MAP.md](docs/CODE_MAP.md) | Every file and its links, start-up, life of an order, course of a full run |
| [docs/NETWORK.md](docs/NETWORK.md) | Network diagram, links, addresses, ports, compared interconnects |
| [docs/ALGORITHMS.md](docs/ALGORITHMS.md) | G-code, path agent, commands, consensus, inspection, audit, learning, with parameters |
| [docs/REQUIREMENTS.md](docs/REQUIREMENTS.md) | Hardware, software, durations |
| [docs/GLOSSARY.md](docs/GLOSSARY.md) | Terms and abbreviations |
| [docs/REPRODUCE.md](docs/REPRODUCE.md) | Repeat the experiments and compare |
| [docs/STATUS.md](docs/STATUS.md) | What is measured, what is a stand-in, what is open |
| [docs/HARDWARE.md](docs/HARDWARE.md) | Attaching real printers and machines |
| [docs/DISTRIBUTED_DEPLOYMENT.md](docs/DISTRIBUTED_DEPLOYMENT.md) | From one host to four real campuses |
| [docs/EXTENDING.md](docs/EXTENDING.md) | New devices, sites, attacks, interconnects, algorithms |

## Reproducing the paper

`sudo bash scripts/reproduce.sh --quick` (1 h 46 min on a 16-core laptop) or `--full` (3 h 34 min) repeats all experiments, keeps your results apart from
the published ones, and writes a comparison: [docs/REPRODUCE.md](docs/REPRODUCE.md).

The published data were measured on a laptop with a 16-core Intel Core Ultra 9 185H, 32 GB of memory, Ubuntu 24.04 and Python 3.12, without a graphics
processor (`results/`), and before that on a virtual machine with two cores (`results/two-core-vm/`). `experiments/analyze.py` and
`experiments/machines.py` rebuild every number, table and figure of the paper from these files.

## Known limitations

* Link costs are flooded every 500 ms, so the fabric needs 0.2 to 0.6 s after a cut. `DREAMBED_SET=fabric.flood=immediate` removes this delay.
* On a fast computer the central orderer of the ledger, a baseline, outruns the other campuses and their clients time out. The comparison in the paper
  therefore uses the two-core machine. See [docs/ALGORITHMS.md](docs/ALGORITHMS.md#5-consensus-ledgerpy).

## Citing

See `CITATION.cff`. License: Apache-2.0.
