# Architecture

See also the [network diagram](NETWORK.md), the [code map](CODE_MAP.md), and the [algorithms](ALGORITHMS.md).

```
            Albuquerque GigaPoP (u1: terrestrial R&E)          LEO ground segment (u2: non-terrestrial)
                 |        |        |        |                       |        |        |        |
              gw-unm   gw-nmsu  gw-nmt   gw-ntu   <- WireGuard per underlay, VXLAN per (peer, underlay), HTB, pathd
                 |        |        |        |
              br-unm   br-nmsu  br-nmt   br-ntu   <- Open vSwitch, OpenFlow 1.3, one controller per campus
              /  |  \
        cloud  edge  devices, HMI                 <- edge: broker, twins, commands, quality control, ledger validator
```

## Addressing

| | |
|---|---|
| Campus LAN | `10.<site>.0.0/16`: gateway `.0.1`, edge `.0.10`, cloud `10.1.0.20`, HMI `.0.30`, devices `.1.<n>`; UNM 1, NMSU 2, NMT 3, NTU 4 |
| Underlay access | `100.64.<u>.<4s+1>/30`; u = 1 terrestrial, 2 LEO |
| WireGuard | `172.16.<u>.<s>` |
| VXLAN tunnel ends | `172.2<u>.<self>.<peer>` |

## Slices

| Slice | DSCP | Guaranteed | Traffic |
|---|---|---|---|
| control | 46 | 20 % | commands, probes, consensus |
| telemetry | 18 | 15 % | sensors, twin synchronisation |
| media | 34 | 55 % | layer images, G-code, model updates |
| best | 0 | 10 % | the rest |

Every slice may borrow up to 100 %; priorities order the borrowing. Devices do not choose their slice: the switch rewrites it.

## Why this interconnect

| Option | Survives a cut | Leaves a lossy path | Per-slice paths | One campus is not a single point of failure |
|---|---|---|---|---|
| Hub-and-spoke VPN through UNM | no | no | no | no |
| Static full mesh | no | no | no | yes |
| OSPF over the tunnels | 40 s | no | no | yes |
| OSPF with BFD | 0.2 s | flaps | no | yes |
| **DREAM fabric** (`pathd.py`) | 0.2 to 0.6 s | yes | yes | yes |

All four campuses already peer at the Albuquerque GigaPoP, so the terrestrial underlay needs no construction. The second underlay is
there because Crownpoint and Las Cruces depend on long single routes. Encryption sits *below* VXLAN: the slice mark is copied to the
VXLAN header, used by the scheduler, and then hidden inside WireGuard, so an outside observer cannot tell a command from a video.

A relayed path is decrypted and re-encrypted at the relay gateway. That gateway is a DREAM campus, but if it must not see traffic, set
`fabric.relay: false`; commands and ledger messages are signed end to end in either case.

## Life of an order

customer (signed, role-checked) -> cloud: slice, hash G-code, **register hash on ledger** -> schedule on fresh twins -> transfer in the
media slice -> **signed command with expiry** -> edge verifies signature, revocation, expiry, readiness, **G-code hash against the ledger**
-> printer -> per layer: camera image -> **quality model at the edge** -> continue or abort; power meter -> energy check against the G-code
twin -> cloud **audits random layers** (Freivalds check) -> robot, vehicle, mill, furnace, CMM -> certificate and rating on the ledger.

## Source map

| File | Role |
|---|---|
| `src/dreamlink/dreamlink.c` | WAN link emulator |
| `topo.py`, `pathd.py`, `sdnd.py` | network, path agent, campus SDN controller |
| `process.py`, `devices/`, `adapters.py` | physics, machines, protocol drivers |
| `edged.py`, `cloudd.py` | edge and cloud services |
| `ledger.py`, `identity.py` | consensus, contracts, credentials |
| `qc.py`, `fl.py` | quality model, verifiable inference, federated learning |
| `semantic.py`, `graph.py` | SOSA/QUDT view with guarded SPARQL, event graph export |
| `slicing_env.py`, `supply.py` | slicing environment with DQN, supply-chain twin |
| `attacks.py` | attack library |
