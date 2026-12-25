# Network

![Network diagram](network.png)

## Links

| Campus | Distance to the hub | Terrestrial, one way | Rate | Satellite, one way | Rate |
|---|---|---|---|---|---|
| UNM, Albuquerque | 3 km | 0.17 ms | 50 Mbit/s | 11 ms, 3 ms jitter, 0.2 % loss | 20 Mbit/s |
| NMSU, Las Cruces | 312 km | 2.49 ms | 50 Mbit/s | same | 20 Mbit/s |
| NMT, Socorro | 116 km | 1.02 ms | 50 Mbit/s | same | 20 Mbit/s |
| NTU, Crownpoint | 152 km | 1.44 ms, 0.02 % loss | 50 Mbit/s | same | 20 Mbit/s |

These are assumptions derived from distances and published measurements, not measurements of campus networks. All are set in
`config/testbed.yaml`.

## Layers of a packet between two campuses

```mermaid
flowchart LR
    A[Packet of a machine or service, marked with its slice] --> B[VXLAN: tunnel to one campus; the mark is copied]
    B --> C[HTB queue: scheduled by the mark]
    C --> D[WireGuard: encrypts; the mark is no longer visible]
    D --> E[Access link: terrestrial or satellite]
```

## Ports

| Port | Where | Service |
|---|---|---|
| UDP 51821, 51822 | gateways | WireGuard, one per underlay |
| UDP 4789 | gateways, inside WireGuard | VXLAN |
| UDP 5301 | gateways, inside VXLAN | probes of `pathd` |
| TCP 8000 | `edge-*` | edge service |
| TCP 7000, 7001 | `edge-*` | ledger: peers, local clients |
| TCP 1883 | `edge-*` | MQTT broker |
| TCP 9000 | `cloud` | cloud service and dashboard |
| 5300 | `edge-*`, `cloud` | measurement flows |
| TCP 5000, 7878, 502, 4840, 5000, 8080 | machines | OctoPrint, MTConnect, Modbus, OPC UA, robot, measuring machine |
| TCP 26660 to 26699 | host, localhost only | OpenFlow controllers; the first free port of each range of ten |

## Compared interconnects

![Interconnects](topologies.png)

| `fabric.mode` | Architecture | Parameters | Strength | Weakness |
|---|---|---|---|---|
| `hub` | every campus connects to UNM only | static routes | simple, one place for policy | detour; UNM is a single point of failure |
| `mesh` | direct tunnel for each pair, terrestrial only | static routes | no detour, no hub | no reaction to faults |
| `ospf` | OSPF on all tunnels, one area | cost 10 (terrestrial), 100 (satellite); hello 10 s, dead 40 s | open standard, no controller | half a minute until recovery |
| `ospf-bfd` | plus BFD | 50 ms, multiplier 3 | recovers in 0.2 s | a double fault takes seconds; ignores loss and delay |
| `ospf-tuned` | plus short timers | hello 1 s, dead 4 s; SPF 0/50/500 ms; LSA 50 ms, arrival 25 ms | fastest for clean faults | ignores loss and delay |
| `dream` | path agent per gateway, one path per slice | see [ALGORITHMS.md](ALGORITHMS.md) | leaves lossy and slow paths | 0.2 to 0.6 s after a cut |

Select one with `DREAMBED_SET=fabric.mode=ospf-bfd`.
