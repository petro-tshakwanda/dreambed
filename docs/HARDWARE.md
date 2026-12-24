# Attaching real machines

The edge talks to machines through `dreambed/adapters.py` only. A physical printer that runs OctoPrint replaces an emulated one by
editing its line in `config/testbed.yaml`:

```yaml
    - {name: unm-ender3, kind: printer, model: ender3, n: 1, adapter: octoprint, host: 192.168.1.50, port: 80, key_env: UNM_ENDER3_KEY}
```

and exporting the OctoPrint API key in the shell that runs `dreambed up` (`export UNM_ENDER3_KEY=...`, never in the file).

**Status: this path is implemented against the documented OctoPrint REST API and tested against the emulator, not yet against a
physical printer.** Do the first print attended, with the emergency stop in reach. Three more things are needed for a physical cell:

1. *Reachability.* The edge namespace must reach the printer: connect the lab interface to the campus bridge,
   `sudo ovs-vsctl add-port br-unm eth1 -- set interface eth1 ofport_request=101` (port number = 100 + `n`), and give the printer
   the address `10.1.1.<n>`, so that the zero-trust policy applies to it.
2. *Telemetry.* A small agent must publish the signed samples that emulated devices publish (`devices/base.py`, class `Device`);
   poll `/api/printer` and `/api/job` once per second.
3. *Camera.* Post an undistorted 96 x 96 grey-scale crop of the 48 x 48 mm bed area to `/qc/layer` after each layer, and
   **retrain** the model on images of that camera: the shipped weights are trained on synthetic images only.

| Machine class | Protocol in DREAMBED | Real counterpart |
|---|---|---|
| FFF printers | OctoPrint REST | Creality, Prusa, Hyrel through OctoPrint; Bambu Lab needs its own MQTT adapter |
| Mill | MTConnect 1.8 (read), HTTP cycle start | any MTConnect agent; cycle start is vendor-specific |
| Furnace | Modbus/TCP | most temperature controllers; adapt the register map |
| Metal powder bed | OPC UA method call | vendor information model differs; adapt `LPBFUA` |
| Robot arm | line G-code over TCP | Freenove-type arms |
| Vehicle | VDA 5050-style MQTT | VDA 5050 vehicles need the full schema |

Set `time_scale: 1` as soon as one real machine is part of the run.
