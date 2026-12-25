# Code map: how the files fit together

![Code map](code_map.png)

## 1. Every file and what it is linked to

"Uses" lists the project's own modules that a file imports. Every module also uses `common.py`.

| File | Role | Uses | Started or used by |
|---|---|---|---|
| `scripts/setup_host.sh` | installs packages, creates `.venv`, compiles `dreamlink` | | you, once |
| `scripts/preflight.sh` | checks system, memory, kernel modules, power, free names | | you, `reproduce.sh` |
| `scripts/reproduce.sh` | whole run: preflight, training, smoke test, experiments, comparison | `preflight.sh`, `dreambed`, `run_all.sh`, `compare.py` | you |
| `scripts/dashboard.sh` | forwards the dashboard of the emulated cloud to `localhost:9000` | | you |
| `scripts/make_campus.py` | writes gateway configurations for a physical deployment | `topo` | you |
| `config/testbed.yaml` | sites, links, slices, interconnect, machines | | read by `common.load()` |
| `dreambed/common.py` | configuration, addresses, shell, small HTTP client and server, hashes, slice marking of sockets | | every module |
| `dreambed/cli.py` | the command `dreambed`: `train`, `up`, `status`, `order`, `fault`, `trace`, `export`, `down` | `topo`, `identity`, `ledger`, `qc`, `process`, `sdnd`, `graph` | you, all experiments |
| `dreambed/topo.py` | builds and removes namespaces, switches, links, WireGuard, VXLAN, queues, routing | `dreamlink` | `cli.py` |
| `src/dreamlink/dreamlink.c` | link emulator: rate, buffer, delay, jitter, loss, cut | | `topo.py` |
| `dreambed/pathd.py` | path agent of a gateway (the DREAM fabric) | `topo` | `topo.py`, one per gateway |
| `dreambed/sdnd.py` | OpenFlow controller of a campus switch, zero-trust policy, quarantine | `topo` | `cli.py`, one per campus |
| `dreambed/identity.py` | keys, credentials, roles, revocation check | | `cli.py`, `edged`, `cloudd`, `ledger` |
| `dreambed/ledger.py` | consensus and contracts; also the central orderer (`DREAMBED_LEDGER=central`) | `identity` | `cli.py`, one per campus |
| `dreambed/edged.py` | edge service: twins, command lifecycle, inspection, energy check, alarms | `adapters`, `ledger`, `process`, `qc`, `semantic`, `identity`, `sdnd` | `cli.py`, one per campus |
| `dreambed/cloudd.py` | cloud service: orders, scheduler, job workflow, audit, model aggregation | `ledger`, `process`, `qc`, `identity`, `fl`, `edged` (code measurement) | `cli.py`, one |
| `dreambed/adapters.py` | drivers: OctoPrint, MTConnect, Modbus, OPC UA, robot | | `edged.py` |
| `dreambed/process.py` | G-code of the coupon, deposition, camera image, layer time and energy | | `devices/`, `edged`, `cloudd`, `qc` |
| `dreambed/qc.py` | inspection model, training, integer inference, Freivalds check | `process` | `edged`, `cloudd`, `fl`, `cli` |
| `dreambed/fl.py` | federated client and aggregator | `process`, `qc` | `cloudd` (aggregator), E6 (clients) |
| `dreambed/devices/*.py` | emulated machines and sensors | `process` | `cli.py`, one process per machine |
| `dreambed/attacks.py` | attack library | `cli`, `identity`, `ledger`, `process` | E4 |
| `dreambed/graph.py`, `semantic.py` | event graph export; semantic queries on twins | `sdnd`; none | `cli.py`, E4; `edged` |
| `dreambed/slicing_env.py`, `supply.py` | slicing environment with DQN; supply-chain model | | E8 |
| `experiments/util.py` | measurement flows, outage detection, result log | `topo`, `cli` | every experiment |
| `experiments/e0` to `e9`, `e1_trace` | the experiments of the paper | `util` | `run_all.sh` |
| `experiments/e1_flood.py`, `e5_batch.py` | follow-up experiments | `util` | you |
| `experiments/analyze.py` | results to numbers, tables, figures | | you, `compare.py`, `machines.py` |
| `experiments/compare.py` | your run against the published one | `analyze.py` | `reproduce.sh` |
| `experiments/machines.py` | table that compares two computers | `analyze.py` | you |
| `experiments/fig_static.py`, `fig_docs.py` | maps and diagrams | | you |
| `tests/test_units.py` | tests that need no root | most modules | you, continuous integration |

## 2. What happens in `dreambed up`

```mermaid
sequenceDiagram
    participant C as cli.py start()
    participant T as topo.py up()
    participant P as processes
    C->>T: remove leftovers, read testbed.yaml
    T->>T: Open vSwitch bridges, one namespace per host and machine
    T->>P: dreamlink (8 access links)
    T->>P: wireguard-go (2 per gateway), VXLAN tunnels, HTB queues
    T->>P: pathd (4), or FRRouting for the OSPF designs
    C->>C: identity.provision(): keys, credentials, device secrets
    C->>P: sdnd (4), wait until each switch is connected
    C->>C: wait until every gateway has 12 routes (3 peers x 4 slices)
    C->>P: ledger (4), wait for 3 peers
    C->>P: mosquitto (4), cloudd (1), edged (4)
    C->>P: one process per machine (35)
    C->>C: wait until all twins are known and all machines accept connections
```

Every process writes `/run/dreambed/log/<name>.log`; its number is in `/run/dreambed/pid/`. `dreambed down` stops them and removes all
namespaces and bridges.

## 3. What happens to an order

```mermaid
sequenceDiagram
    participant U as Customer
    participant K as Cloud (cloudd)
    participant L as Ledger (4 campuses)
    participant E as Edge (edged)
    participant M as Machines
    U->>K: signed order
    K->>K: slice the part into G-code, compute its hash
    K->>L: register the hash
    K->>K: choose a printer: reputation, load, fresh twin
    K->>E: send the G-code (media slice)
    K->>E: signed print command with expiry (control slice)
    E->>L: compare the hash
    E->>M: upload and start (OctoPrint)
    loop every layer
        M->>E: camera image, energy of the layer
        E->>E: inspect; stop after two defective layers
    end
    E->>K: outcome
    K->>E: audit of two random layers (Freivalds check)
    K->>E: robot picks; optional transport, mill, furnace; measuring machine
    K->>L: certificate and rating
```

## 4. What happens in a full run

![Course of a run](pipeline.png)

```mermaid
flowchart LR
    A[reproduce.sh] --> B[preflight.sh] --> C[dreambed train] --> D[smoke test: up, order, down] --> E[run_all.sh]
    E --> F[e0 ... e9: start testbed, inject, measure, stop] --> G[(runs/NAME/data/*.jsonl)]
    G --> H[analyze.py] --> I[compare.py] --> J[COMPARISON.md, comparison.html]
    R[(results/*.jsonl, published)] --> H
```

| Experiment | File | Question | Writes | In the paper |
|---|---|---|---|---|
| E0 | `e0_calibration.py` | Does the link emulator do what is configured? | `e0.jsonl` | Calibration |
| E1 | `e1_interconnect.py`, `e1_trace.py` | How do six interconnects react to five faults? | `e1.jsonl`, `e1_trace.jsonl` | Table of designs, brownout figure |
| E2 | `e2_slicing.py` | Do slices protect commands on a full link? | `e2.jsonl` | Table of delays |
| E3 | `e3_production.py` | How fast are orders produced, also when a link is cut? | `e3.jsonl` | Production figure |
| E4 | `e4_security.py` | Which attacks succeed with and without defenses? | `e4.jsonl`, `event-graph/` | Table of attacks |
| E5 | `e5_ledger.py`, `ledger_client.py` | What does agreement among campuses cost, and what does it buy? | `e5.jsonl` | Ledger figure |
| E6 | `e6_learning.py` | Synchronous or asynchronous training, with and without a cut? | `e6.jsonl` | Learning figure |
| E7 | `e7_commands.py` | Do commands run twice or too late? | `e7.jsonl` | Table of commands |
| E8 | `e8_models.py` | Cost of the audit, slice controller, value of fresh twins | `e8.jsonl` | Model-level studies |
| E9 | `e9_voids.py` | Which void widths does the inspection miss? | `e9.jsonl` | Void figure |

Follow-up experiments: `e1_flood.py` (periodic or immediate flooding of link costs) and `e5_batch.py` (block interval of the ledger).

## 5. Which data belong to the paper

| Folder | Computer | Use |
|---|---|---|
| `results/` | laptop, 16-core Intel Core Ultra 9 185H, 32 GB, no GPU used | all numbers unless stated otherwise |
| `results/two-core-vm/` | virtual machine, 2 cores, 16 GB | second, independent run; ledger comparison; follow-up experiments |
