# Next-agent handoff

Read this page first for a current snapshot, then follow [[AGENTS]], [[ARCHITECTURE]], [[PI_ACCESS]], and the latest build-journal entries.

## Project and current branch

- Public repository: <https://github.com/Str8Sp5der/personal-security-cyberdeck>
- Default branch: `main`; local workspace should track `origin/main`. Repo `main` is at `95d32f8` (pushed; confirmed against `git ls-remote origin main` 2026-12-28) with a clean worktree. The idle-stop watchdog fix (`16f4235`) and [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|entry 52]] docs (`95d32f8`) are committed; the deployed `server.py` md5 `5126bc7075abe547623a7909242d20cb` matches the working copy.
- Keep the journal current with verified state, decisions, issues, skills practiced, and AI use. Never commit credentials or private keys.

## Live system snapshot

Last verified on the Pi 400 (Dec 28 2026, [[BUILD_JOURNAL#Entry 51 — Wired ethernet client access: eth0 bridged into the AP segment (10.42.0.0/24)|entry 51]]–[[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|52]]):

- AP + uplink profiles verified. `cyberdeck-ap` is active/autoconnect on A7000 `wlan1`, SSID `CyberdeckLab`, address `10.42.0.1/24`; `wlan0` is on the home uplink at `192.168.1.159/24`. The AP is now a **bridge slave** of `br0` (eth0 + wlan1 on 10.42.0.0/24, one DHCP scope + one NAT rule, `ipv4.method=shared` on br0). Physical plug-in acceptance test still pending (I-09).
- The control center is deployed and live at `http://10.42.0.1:8080`: login/session, status, profile CRUD, Wi-Fi scan, AP settings, connected devices, and the NFC panel. `server.py` with the self-rearming idle-stop watchdog is deployed; md5 on the Pi is `5126bc7075abe547623a7909242d20cb`, service PID 6216.
- All backend-review fixes are deployed: B1 → RLock around shared state, m1 → UTF-8 byte checks, M1 → Type 4 write via full MFD dump, M2 → signal/reap/infile cleanup, m2 → upstream WS buffer cap. NFC write-to-any-tag UX is fixed (`uid_prefix` optional end-to-end).
- NFC: PN532 detected; Type 4 NDEF emulation phone-verified (journal [[BUILD_JOURNAL#Entry 37 — Phone read an emulated NDEF tag|entry 37]]). Scan/read/emulate API routes exercised from the Pi. No tag has been written yet — the write path is blocked on hardware until a tag is on the reader. See [[NFC]].
- Remote desktop stack is deployed at `/opt/cyberdeck-control/desktop/`. The client-side `rfb.js` VNC_AUTH-preference patch and wayvnc `allow_broken_crypto=true` are applied; full browser flow (Connect → credentials → canvas) verified end-to-end over HTTP ([[BUILD_JOURNAL#Entry 49 — noVNC desktop verified end-to-end in a real browser; wayvnc security-types root cause found and fixed|entry 49]]–[[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|52]]).
- **On-demand VNC verified**: `wayvnc.service` disabled at boot, starts on demand via polkit-authorized D-Bus calls. The idle-stop **single-shot-Timer bug is fixed** (self-rearming tick + `desktop_touch()` on start attempt; [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|entry 52]]) — verified live: instrumented build logged "on-demand wayvnc stopped after idle" for the first time; clean build verified start-arm (`ready=True` at 16:51:49), a fresh stream, and a live user session correctly holding refs. A 15 s-cadence probe line in wayvnc's journal is the benign `/api/status` `_desktop_listening()` TCP check.
- **Undervoltage under load (I-10)**: `get_throttled` = `0x50000` (occurred, recovered; not currently throttling) under VNC load. Current PSU is marginal for streaming; needs a proper 5.1 V/3 A supply. See [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|entry 52]].
- **VNC resource caps verified ([[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|entry 52]])**: wayvnc `MemoryMax=128M`/`CPUQuota=50%`, control center `MemoryMax=128M`/`CPUQuota=20%`; wayvnc disabled at boot, starts on demand, idle-stops ~60s after refs hit 0. Idle footprint 0.1% CPU / 99 MB. No separate cgroup for NFC/Wi-Fi yet (I-11, minor).
- The user chose a temporary shared build password for the AP and control page (`Cyberdeck1!`, also the VNC password). It is intentionally not recorded in this public repository; obtain it from the user if needed. Recommend distinct stronger credentials before regular field use.

Current topology is a private routed/NAT subnet, not an 802.1Q tagged VLAN. AP clients can initiate connections to the internet and any reachable uplink-LAN device, subject to that target's services/firewall. Upstream devices see the Pi's `wlan0` address and do not have a route to initiate sessions into `10.42.0.0/24`. Clients on the same AP are not isolated from each other by current rules. Wired clients on eth0 now join the same segment via the bridge.

## Active / in progress

- ~~Commit the `server.py` idle-stop fix + [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|entry 52]] + I-10 tracker update and push to `origin/main`.~~ Done 2026-12-28: `16f4235` (fix) + `95d32f8` (docs) pushed; worktree clean.
- Physical ethernet acceptance test (I-09): user plugs a cable from Pi eth0 into a device → expect 10.42.0.x lease in ~10 s, `http://10.42.0.1:8080/` reachable, internet works. If it fails, I-09 in the tracker has the diagnosis steps.
- Undervoltage guidance (I-10): recommend a proper 5.1 V/3 A PSU or low-drop cable; re-check `vcgencmd get_throttled` after the swap.
- Stop the port-80 forwarder when done — it is test-only (`sudo kill $(pgrep -f origin-forward.py)` on the Pi; runs as root).

## Code map

- `server.py`: local HTTP API, NetworkManager D-Bus profile management, uplink selector, AP/client status, NFC read/write/emulate, the `/desktop*` noVNC/WS proxy, and the polkit-authorized on-demand wayvnc lifecycle (D-Bus start/stop, idle-stop timer).
- `ui/`: static phone/Retroid dashboard with the NFC panel and the "Open desktop" button.
- `deploy/cyberdeck-control.service`: constrained `cyberdeck-control` service account and resource limits.
- `deploy/49-cyberdeck-control.rules`: narrow Polkit actions for NetworkManager operations and the wayvnc on-demand D-Bus calls.
- [[ARCHITECTURE]]: API, network model, security boundaries, and known limits.
- [[NFC]]: PN532 wiring, bring-up, and current status.
- [[VPN]]: home-VPN plan A (Pi as WireGuard server) and 7-step build plan; nothing installed yet.
- [[PI_ACCESS]]: current trusted SSH method and privilege caveats.
- [[BUILD_JOURNAL]]: full history and issue tracker.

## Access path

- Pi SSH: `ssh -o BatchMode=yes -i work/ssh/cyberdeck_pi400_ed25519 z@192.168.1.159`. The runtime must be trusted, on the home uplink or attached to CyberdeckLab, and have the owner-provisioned SSH key outside Git. See [[PI_ACCESS]].
- Laptop is on `SARI FAMILY` at `192.168.1.232`; there is no direct route to `10.42.0.1` from it, which is why the port-80 origin forwarder exists for browser testing.
- The `z` SSH account currently has passwordless full sudo; this is a tracked security debt. Public GitHub access alone grants no Pi access.

## Highest-value next work

1. Physical ethernet acceptance test (I-09): plug a cable from Pi eth0 into a device → expect 10.42.0.x lease in ~10 s, browse `http://10.42.0.1:8080/`, internet works; unplug/replug recycles cleanly; two clients coexist. If it fails, I-09 has diagnosis steps.
2. Undervoltage guidance (I-10): proper 5.1 V/3 A PSU or low-drop cable; re-check `vcgencmd get_throttled` after the swap.
3. Stop the port-80 forwarder (test-only) when browser testing is done: `sudo kill $(pgrep -f origin-forward.py)` on the Pi.
4. ~~Commit and push the `server.py` idle-stop fix + docs ([[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|entry 52]], I-10, HANDOFF refresh) to `origin/main`.~~ Done 2026-12-28 (`16f4235`, `95d32f8`).
5. NFC write-path verification: put a tag (owned plain NTAG21x) on the reader and write/read it back through the panel. If the reader reads 0 targets with a tag present, power-cycle/reseat the PN532 first. See [[NFC]].
6. Brainstorm the Pi Zero 2 W split (host web page + AP on the Pi Zero 2 W vs. the Pi 400).
7. Later: build the home VPN per [[VPN]] (Pi as WireGuard server, `10.43.0.0/24`, masqueraded peers, `cyberdeck-vpn` nft table); clean up the stale `wayvnc-control.service`/`wayvnc-generate-keys.service` leftovers; A7000 strain relief, portable power plan, and 3D-printed housing; replace temporary shared credentials with distinct strong values. Evaluate WPA-Enterprise/captive-portal support only when needed.

No tests were run during the last documentation pass. Live checks are recorded in the journal; distinguish those from a formal test suite.