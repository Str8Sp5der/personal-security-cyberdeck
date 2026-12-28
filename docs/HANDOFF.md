# Next-agent handoff

Read this page first for a current snapshot, then follow [`AGENTS.md`](../AGENTS.md), [`docs/ARCHITECTURE.md`](ARCHITECTURE.md), [`docs/PI_ACCESS.md`](PI_ACCESS.md), and the latest build-journal entries.

## Project and current branch

- Public repository: <https://github.com/Str8Sp5der/personal-security-cyberdeck>
- Default branch: `main`; local workspace should track `origin/main`.
- Keep the journal current with verified state, decisions, issues, skills practiced, and AI use. Never commit credentials or private keys.

## Live system snapshot

Last verified on the Pi 400:

- `cyberdeck-ap` is active/autoconnect on A7000 `wlan1`, SSID `CyberdeckLab`, address `10.42.0.1/24`.
- The last uplink switch test moved `wlan0` to the phone hotspot (`172.20.10.10/28` via `172.20.10.1`) while the AP client kept `10.42.0.145`. Automatic mode later switched back to the saved home uplink (`192.168.1.234/24` via `192.168.1.254`; live it is now `192.168.1.159/24`). Both saved profiles have priority `0`; equal-priority profiles can switch based on signal after repeated scans. The exact trigger was not logged.
- The user's AP client had DHCP address `10.42.0.145`; it appeared in the dashboard as `Unnamed Wi-Fi device` with IP/MAC because no friendly hostname was provided.
- NetworkManager shared mode is active. Its `nm-shared-wlan1` nftables table forwards AP-client traffic and masquerades it out the active uplink. DNS listens on `10.42.0.1:53`, DHCP on UDP 67. AP client DNS resolution and Pi HTTPS connectivity were observed.
- From the AP client, a direct DNS query to the home uplink gateway `192.168.1.254` succeeded. The same query to the phone-hotspot gateway `172.20.10.1` timed out, likely because that gateway did not answer the service request; this is not evidence of an allowlist.
- The user reported that internet continued working after switching from home Wi-Fi to the phone hotspot. No home-internet outage was needed for the check.
- The local control service is enabled and running at `http://10.42.0.1:8080`, with the NFC panel (read/write/emulate wired to `/api/nfc/*`) and the desktop-shell UI redesign deployed. `server.py` md5 on the Pi is `0995a9aec731b5c43f865a1d4527f77e` (78819 bytes, canonical NFC backend from entry 47).
- Remote desktop is live and browser-verified: wayvnc listens on `127.0.0.1:5900` (WebSocket mode) under the override unit `/etc/systemd/system/wayvnc.service` (User=z, `--websocket --gpu --verbose`); the control center proxies `/desktop` + `/desktop/websockify` + the vendored noVNC bundle. The bundle is the full upstream v1.6.0 tree (all 54 JS md5s verified). Security negotiation fixed (entry 49): `/etc/wayvnc/config` (md5 `be8339ad0f827305c19402aff0df8f33`, backup `/var/backups/wayvnc-config-20261228-145350.bak`) now has no TLS creds and `relax_encryption=true` → wayvnc offers `[rsa-aes256,rsa-aes128,apple-dh]` → noVNC picks ARD(30) + password. Full browser path verified via Playwright through the tunnel: connect → "Credentials are required" → password → **"Connected (unencrypted) to WayVNC"**, 1920×1080 canvas rendering real pixels, wayvnc journal confirms capture start + tight encoding.
- NFC: PN532 v1.6 verified on SPI (opens fine when `LIBNFC_DEVICE=pn532_spi:/dev/spidev0.0:500000` is set — bare `nfc-list` over SSH misses it). Scan/read/write/emulate API routes are deployed and exercised from the Pi: emulate start/stop/state cycle passed against the live service. No tag has been written yet (only the Kirby Amiibo is available and it does not present targets); a live no-prefix write test returned 503 "The tag was detected but its UID could not be read" with the reader healthy and 0 scan targets — i.e. no tag on the antenna.
- The user chose a temporary shared build password for the AP and control page. It is intentionally not recorded in this public repository; obtain it from the user if needed. Recommend distinct stronger credentials before regular field use.

Current topology is a private routed/NAT subnet, not an 802.1Q tagged VLAN. AP clients can initiate connections to the internet and any reachable uplink-LAN device, subject to that target's services/firewall. Upstream devices see the Pi's `wlan0` address and do not have a route to initiate sessions into `10.42.0.0/24`. Clients on the same AP are not isolated from each other by current rules.

## Code map

- `server.py`: local HTTP API, NetworkManager D-Bus profile management, uplink selector, AP/client status, NFC read/write/emulate, and the `/desktop*` noVNC/WS proxy.
- `ui/`: static phone/Retroid dashboard with the NFC panel.
- `deploy/cyberdeck-control.service`: constrained `cyberdeck-control` service account and resource limits.
- `deploy/49-cyberdeck-control.rules`: narrow Polkit actions for NetworkManager operations.
- `docs/ARCHITECTURE.md`: API, network model, security boundaries, and known limits.
- `docs/NFC.md`: PN532 wiring, bring-up, and current status.
- `docs/VPN.md`: home-VPN plan A (Pi as WireGuard server) and 7-step build plan; nothing installed yet.
- `docs/PI_ACCESS.md`: current trusted SSH method and privilege caveats.
- `docs/BUILD_JOURNAL.md`: full history and issue tracker.

## Access path

To work on the live Pi, the runtime must be trusted, attached to CyberdeckLab (or have another owner-approved route), and have the owner-provisioned SSH key outside Git. See `docs/PI_ACCESS.md`. Current access uses Pi host `10.42.0.1` with `HostKeyAlias=192.168.1.234` so strict verification uses the key already known for this Pi. The `z` SSH account currently has passwordless full sudo; this is a tracked security debt. Public GitHub access alone grants no Pi access.

## Highest-value next work

1. NFC write-path verification: put a tag (owned plain NTAG21x or the Kirby Amiibo) on the reader and write/read it back through the panel; the write route needs no UID prefix but has never been exercised against a real tag. If the reader reads 0 targets with a tag present, power-cycle/reseat the PN532 first. See [`docs/NFC.md`](NFC.md).
2. Build the home VPN per `docs/VPN.md` steps 1–7 (Pi as WireGuard server, `10.43.0.0/24`, masqueraded peers, `cyberdeck-vpn` nft table). Nothing is installed yet; verify `wg` availability again first.
3. Wayvnc persistence: the override unit `/etc/systemd/system/wayvnc.service` (User=z) is the live one and restarts cleanly; decide whether it should also survive a reboot (verify `wayvnc.service` enablement across reboots) and clean up the stale `wayvnc-control.service`/`wayvnc-generate-keys.service` leftovers.
4. Make password-change/rollback behavior safer and replace temporary shared credentials with distinct strong values when the user is ready.
5. A7000 strain relief, portable power plan, and 3D-printed housing; decide the Pi Zero 2 W role (offload vs. separate desktop).
6. Evaluate WPA-Enterprise/captive-portal support only when needed. Do not claim support in the current profile manager.

No tests were run during the last documentation pass. Live checks are recorded in the journal; distinguish those from a formal test suite.
