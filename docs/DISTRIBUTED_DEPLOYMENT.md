# From one host to four campuses

The same agents run on real gateways; only link emulation disappears. **Status: the generator and the configurations it writes are
checked for syntax only; they have not run on campus hardware.** Clear firewall changes and tunnel endpoints with
each campus IT security office first.

**Per campus you need** one gateway (x86-64 mini-PC or Raspberry Pi 5, Ubuntu 24.04), one edge node (Jetson or mini-PC), one managed
or OVS-capable switch, a routable UDP port on the terrestrial uplink and, optionally, a second uplink (LEO terminal or 5G modem).

1. **On each gateway**, create keys. Private keys never leave the machine:
   ```bash
   umask 077; for u in re ntn; do wg genkey | tee /etc/wireguard/$u.key | wg pubkey > /etc/wireguard/$u.pub; done
   ```
2. **On the coordinator's computer**, fill `config/campus.yaml` (copy `config/campus.example.yaml`) with public addresses, interface
   names and the *public* keys sent by each campus.
3. **On the coordinator's computer**, generate one folder per campus:
   ```bash
   python scripts/make_campus.py config/campus.yaml out/
   ```
4. **On each gateway**, copy its folder and run `sudo ./gateway-up.sh`, then enable the services: `sudo cp *.service /etc/systemd/system/
   && sudo systemctl enable --now dream-pathd dream-sdnd`. On each edge node: `dream-ledger`, `dream-edged`.
   Set `runtime_dir: /var/lib/dreambed` in `config/testbed.yaml` first, because `/run` is emptied at reboot. The edge and ledger
   services need their identities there (`secrets/` and `pub.json`). For a pilot, run `python -c "from dreambed import common,
   identity; identity.provision(common.load())"` on the coordinator's computer and give each campus **only** `pub.json`, its own
   `ca-<site>`, `node-<site>` and `operator-<site>` files and its own device secrets. For production, every campus must generate its
   own keys and exchange public keys only; that ceremony is not automated here.
5. **Measure before you trust the emulation.** From each gateway to each other: `ping -c 1000 -i 0.05`, and `iperf3` in an agreed
   window. Put the results into `underlays` of `config/testbed.yaml`. The emulated campuses then behave like the measured ones, and
   experiments can be rehearsed on one host before they touch the real network.
6. **Order of cut-over:** network and `pathd` first (a week of path logs), then ledger, then twins read-only, then commands to one
   attended printer, then production.
