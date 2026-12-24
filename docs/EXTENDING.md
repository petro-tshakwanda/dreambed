# Extending

* **A device:** subclass `Device` in `dreambed/devices/`, publish with `self.telemetry(...)`, serve the native protocol, add the class to
  the `__main__` table, a driver to `adapters.py`, a branch in `Edge.driver` and a `do_<action>`, and a line to `config/testbed.yaml`.
* **A campus:** add it to `sites` (new `id`) and `devices`. Tunnels, keys, policies and validators follow. The ledger tolerates
  floor((n-1)/3) faulty campuses: 4 to 6 campuses tolerate one, 7 tolerate two.
* **An interconnect:** add a branch to `topo.interconnect` and its name to `experiments/e1_interconnect.py`.
* **An attack:** a function in `attacks.py` that returns what the attacker achieved, and a block in `experiments/e4_security.py` with and
  without defences.
* **A credential scheme** (e.g. delegatable anonymous credentials): replace `identity.issue` and `Verifier.allow`.
* **A trusted execution environment:** replace `edged.measurement` and `Edge.attest` by the enclave's quote.
* **A slice controller:** `slicing_env.SliceEnv` has the Gymnasium call signature; `topo.reshape` applies shares to live gateways.
* **A learning algorithm:** `fl.Aggregator.put` and `fl.local_round`.

Results are comparable only if the host is not overloaded: keep the load average below the number of cores and rerun E0 on new hosts.
