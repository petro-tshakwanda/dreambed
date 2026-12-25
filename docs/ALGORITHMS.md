# Algorithms

Short descriptions of the main algorithms, with their parameters and the place in the code.

## 1. G-code of the test part (`process.py: coupon`)

A square of 36 mm with four holes and eight layers of 0.2 mm. Lines are 0.5 mm apart and alternate in direction. Each printed line of length
*d* feeds *0.0333 d* millimeters of filament (track 0.4 mm x 0.2 mm, filament 1.75 mm).

```gcode
M104 S215                       ; heat the hot end to 215 C
M140 S60                        ; heat the bed to 60 C
G28                             ; move to the origin
M83                             ; relative extrusion
;LAYER:0
G0 Z0.20 F600                   ; height of the layer
G0 X6.00 Y6.25 F9000            ; travel
G1 X42.00 Y6.25 E1.1988 F3600   ; print a line: target, filament, speed in mm/min
```

| Word | Meaning |
|---|---|
| `G0`, `G1` | travel; move while printing |
| `X Y Z` | target position, mm |
| `E` | filament to feed, mm |
| `F` | speed, mm/min |
| `M104`, `M109` | hot end temperature: set; set and wait |
| `M140`, `M190` | bed temperature: set; set and wait |
| `S` | value of a command, here a temperature |

## 2. Path agent (`pathd.py`)

```text
every 50 ms, for each tunnel p:
    send a probe; update round-trip time R (smoothed, factor 0.2) and loss l (last 60 probes)
    dead   if silent for 3 x 50 ms + R + 10 ms
    alive  after 5 replies in a row and at least 3 s
for each neighbor n and slice s:
    cost(p) = R/2 + w x l if l > 5 % + 20 x Cmax/C(p) for media and best effort        w = 3000 (control) or 2000
    take the cheapest live tunnel; keep the old one unless the gain is 25 %
advertise the cost; keep the last advertised value if the change is below 25 % or 2 ms
every 10th probe carries all known costs (fabric.flood: periodic), or the next probe after a change (immediate)
on any change: Dijkstra per slice, 3 ms per relay; write the first hop into routing table 100 + slice
```

Known weakness of `periodic`, the setting used in the paper: after a cut, a neighbor may relay over a campus whose old costs are still
believed, for up to 0.5 s.

## 3. Zero-trust switch (`sdnd.py`, `edged.py: watch`)

```text
table 0  admission    drop packets with a foreign source address or from a quarantined host
table 1  policy       allow device -> edge, operator -> edge, edge and cloud -> outside; set the slice; report the rest
table 2  forwarding   local host, else gateway
quarantine            3 forbidden targets, or 200 refused packets in 2 s, or 3 failed authentications in 5 s
```

## 4. Command lifecycle (`cloudd.py: command`, `edged.py: command, act`)

```mermaid
stateDiagram-v2
    [*] --> ACCEPTED: new, signed, authorized
    [*] --> REFUSED: bad signature, role, or revoked
    [*] --> EXPIRED: too late
    ACCEPTED --> EXPIRED: too late before start
    ACCEPTED --> REJECTED: machine not ready
    ACCEPTED --> EXECUTING: written to disk first
    EXECUTING --> SUCCEEDED
    EXECUTING --> FAILED
    EXECUTING --> UNKNOWN: contact lost
```

The sender repeats a command until it is acknowledged, then asks for the outcome. A known name is never executed twice.

## 5. Consensus (`ledger.py`)

Tendermint with 4 validators and a quorum of 3.

```text
height h, round r, proposer = validator number (h + r) mod 4
propose      proposer sends a block of at most 500 entries               wait 350 ms + 200 ms x r
prevote      vote for a valid block, else for nothing                     wait 250 ms + 200 ms x r after a quorum of votes
precommit    lock and vote again if 3 prevotes name the same block
commit       3 precommits for the same block; otherwise next round
```

`DREAMBED_LEDGER=central` gives the vote to UNM alone. On a fast computer this central orderer produces blocks faster than the other campuses can
check them, and their clients time out. `DREAMBED_LEDGER_BATCH_MS=5` sets a smallest interval between blocks.

## 6. Layer inspection (`qc.py`, `edged.py: layer`)

```text
image 96 x 96 pixels -> 144 patches of 4 x 4 mm
input: 64 image pixels and 64 pixels of the layer drawn from the G-code
network: 128 - 64 - 3; classes: as designed, missing material, surplus material
layer defective: 2 or more patches missing or surplus; stop after 2 defective layers in a row
```

## 7. Audit of the inspection (`qc.py: verify`)

The edge returns input *X*, claimed products *A = X W^T*, and scores. The auditor draws a random vector *r* and tests *X (W^T r) = A r* modulo
2^26 - 5. A wrong product passes with probability 1 in 67 million at most.

## 8. Energy check (`edged.py: supervise`)

Energy per layer against the prediction from the G-code. The deviation from the median of the first three layers, less 1.2 %, is summed up; above 3 % an
alarm is raised. Sensor noise can raise a false alarm: one in 72 clean orders so far.

## 9. Federated learning (`fl.py`)

```text
campus:      fetch model w of version v0; train 3 epochs on 20 labeled layers and confident pseudo labels (>= 0.95, weight 0.5); send the change
synchronous: average the changes of all four campuses, then start the next round
asynchronous: w = w + 0.35 x (1 + v - v0)^(-1/2) x change, on arrival
```

Learning rate 0.03, momentum 0.9, batch 128. Pseudo labels start at version 15 (synchronous) or 60 (asynchronous).

## 10. Scheduler (`cloudd.py: acquire`)

Among free machines of the right kind with a twin younger than 3 s: highest reputation of the campus (lower confidence bound), then lowest load, then
freshest twin.

## 11. Link emulator (`src/dreamlink/dreamlink.c`)

For each direction: serialization at the configured rate, a buffer of limited depth, delay with jitter that keeps the order, and burst loss from a
two-state model. A cut drops packets silently, as a distant break of a fiber does.
