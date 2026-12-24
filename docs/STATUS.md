# What is implemented, and what is not

**Measured**: evaluated in an experiment. **Working**: implemented and tested or shown in operation, without a dedicated study.
**Stand-in**: the interface and a simple substitute exist; a research artefact can be plugged in. **Open**: not covered.

| Area | Capability | Status | Where |
|---|---|---|---|
| Network | Multi-campus interconnect, six designs, five faults | Measured | E1 |
| | Traffic slices on congested links | Measured | E2 |
| | Slice controller (DQN) | Measured, in simulation only | E8 |
| | Radio access network, satellite handover | Open | |
| Production | Order to certificate, polymer | Measured | E3 |
| | Order to certificate, metal powder bed | Working | `dreambed order --metal` |
| | Physical printers | Open: adapter written, tested against the emulator only | `docs/HARDWARE.md` |
| Control | Command lifecycle under partition | Measured | E7 |
| Security | Zero-trust campus network, signed commands, revocation, attack suite | Measured | E4 |
| | Credentials | Stand-in: pseudonymous and revocable, **not anonymous** | `identity.py` |
| | Attestation | Stand-in: software measurement, **no hardware enclave** | `edged.py` |
| | Human-factor data for intrusion detection | Open: the event graph has placeholders | `graph.py` |
| Trust | Ledger with one validator per campus | Measured | E5 |
| | Governance by campus vote | Working | unit tests |
| | Audit of edge inference | Measured; integrity only, no zero-knowledge | E4, E8 |
| Learning | Federated, semi-supervised, synchronous and asynchronous | Measured | E6 |
| | Layer inspection | Measured on synthetic images | E9 |
| Twins | Device twins and their freshness | Measured | E3 |
| | Supply-chain twin | Measured, in simulation only | E8 |
| | Semantic queries | Working | unit tests |
| Deployment | Generator for physical gateways | Syntax checked only | `docs/DISTRIBUTED_DEPLOYMENT.md` |
