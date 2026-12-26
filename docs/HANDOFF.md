# Next-agent handoff

Read this page first for a current snapshot, then follow [`AGENTS.md`](../AGENTS.md), [`docs/ARCHITECTURE.md`](ARCHITECTURE.md), [`docs/PI_ACCESS.md`](PI_ACCESS.md), and the latest build-journal entries.

## Project and current branch

- Public repository: <https://github.com/Str8Sp5der/personal-security-cyberdeck>
- Default branch: `main`; local workspace should track `origin/main`.
- Keep the journal current with verified state, decisions, issues, skills practiced, and AI use. Never commit credentials or private keys.

## Live system snapshot

Last verified on the Pi 400:

- `cyberdeck-ap` is active/autoconnect on A7000 `wlan1`, SSID `CyberdeckLab`, address `10.42.0.1/24`.
- The last uplink switch test moved `wlan0` to the phone hotspot (`172.20.10.10/28` via `172.20.10.1`) while the AP client kept `10.42.0.145`. Automatic mode later switched back to the saved home uplink (`192.168.1.234/24` via `192.168.1.254`). Both saved profiles have priority `0`; equal-priority profiles can switch based on signal after repeated scans. The exact trigger was not logged.
- The user's AP client had DHCP address `10.42.0.145`; it appeared in the dashboard as `Unnamed Wi-Fi device` with IP/MAC because no friendly hostname was provided.
- NetworkManager shared mode is active. Its `nm-shared-wlan1` nftables table forwards AP-client traffic and masquerades it out the active uplink. DNS listens on `10.42.0.1:53`, DHCP on UDP 67. AP client DNS resolution and Pi HTTPS connectivity were observed.
- From the AP client, a direct DNS query to the home uplink gateway `192.168.1.254` succeeded. The same query to the phone-hotspot gateway `172.20.10.1` timed out, likely because that gateway did not answer the service request; this is not evidence of an allowlist.
- The user reported that internet continued working after switching from home Wi-Fi to the phone hotspot. No home-internet outage was needed for the check.
- The local control service is enabled and running at `http://10.42.0.1:8080`.
- The user chose a temporary shared build password for the AP and control page. It is intentionally not recorded in this public repository; obtain it from the user if needed. Recommend distinct stronger credentials before regular field use.

Current topology is a private routed/NAT subnet, not an 802.1Q tagged VLAN. AP clients can initiate connections to the internet and any reachable uplink-LAN device, subject to that target's services/firewall. Upstream devices see the Pi's `wlan0` address and do not have a route to initiate sessions into `10.42.0.0/24`. Clients on the same AP are not isolated from each other by current rules.

## Code map

- `server.py`: local HTTP API, NetworkManager D-Bus profile management, uplink selector, AP/client status.
- `ui/`: static phone/Retroid dashboard.
- `deploy/cyberdeck-control.service`: constrained `cyberdeck-control` service account and resource limits.
- `deploy/49-cyberdeck-control.rules`: narrow Polkit actions for NetworkManager operations.
- `docs/ARCHITECTURE.md`: API, network model, security boundaries, and known limits.
- `docs/PI_ACCESS.md`: current trusted SSH method and privilege caveats.
- `docs/BUILD_JOURNAL.md`: full history and issue tracker.

## Access path

To work on the live Pi, the runtime must be trusted, attached to CyberdeckLab (or have another owner-approved route), and have the owner-provisioned SSH key outside Git. See `docs/PI_ACCESS.md`. Current access uses Pi host `10.42.0.1` with `HostKeyAlias=192.168.1.234` so strict verification uses the key already known for this Pi. The `z` SSH account currently has passwordless full sudo; this is a tracked security debt. Public GitHub access alone grants no Pi access.

## Highest-value next work

1. Baseline AP-client DHCP, DNS, and HTTPS access are now verified. If validating an uplink LAN target, choose a service known to be listening; one gateway answered DNS while the phone hotspot gateway did not.
2. Verify access to another actual uplink-LAN service if a reachable target is available. Respect that target's own authorization and firewall. Do not add a per-device allowlist; the user wants normal outbound access to reachable uplink devices.
3. Ask whether same-AP clients should be able to communicate; current rules permit it.
4. Make password-change/rollback behavior safer and replace temporary shared credentials with distinct strong values when the user is ready.
5. PN532 SPI detection is verified as `PN532 v1.6`, and the authenticated scan panel is deployed. Next, have the user view it on the AP and, if they have a plain owned tag, test a read; no tag has been scanned yet. See [`docs/NFC.md`](NFC.md). Later add A7000 strain relief and measure portable power needs.
6. Evaluate WPA-Enterprise/captive-portal support only when needed. Do not claim support in the current profile manager.
7. After NFC work, decide whether the user wants a separate VPN endpoint into their home LAN; current AP sharing is routed/NAT and does not create a VPN.

No tests were run during the last documentation pass. Live checks are recorded in the journal; distinguish those from a formal test suite.
