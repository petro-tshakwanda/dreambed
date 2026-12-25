# Repeat the experiments and compare

This page repeats every experiment on one Ubuntu 24.04 computer and compares the outcome with the published data in `results/`.
All commands run in an ordinary terminal, in the repository folder unless stated otherwise.

## 1. Get the code and install

```bash
sudo apt install -y git
cd ~ && git clone https://github.com/petro-tshakwanda/dreambed.git && cd dreambed
sudo bash scripts/setup_host.sh
```

The script installs Ubuntu packages (Open vSwitch, WireGuard tools, FRRouting, Mosquitto and others), creates `.venv` with the package
versions used for the paper (`requirements.lock`), and compiles the link emulator. Services that already existed are not stopped or changed.

## 2. Prepare the computer

Plug in the charger, close heavy programs, and select the performance profile:

```bash
powerprofilesctl set performance
sudo bash scripts/preflight.sh
```

Correct every line marked `FAIL`. A line marked `WARN` is advice.

## 3. Run

| Command | Repetitions | Duration |
|---|---|---|
| `sudo bash scripts/reproduce.sh --quick` | 2, for E1 3 | about 2 hours |
| `sudo bash scripts/reproduce.sh --full` | as in the paper | 3.5 to 4 hours |

The duration hardly depends on the processor, because the experiments wait for timers and links. The script checks the computer, trains the
inspection model, makes one part as a smoke test, runs the experiments E0 to E9, and writes the comparison. It keeps the computer from
suspending. Results go to `runs/<name>/`; the published `results/` are not touched.

Progress, in a second terminal:

```bash
cd ~/dreambed && tail -f "$(ls -t runs/*/data/*.log | head -1)"
```

Options:

* `--name NAME` names the folder below `runs/`.
* `--cores 0,2` restricts the run to two logical processors. The data in `results/two-core-vm/` come from a virtual machine with two.
  On a hybrid processor choose two different performance cores; `lscpu -e` shows which logical processors share a core.
* `--only "e2_slicing e5_ledger"` runs just these. With the `--name` of an existing run, it replaces these results in that run.

## 4. Read the comparison

```bash
xdg-open runs/<name>/comparison.html
```

| File in `runs/<name>/` | Content |
|---|---|
| `comparison.html` | figures side by side, then both tables |
| `COMPARISON.md`, `comparison.csv` | the tables |
| `machine.txt` | processor, kernel, versions |
| `data/` | raw measurements and one log per experiment |
| `yours/` | numbers, tables and figures of the paper, computed from your data |

Values fall into three classes.

* **agrees / differs**: set by timers, emulated links or fixed seeds, such as the recovery time of a routing protocol. These should agree on any
  computer, within a tolerance given in `experiments/compare.py`.
* **depends on the computer**: ledger throughput or delay under load. A faster computer gives other numbers, so there is no verdict. What
  should hold is the order, and the table of statements tests that.

* **varies by chance**: values that scatter from run to run in the published data too, so there is no verdict:
  * *Slowest trial* of the routing designs. OSPF usually recovers in 0.2 s after a cut, but occasionally needs several seconds: 4.55 s in one of
    ten published trials. With few repetitions this can also move the median and give a "differs".
  * *Time for one order*: it depends on which campus gets the job; the printers differ in speed.
  * *False alarms*: one in 72 clean orders over three runs by the authors, from the power monitor, whose sensor noise is random.
  * *Synchronous training while NTU is cut off*: the score freezes at the last round before the cut, so it depends on the speed of the computer.
  * *8 mm voids with narrow training*: small numerical differences between processors change the trained model (7.5 % and 16 % on two computers).

A single deviation in a quick run is not a contradiction. Repeat that experiment with the full number of repetitions:

```bash
sudo bash scripts/reproduce.sh --full --name <name> --only "e6_learning"
```

To compare again without measuring: `.venv/bin/python experiments/compare.py results runs/<name>/data runs/<name>`

## 5. If something fails

| Symptom | Remedy |
|---|---|
| smoke test fails | read `/run/dreambed/log/`, then `sudo .venv/bin/dreambed down` and start again |
| `SDN ... not ready` | the last log lines are printed above the error; a port conflict on the host is avoided automatically since version 1.1.1 |
| an experiment is reported as FAILED | read `runs/<name>/data/<experiment>.log`, then repeat it with `--only` |
| run was interrupted | `sudo .venv/bin/dreambed down`, then `--only` with the missing experiments |
| interface or namespace exists already | another program uses the name; `ip link` and `ip netns` show which |
| large delays in E0 or E2 | battery operation, power saving, or other load |

## 6. Remove everything

```bash
sudo .venv/bin/dreambed down
cd ~ && sudo rm -r dreambed
```

This removes the programs of this repository. The Ubuntu packages stay. Remove only those that you do not use for anything else, for example
`sudo apt remove frr wireguard-go mosquitto`.
