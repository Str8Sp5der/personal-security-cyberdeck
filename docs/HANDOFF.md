# Next-agent handoff

Read this page first for a current snapshot, then follow [`AGENTS.md`](../AGENTS.md), [`docs/ARCHITECTURE.md`](ARCHITECTURE.md), [`docs/PI_ACCESS.md`](PI_ACCESS.md), and the latest build-journal entries.

## Project and current branch

- Public repository: <https://github.com/Str8Sp5der/personal-security-cyberdeck>
- Default branch: `main`; local workspace should track `origin/main`. Repo `main` is at `1fec256` (pushed). About 7 files are modified-uncommitted locally on top of it; see "Highest-value next work".
- Keep the journal current with verified state, decisions, issues, skills practiced, and AI use. Never commit credentials or private keys.

## Live system snapshot

Last verified on the Pi 400:

- AP + uplink profiles verified. `cyberdeck-ap` is active/autoconnect on A7000 `wlan1`, SSID `CyberdeckLab`, address `10.42.0.1/24`; `wlan0` is on the home uplink at `192.168.1.159/24`. AP mode is routed/NAT via NetworkManager shared mode: its `nm-shared-wlan1` nftables table forwards and masquerades AP-client traffic, and dnsmasq listens on `10.42.0.1:53` with DHCP on UDP 67. AP-client DNS resolution and Pi HTTPS connectivity were observed from a client at `10.42.0.145`.
- The control center is deployed and live at `http://10.42.0.1:8080`: login/session, status, profile CRUD, Wi-Fi scan, AP settings, connected devices, and the NFC panel. `server.py` v7 is deployed; md5 on the Pi is `094799fefa048e42e66b15f169444fb1`.
- All backend-review fixes are deployed: B1 → RLock around shared state, m1 → UTF-8 byte checks, M1 → Type 2 write via full MFD dump, M2 → signal/reap/infile cleanup, m2 → upstream WS buffer cap. NFC write-to-any-tag UX is fixed (`uid_prefix` optional end-to-end).
- NFC: PN532 detected; Type 4 NDEF emulation phone-verified (journal entry 37). Scan/read/emulate API routes exercised from the Pi. No tag has been written yet — the write path is blocked on hardware until a tag is on the reader. See [`docs/NFC.md`](NFC.md).
- Remote desktop stack is deployed. The noVNC bundle lives at `/opt/cyberdeck-control/desktop/` in a v1.5.0-style layout; the control center proxies `/desktop` and the vendored bundle. A CSS pointer-events bug was fixed in `styles.css:322` (removed `pointer-events: none` from `.desktop-open[aria-disabled="true"]`).
- **On-demand VNC** (newest work): `wayvnc.service` is disabled but starts on demand via polkit-authorized D-Bus calls from `server.py`. Lifecycle verified through the API: start/stop work, RFB-over-WS e2e PASS, and the idle stop fires ~60s after refs hit 0. Note: `wayvnc.service` is currently RUNNING (left over from a browser warm-up click) despite being disabled.
- **Browser flow verified end-to-end**: an origin forwarder on the Pi (`/tmp/origin-forward.py`, running as root on :80) rewrites Host/Origin to `10.42.0.1:8080`. A laptop browser on `http://192.168.1.159/` loads the page, logs in, and clicks "Open desktop" → the status pill goes Idle → Starting → Streaming; wayvnc starts and the WS bridge is confirmed working.
- The user chose a temporary shared build password for the AP and control page. It is intentionally not recorded in this public repository; obtain it from the user if needed. Recommend distinct stronger credentials before regular field use.

Current topology is a private routed/NAT subnet, not an 802.1Q tagged VLAN. AP clients can initiate connections to the internet and any reachable uplink-LAN device, subject to that target's services/firewall. Upstream devices see the Pi's `wlan0` address and do not have a route to initiate sessions into `10.42.0.0/24`. Clients on the same AP are not isolated from each other by current rules.

## Active / in progress

- **noVNC credential submission over HTTP** — root cause identified: `window.crypto.subtle` is undefined in an insecure (HTTP) context, so the ARD/RSA-AES auth paths crash. Planned fix: patch `_negotiateSecurity()` in the deployed `core/rfb.js` to prefer VNC_AUTH (security type 2, pure-JS DES), which does not need WebCrypto. A research agent was dispatched to verify this and produce the exact patch; apply it, deploy, and verify the full browser flow (Connect → credentials → canvas renders).
- After the stream is verified: close the tab, wait ~75s, and confirm the idle stop fires (`systemctl is-active wayvnc` should read `inactive`).
- Stop the port-80 forwarder when done — it is test-only (`pgrep -f origin-forward.py`, kill by PID).
- Final docs update, then commit and push all remaining changes.

## Code map

- `server.py`: local HTTP API, NetworkManager D-Bus profile management, uplink selector, AP/client status, NFC read/write/emulate, the `/desktop*` noVNC/WS proxy, and the polkit-authorized on-demand wayvnc lifecycle (D-Bus start/stop, idle-stop timer).
- `ui/`: static phone/Retroid dashboard with the NFC panel and the "Open desktop" button.
- `deploy/cyberdeck-control.service`: constrained `cyberdeck-control` service account and resource limits.
- `deploy/49-cyberdeck-control.rules`: narrow Polkit actions for NetworkManager operations and the wayvnc on-demand D-Bus calls.
- `docs/ARCHITECTURE.md`: API, network model, security boundaries, and known limits.
- `docs/NFC.md`: PN532 wiring, bring-up, and current status.
- `docs/VPN.md`: home-VPN plan A (Pi as WireGuard server) and 7-step build plan; nothing installed yet.
- `docs/PI_ACCESS.md`: current trusted SSH method and privilege caveats.
- `docs/BUILD_JOURNAL.md`: full history and issue tracker.

## Access path

- Pi SSH: `ssh -o BatchMode=yes -i work/ssh/cyberdeck_pi400_ed25519 z@192.168.1.159`. The runtime must be trusted, on the home uplink or attached to CyberdeckLab, and have the owner-provisioned SSH key outside Git. See `docs/PI_ACCESS.md`.
- Laptop is on `SARI FAMILY` at `192.168.1.232`; there is no direct route to `10.42.0.1` from it, which is why the port-80 origin forwarder exists for browser testing.
- The `z` SSH account currently has passwordless full sudo; this is a tracked security debt. Public GitHub access alone grants no Pi access.

## Highest-value next work

1. Apply the noVNC security-type patch (prefer VNC_AUTH type 2 over HTTP, avoiding `crypto.subtle`), deploy it, and verify the full browser flow: Connect → credentials → canvas renders.
2. Confirm the idle stop: close the tab, wait ~75s, and check `systemctl is-active wayvnc` returns `inactive`.
3. Stop the port-80 forwarder (test-only): `pgrep -f origin-forward.py`, kill by PID.
4. Commit and push all remaining changes (repo `main` is at `1fec256`; ~7 files modified-uncommitted locally).
5. NFC write-path verification: put a tag (owned plain NTAG21x) on the reader and write/read it back through the panel. If the reader reads 0 targets with a tag present, power-cycle/reseat the PN532 first. See [`docs/NFC.md`](NFC.md).
6. Brainstorm the Pi Zero 2 W split (host web page + AP on the Pi Zero 2 W vs. the Pi 400).
7. Later: build the home VPN per `docs/VPN.md` (Pi as WireGuard server, `10.43.0.0/24`, masqueraded peers, `cyberdeck-vpn` nft table); clean up the stale `wayvnc-control.service`/`wayvnc-generate-keys.service` leftovers; A7000 strain relief, portable power plan, and 3D-printed housing; replace temporary shared credentials with distinct strong values. Evaluate WPA-Enterprise/captive-portal support only when needed.

No tests were run during the last documentation pass. Live checks are recorded in the journal; distinguish those from a formal test suite.