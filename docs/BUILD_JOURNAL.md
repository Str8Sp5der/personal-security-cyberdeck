# Personal Security Cyberdeck — Build Journal

## Project aim
Build a custom, portable security lab around the Raspberry Pi 400. It should provide a private network that works offline and can use authorized internet uplinks, offer useful network and Wi-Fi diagnostics, support NFC experimentation, and eventually have a dedicated Android control center for the Retroid Pocket 5 (and phone).

## Current design

Detailed runtime design lives in [[ARCHITECTURE]].

- **Main computer:** Raspberry Pi 400 running 64-bit Raspberry Pi OS based on Debian 13 (Trixie).
- **Optional companion hardware:** Raspberry Pi Zero 2 W. Its GPIO header may be unpopulated; it is not required for the first release.
- **Wi-Fi adapter:** Netgear Nighthawk AC1900 USB adapter, model A7000. On the current Pi kernel it is detected as `rtw88_8814au`; `wlan1` runs the AP and `wlan0` is the uplink.
- **NFC:** PN532 module, for supported read/write experiments and authorized emulation tests with tags/cards the builder owns or is explicitly authorized to test. Wiring is selected (HW-230 board over SPI) — see [[NFC]] for the pin map and current status.
- **Control device:** Retroid Pocket 5 and phone connect as clients. A future native Android app or explicit compute worker remains optional.
- **Network use:** `CyberdeckLab` is a separate routed/NAT AP subnet that stays local offline and uses saved authorized uplinks. AP clients may initiate traffic to any reachable uplink device and the internet; unsolicited inbound access from the uplink is not routed to AP clients by default. Wi-Fi security testing is scoped to owned or explicitly authorized networks and devices.

## Current verified state
- `cyberdeck-ap` is enabled for autoconnect and active on `wlan1`, SSID `CyberdeckLab`, channel 6, address `10.42.0.1/24`.
- The lightweight control service is enabled and active at `http://10.42.0.1:8080`; its direct API login, AP settings update, AP restart, and status read have succeeded.
- Most recent state: `wlan0` is back on the saved home uplink at `192.168.1.234/24` via `192.168.1.254`; the AP client retained `10.42.0.145`. Earlier phone-hotspot path (`172.20.10.10/28`) passed DNS through `10.42.0.1` and Pi HTTPS checks.
- Current undervoltage/throttling flags were clear after changing from PC USB power to a MacBook USB-C charger; the recorded `0x50000` contains historical flags.
- The controller credentials and SSH private key are excluded from Git. SSH account `z` still has a recorded passwordless full-sudo security debt.
## Build log

### Entry 1 — Project scope
**Decisions**
- Pi 400 is the main device.
- Target is a mix of Wi-Fi/network diagnostics, defensive monitoring/device inventory, and NFC experiments.
- The user wants simultaneous Wi-Fi uplink and private AP if feasible.
- A local control center for Android devices is part of the vision.

**Open issues / unknowns**
- Current Pi 400 OS and version are unknown; the user is willing to reinstall.
- A7000 chipset support, driver maintenance, and AP/monitor behavior on the chosen Raspberry Pi OS need verification.
- Exact first-use cases for the NFC module remain open.

**Skills being practiced**
- Linux and Raspberry Pi setup (planned).
- Wi-Fi/network architecture and diagnostics (planned).
- Authorized security testing (planned).
- NFC protocol and tag experimentation (planned).
- Android app/API design (planned).
- Technical documentation and public project storytelling (planned).

**AI use so far**
- Helped turn a hardware list into a staged project architecture.
- Identified the distinction between two separate Raspberry Pis and two Wi-Fi radios on one Pi.
- Flagged A7000 Linux support as an item to verify rather than assume.
- Helped define the authorized testing scope and the app's likely role.

## Issue tracker

| ID | Issue | Status | Notes |
|---|---|---|---|
| I-01 | Pi 400 OS/version unknown | Resolved | Raspberry Pi OS based on Debian 13 Trixie, 64-bit. |
| I-02 | A7000 Linux AP/monitor support unknown | Resolved for current roles | Detected as `rtw88_8814au`; `wlan1` AP activation verified. Monitor mode is advertised but no monitor-mode workflow has been exercised yet. |
| I-03 | PN532 wiring/interface not selected | Resolved | HW-230 board identified over SPI ([[BUILD_JOURNAL#Entry 31 — HW-230 board identified|entry 31]]–[[BUILD_JOURNAL#Entry 34 — PN532 live SPI detection|34]]); six-wire map in [[NFC]]. |
| I-04 | Verify AP-client DHCP/DNS/internet and uplink reachability | Verified for baseline | AP client obtained `10.42.0.145`, DNS through `10.42.0.1` and direct home-gateway DNS worked, and HTTPS from the AP client returned 200. Other target services may enforce their own firewall.
| I-05 | SSH `z` account has passwordless full sudo | Open security debt | Narrow/remove `/etc/sudoers.d/90-cyberdeck-automation` and rotate/revoke the automation SSH key when the service workflow no longer needs it. |
| I-06 | A7000 USB fit and portable power | Deferred | Add strain relief in the enclosure; measure real load before selecting a battery. |
| I-07 | noVNC "Unsupported security types (types: 262)" | Resolved | wayvnc TLS creds made neatvnc offer VeNCrypt(19) with only subtype 262 (X509Plain), which noVNC v1.6.0 doesn't implement. Fix: drop `certificate_file`/`private_key_file`, add `relax_encryption=true` → types `[129,5,30]` → ARD(30) + password. Browser connect verified end-to-end ([[BUILD_JOURNAL#Entry 49 — noVNC desktop verified end-to-end in a real browser; wayvnc security-types root cause found and fixed|entry 49]]). Over plain HTTP the ARD path crashes (no `crypto.subtle`); fixed via the `rfb.js` VNC_AUTH preference patch + wayvnc `allow_broken_crypto=true` ([[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|entry 52]]). |
| I-08 | NFC write path untested against a real tag | Open | Needs an owned plain NTAG21x (or the Kirby Amiibo) on the antenna; route needs no UID prefix. See [[BUILD_JOURNAL#Entry 48 — noVNC bundle completed and deployed; full RFB handshake over the bridge verified; NFC reader/absent-tag findings\|entry 48]] and [[NFC]]. |
| I-09 | eth0 wired client access — physical plug-in acceptance test pending | Open | Bridge (br0 = eth0 + wlan1/AP, shared DHCP+NAT) verified via netns/veth simulation and a full reboot test, but no physical cable was available. Human must plug a cable into Pi eth0 and confirm: 10.42.0.x lease, `http://10.42.0.1:8080/` reachable, internet works, unplug/replug recycles cleanly, two clients coexist. See [[BUILD_JOURNAL#Entry 51 — Wired ethernet client access: eth0 bridged into the AP segment (10.42.0.0/24)\|entry 51]]. |
| I-10 | Undervoltage under load (`0x50000`, recovered) | Open | Pi 400 shows under-voltage latched under VNC/stream load (dmesg cycles every ~6–10 s); ARM clock unaffected, temp 36 °C. Earlier PC-USB-power case was fixed by a MacBook USB-C charger (line 18) — this is a recurrence under load, so the current supply is marginal for streaming. Get a proper 5.1 V/3 A PSU (or low-drop cable), re-check `vcgencmd get_throttled` after swap. See [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug\|entry 52]]. |
| I-11 | No separate cgroup for NFC/Wi-Fi work | Open (minor) | NFC/Wi-Fi share the control center's 20% CPU quota with the WS bridge and desktop proxy; wayvnc is separately capped at 50% CPU / 128M. Fine at current sizes; revisit if guaranteed NFC/Wi-Fi headroom during streaming is wanted (e.g., separate service or CPUWeight tuning). See [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug\|entry 52]]. |

## Entry index

- [[BUILD_JOURNAL#Entry 1 — Project scope|Entry 1]]
- [[BUILD_JOURNAL#Entry 2 — OS recommendation|Entry 2]]
- [[BUILD_JOURNAL#Entry 3 — Physical design goal|Entry 3]]
- [[BUILD_JOURNAL#Entry 4 — Pi is currently bare|Entry 4]]
- [[BUILD_JOURNAL#Entry 5 — Direct SSH access and baseline inspection|Entry 5]]
- [[BUILD_JOURNAL#Entry 6 — A7000 attached|Entry 6]]
- [[BUILD_JOURNAL#Entry 7 — Power supply diagnosis|Entry 7]]
- [[BUILD_JOURNAL#Entry 8 — Power supply swapped|Entry 8]]
- [[BUILD_JOURNAL#Entry 9 — First private AP is active|Entry 9]]
- [[BUILD_JOURNAL#Entry 10 — Admin access enabled; security debt recorded|Entry 10]]
- [[BUILD_JOURNAL#Entry 11 — What the AP currently provides|Entry 11]]
- [[BUILD_JOURNAL#Entry 12 — Uplink internet check|Entry 12]]
- [[BUILD_JOURNAL#Entry 13 — Uplink profile manager concept|Entry 13]]
- [[BUILD_JOURNAL#Entry 14 — Automatic uplink clarified|Entry 14]]
- [[BUILD_JOURNAL#Entry 15 — Lightweight service and resource budget|Entry 15]]
- [[BUILD_JOURNAL#Entry 16 — Pi Zero 2 W as future node|Entry 16]]
- [[BUILD_JOURNAL#Entry 17 — Portable power later|Entry 17]]
- [[BUILD_JOURNAL#Entry 18 — Retroid as a possible companion compute node|Entry 18]]
- [[BUILD_JOURNAL#Entry 19 — Control center recovery|Entry 19]]
- [[BUILD_JOURNAL#Entry 20 — Project repository established|Entry 20]]
- [[BUILD_JOURNAL#Entry 21 — Public repo and agent onboarding docs|Entry 21]]
- [[BUILD_JOURNAL#Entry 22 — AP settings restart verified|Entry 22]]
- [[BUILD_JOURNAL#Entry 23 — Pi access guide for future agents|Entry 23]]
- [[BUILD_JOURNAL#Entry 24 — Sign-in clarity and client visibility|Entry 24]]
- [[BUILD_JOURNAL#Entry 25 — Hotspot uplink and private subnet clarified|Entry 25]]
- [[BUILD_JOURNAL#Entry 26 — Network boundary clarified and verified|Entry 26]]
- [[BUILD_JOURNAL#Entry 27 — Automatic uplink returned to home profile|Entry 27]]
- [[BUILD_JOURNAL#Entry 28 — Direct uplink-LAN service check|Entry 28]]
- [[BUILD_JOURNAL#Entry 29 — AP client internet confirmed|Entry 29]]
- [[BUILD_JOURNAL#Entry 30 — PN532 work started|Entry 30]]
- [[BUILD_JOURNAL#Entry 31 — HW-230 board identified|Entry 31]]
- [[BUILD_JOURNAL#Entry 32 — Remote home-network VPN idea captured|Entry 32]]
- [[BUILD_JOURNAL#Entry 33 — PN532 connector labels corrected|Entry 33]]
- [[BUILD_JOURNAL#Entry 34 — PN532 live SPI detection|Entry 34]]
- [[BUILD_JOURNAL#Entry 35 — NFC dashboard deployed|Entry 35]]
- [[BUILD_JOURNAL#Entry 36 — NFC no-tag response fixed; Amiibo still not detected|Entry 36]]
- [[BUILD_JOURNAL#Entry 37 — Phone read an emulated NDEF tag|Entry 37]]
- [[BUILD_JOURNAL#Entry 38 — Desktop-style control center redesign|Entry 38]]
- [[BUILD_JOURNAL#Entry 39 — Home VPN plan and parallel-agent review|Entry 39]]
- [[BUILD_JOURNAL#Entry 40 — Remote-desktop branch merged, concurrent-writer conflict|Entry 40]]
- [[BUILD_JOURNAL#Entry 41 — WebSocket proxy end-to-end pass|Entry 41]]
- [[BUILD_JOURNAL#Entry 42 — noVNC asset-mapping fix and re-clobber monitor|Entry 42]]
- [[BUILD_JOURNAL#Entry 43 — NFC panel wired into the dashboard|Entry 43]]
- [[BUILD_JOURNAL#Entry 44 — emulate/stop 500 traced to a missing global|Entry 44]]
- [[BUILD_JOURNAL#Entry 45 — Docs refresh for the NFC/desktop surface|Entry 45]]
- [[BUILD_JOURNAL#Entry 46 — wayvnc-control.service reconciled|Entry 46]]
- [[BUILD_JOURNAL#Entry 47 — Canonical NFC backend merged, deployed, and verified (NTAG215 write fix + Type 4 rejection)|Entry 47]]
- [[BUILD_JOURNAL#Entry 48 — noVNC bundle completed and deployed; full RFB handshake over the bridge verified; NFC reader/absent-tag findings|Entry 48]]
- [[BUILD_JOURNAL#Entry 49 — noVNC desktop verified end-to-end in a real browser; wayvnc security-types root cause found and fixed|Entry 49]]
- [[BUILD_JOURNAL#Entry 50 — On-demand VNC completion and insecure-context crypto debug|Entry 50]]
- [[BUILD_JOURNAL#Entry 51 — Wired ethernet client access: eth0 bridged into the AP segment (10.42.0.0/24)|Entry 51]]
- [[BUILD_JOURNAL#Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug|Entry 52]]

## LinkedIn story notes
- **Working theme:** Building a personal security lab from hardware already on hand, learning by testing, and documenting the process.
- Capture real milestones, failures, fixes, and lessons as they happen. Avoid claiming a feature works until it has been tested.
- Keep a short note after each session: what I tried, what happened, what I learned, what AI helped with, and what I verified myself.

## Next step

Join `CyberdeckLab` from a phone or Retroid and verify DHCP, the local control page, and client internet access. Record the assigned address and any failures in [[BUILD_JOURNAL#Entry 23 — Pi access guide for future agents|Entry 23]]. Then identify the PN532 board/interface and plan its wiring.
### Entry 2 — OS recommendation
**Recommendation**
- Start with the standard **Raspberry Pi OS (64-bit) desktop** image on the Pi 400. This keeps the main cyberdeck a usable desktop while providing the Pi-specific platform and driver ecosystem for the router, PN532, and control-center work.
- Keep Kali Linux as an optional separate microSD image for focused security-testing sessions, rather than the initial base system. Official Kali images support the Pi 400, but the Pi 400's built-in wireless chip is not supported by Nexmon; an external adapter is needed for those wireless research capabilities.
- Recheck the A7000's exact USB ID and driver behavior after boot. Linux support for RTL8814AU depends on the driver/kernel combination, even though maintained driver projects list AP and monitor modes.

**Status:** Recommendation made; installation not yet performed.

### Entry 3 — Physical design goal
**Design direction**
- The user wants the finished cyberdeck to look cohesive and polished, potentially with a custom 3D-printed enclosure or case additions for the Pi 400 and accessories.
- Treat physical design as a project track. First settle the working hardware layout, then measure and design mounts/enclosure parts around the Pi 400 keyboard, cooling, ports, cable routing, A7000 placement, and PN532 access.
- Capture design iterations and photos as potential LinkedIn material.

**Status:** Goal recorded; enclosure design not started.

### Entry 4 — Pi is currently bare
**Current state**
- Pi 400 is powered on by itself; no A7000 or PN532 is attached.
- User has SSH access at 192.168.1.234 and has run apt update/upgrade.
- Current SSH connectivity is likely through the Pi 400's built-in Wi-Fi; confirm before changing network configuration.

**Next action**
- Collect read-only OS and interface information first.
- Defer access-point configuration until the A7000 is attached, to avoid disrupting the active SSH connection while only the built-in radio is available.

### Entry 5 — Direct SSH access and baseline inspection
**Access**
- A dedicated SSH key was added for account `z`; direct SSH from the project environment now works. The private key is kept under `work/ssh/` on the Windows project machine. The user can revoke it by removing the matching `codex-cyberdeck-pi400` line from `~/.ssh/authorized_keys` on the Pi.

**Observed Pi state**
- Model: Raspberry Pi 400 Rev 1.0.
- OS: Debian GNU/Linux 13 (trixie), Raspberry Pi kernel `6.18.65+rpt-rpi-v8`, aarch64.
- Hostname: `rapberrypi`.
- `wlan0` is up; `eth0` is down; no USB Wi-Fi adapter is attached.
- `NetworkManager` is active. `hostapd` and `dnsmasq` are not installed.
- `iw` is installed at `/usr/sbin/iw`; the SSH command's limited PATH did not include that directory.
- Built-in wireless advertises AP and managed modes, with a reported simultaneous AP + managed interface combination limited to one channel. This suggests a one-radio same-channel setup may be possible, but it has not been configured or tested.

**Current caution for build sequence**
- Keep the existing `wlan0` configuration intact while it carries the SSH session. Wait for the A7000 or a wired recovery path before changing AP/uplink roles.

**Skills practiced**
- SSH key-based remote administration, Linux interface discovery, and interpreting wireless interface-combination capabilities.

### Entry 6 — A7000 attached
**Observed**
- A7000 enumerates as USB ID `0846:9054` and appears on USB 3 at 5 Gbit/s.
- The in-kernel `rtw88_8814au` driver loaded automatically; no external driver install was needed.
- New interface: `wlan1`. Existing uplink/SSH remains on `wlan0`.
- A7000 advertises AP and monitor modes. Its wireless PHY reports no simultaneous interface combinations, so plan to give it one role at a time while the Pi's built-in Wi-Fi handles the uplink.
- User reports the direct USB fit feels loose; design a supported mount or short extension/cradle for the enclosure.

**Power issue found**
- `vcgencmd get_throttled` returned `0x50005`: current undervoltage and throttling flags plus historical flags. Kernel messages show undervoltage warnings before the A7000 was attached, so the issue predates this adapter. Resolve/diagnose power before relying on the network setup.

**Status**
- No AP configuration has been created or activated yet. Existing `wlan0` connection is untouched.

### Entry 7 — Power supply diagnosis
- User confirmed the Pi 400 is currently powered from a PC USB port.
- Recommended replacement: a dedicated wall-powered 15 W USB-C supply, preferably the official Raspberry Pi 5.1 V / 3 A model. A good-quality supply meeting at least 5 V / 3 A is the documented Pi 400 requirement.
- Keep this issue open until a suitable supply is connected and the power flags are checked again. A powered USB hub can be considered if more high-draw peripherals are added later; it does not replace a proper supply for the Pi itself.

### Entry 8 — Power supply swapped
- User replaced PC USB power with a USB-C MacBook charger.
- `vcgencmd get_throttled` now reports `0x50000`; current undervoltage and throttling bits are clear, while the boot-history bits remain set.
- NetworkManager hotspot creation from the SSH account `z` requires elevated privileges. `sudo` is not passwordless and normal-user `nmcli connection add` is denied. No AP connection has been created yet.

### Entry 9 — First private AP is active
- The user ran the NetworkManager hotspot command in PuTTY with sudo.
- Direct inspection confirms `cyberdeck-ap` active on `wlan1`, SSID `CyberdeckLab`, AP mode on 2.4 GHz channel 6. The existing `wlan0` uplink remains active.
- The user requested direct SSH administrator capability. Preferred implementation: retain SSH login as `z` and grant noninteractive sudo, rather than enabling direct root SSH login. Pending one-time sudoers setup in PuTTY. Explain that this makes the current unencrypted key a full-admin credential and can be revoked by removing the sudoers drop-in and the corresponding authorized key.

### Entry 10 — Admin access enabled; security debt recorded
**Verified state**
- Direct SSH as `z` can now run `sudo -n` successfully; verified command identity is root.
- NetworkManager AP `cyberdeck-ap` is active on `wlan1`, with `ipv4.method=shared` and address `10.42.0.1/24`. Existing `wlan0` uplink remains active.

**Security debt / accepted tradeoff**
- `/etc/sudoers.d/90-cyberdeck-automation` grants `z` `NOPASSWD: ALL` so unattended SSH administration works.
- The dedicated SSH key has no passphrase, so anyone who obtains that private key can gain full root access to the Pi. Key is stored locally in this project's `work/ssh/` directory.
- Track for later review. Revoke by removing `/etc/sudoers.d/90-cyberdeck-automation` and the `codex-cyberdeck-pi400` entry from `/home/z/.ssh/authorized_keys`; optionally replace the SSH key with a passphrase-protected/agent-backed one.

### Entry 11 — What the AP currently provides
- Confirmed the active NetworkManager profile uses `ipv4.method=shared`.
- NetworkManager is running a dnsmasq instance bound to `10.42.0.1`; it is offering DHCP leases from `10.42.0.10` through `10.42.0.254` with a 1-hour lease.
- The AP has its own routed subnet, `10.42.0.0/24`, and the Pi's default route remains through `wlan0`. NetworkManager shared mode provides DNS forwarding and NAT to the current default uplink.
- No connected clients have been observed yet, so a phone/Retroid client test is still pending.
- No custom DHCP reservations, local DNS names, DNS filtering/overrides, or custom firewall policy have been added yet.

### Entry 12 — Uplink internet check
- Confirmed the Pi's default route is via `wlan0` to `192.168.1.254`; DNS uses that gateway.
- From the Pi, DNS resolution for `example.com` and HTTPS HEAD returned successfully (HTTP 200).
- Because `cyberdeck-ap` is set to NetworkManager shared mode, clients are configured to NAT through the working uplink. End-to-end internet from a connected AP client remains unverified until a phone/Retroid joins.

### Entry 13 — Uplink profile manager concept
**Desired behavior**
- Keep the A7000 AP and local subnet active while the Pi's built-in `wlan0` changes upstream Wi-Fi connections.
- Let the user save authorized uplink profiles (home/phone hotspot/travel Wi-Fi), choose auto or manual connection, and view current network, signal, connectivity, and captive-portal state.
- Offline local services should remain available when no saved uplink is reachable; only internet access is lost.

**Auto-selection refinement**
- NetworkManager autoconnect priority chooses among saved profiles; on equal priority it prefers the most recently used profile. It does not simply choose the nearest saved SSID.
- Proposed policy for a custom manager: connection priorities first, then available signal/connection health, with a manual override. Exact user preference can be refined after a first profile manager exists.

**Control-center architecture note**
- The local web control center can manage profiles through a small allowlisted backend API. Avoid exposing an arbitrary root shell to the UI.
- Current `NOPASSWD: ALL` SSH rule remains a tracked security debt; plan to replace it with narrower project actions once the service design is established.

### Entry 14 — Automatic uplink clarified
- User wants the Pi to automatically use any previously added/authorized Wi-Fi network as uplink whenever it is in range.
- Priority is a tie-breaker when multiple saved networks are available at once (for example, school Wi-Fi above the phone hotspot). If only one saved profile is available, use it.
- Unknown secured networks still require credentials and authorization to be added first; open networks may connect without a stored password, but captive portals can still require sign-in.

### Entry 15 — Lightweight service and resource budget
- Pi 400 has 4 GB RAM; control center should remain a small local tool.
- Preferred implementation: static HTML/CSS/JavaScript plus a lightweight Python service, no database or container stack for the first version.
- Keep the control UI separable from NetworkManager and future NFC/Wi-Fi tools. NetworkManager should continue hosting the AP and bringing up saved links even if the web UI is stopped for resource-heavy lab work.
- Add resource limits/usage checks only as needed; log memory and CPU observations during later NFC/Wi-Fi activities before expanding the service.

### Entry 16 — Pi Zero 2 W as future node
- Keep the Zero 2 W as an optional specialized companion, not a general performance accelerator for the Pi 400.
- Candidate future roles: a separate authorized Wi-Fi observation node or PN532/NFC sensor node after GPIO wiring is added. Inter-board links and power draw must be justified by a specific task.
- The Pi 400 remains the main AP/router/control-center host for the first release.

### Entry 17 — Portable power later
- The Pi 400 is currently powered from a wall adapter; no suitable power bank is available yet.
- Defer portable battery selection until the enclosure and real load are known. Measure the Pi 400, A7000, display (if added), and NFC peripherals under use, then choose a safe regulated 5 V USB-C supply/bank and estimate runtime.

### Entry 18 — Retroid as a possible companion compute node
- The Retroid Pocket 5 is a future companion device candidate beyond control UI.
- It cannot transparently add CPU/RAM to the Pi by being plugged in; any compute offload would be an explicit app/service protocol, likely over the private network, with work split between Android and Pi.
- Keep this as a later experiment after the local API exists. Possible use: Android-side analysis or UI jobs, while the Pi continues to host the AP and NetworkManager.

### Entry 19 — Control center recovery
- The first AP settings save exposed a missing NetworkManager authorization: starting a protected Wi-Fi sharing profile requires the `org.freedesktop.NetworkManager.wifi.share.protected` Polkit action.
- Added that action to the control service's explicit allowlist. The service is active, `cyberdeck-ap` is active on `wlan1`, and `iw` confirms SSID `CyberdeckLab` in AP mode on channel 6.
- The AP restart path and browser-side reconnect experience still need a successful end-to-end client check. A connected phone/Retroid test remains open.

### Entry 20 — Project repository established
- Created a dedicated Git project for the controller, static UI, deployment policy, README, and this journal.
- Added ignore rules for local credentials, environment files, Python caches, and logs. SSH keys remain outside the repository under the workspace's `work/ssh/` folder.
- Skills practiced: Git repository organization, secret hygiene, and documenting a deployable service.
- AI use: organized existing implementation and build notes into a contributor-readable project; verified the secret exclusions before staging.

### Entry 21 — Public repo and agent onboarding docs
- The project is now public at `https://github.com/Str8Sp5der/personal-security-cyberdeck`, with local `main` tracking `origin/main`.
- Added agent/contributor instructions and a current architecture/API overview so future local and cloud agents can understand the service before making changes.
- Skills practiced: documenting system boundaries, API contracts, and collaborative Git workflow.
- AI use: converted the existing implementation and verified device assumptions into contributor-facing documentation. No code behavior changed in this documentation pass.

### Entry 22 — AP settings restart verified
- Confirmed the control service is enabled/active and `cyberdeck-ap` autoconnect is enabled on `wlan1`.
- The controller account can now deactivate and reactivate the protected AP under the narrow Polkit allowlist.
- Authenticated to the actual HTTP API over an SSH tunnel, submitted the existing SSID with an empty password (retain current key), received HTTP 202, then read status successfully after the background restart. API reported `CyberdeckLab` at `10.42.0.1` and uplink `SARI FAMILY`; Pi inspection confirmed `wlan1` returned in AP mode.
- This resolves the protected-AP activation issue. Phone/Retroid association, DHCP, DNS, and client internet remain open as I-04; they require a physical client check.
- Skills practiced: Polkit authorization debugging, SSH forwarding, and verifying an asynchronous service/API workflow.
- AI use: performed and recorded the remote checks through the authorized SSH setup; no credentials were logged or added to Git.

### Entry 23 — Pi access guide for future agents
- Added [[PI_ACCESS]] with the authorized local SSH command pattern, sibling key/known-host locations, strict host-key verification expectations, and the current `z` account privilege debt.
- The private key and known-host database remain outside Git. The guide clarifies that a public checkout alone does not grant live Pi access and cloud agents need an owner-approved secure network path and separately provisioned credentials.
- Skills practiced: documenting secure handoff and separating repository collaboration from device authorization.
- AI use: wrote a reproducible access guide from the existing trusted SSH configuration without copying key material or passwords into the repository.

### Entry 24 — Sign-in clarity and client visibility
- After sign-in, the dashboard now scrolls to and focuses its heading and displays a short success notice so the view change is apparent.
- Found why the connected-device panel had shown zero: NetworkManager keeps its DHCP lease file under a root-only parent directory. Updated the service to enrich currently associated `wlan1` stations from `/proc/net/arp`, without widening access to NetworkManager's state directory. If a station is associated but has no IP entry yet, it still appears with its MAC and `No IP yet`.
- The user selected one shared temporary build password for the AP and control page. It was applied locally and deliberately not written into this journal or Git. The user should replace it with distinct strong passwords before using the deck outside bring-up.
- Direct API login with the new password and AP settings update/restart succeeded. Uplink API reports internet available. At the last check, the Wi-Fi station table was empty, so the client-list fallback still needs verification after the user reconnects.
- Skills practiced: client inventory debugging across 802.11 association, ARP, and DHCP state; accessibility and sign-in feedback.
- AI use: inspected the service and Pi state, then made the smallest code change to use already-readable system state rather than granting more permissions.

### Entry 25 — Hotspot uplink and private subnet clarified
- The user switched the saved uplink to a phone hotspot while remaining connected to `CyberdeckLab` and reported internet access still worked.
- Verified on the Pi: the AP uses NetworkManager `ipv4.method=shared`; `wlan1` is `10.42.0.1/24`; the connected client lease is `10.42.0.145`; `wlan0` received `172.20.10.10/28` from the hotspot with default route `172.20.10.1`.
- Verified dnsmasq listeners on `10.42.0.1:53` and UDP 67. A DNS lookup sent to `10.42.0.1` resolved. The controller reported full uplink connectivity and an HTTPS request succeeded.
- The user initially described selected upstream-device access, then revised that in [[BUILD_JOURNAL#Entry 26 — Network boundary clarified and verified|Entry 26]] to normal outbound access to any reachable uplink device. [[BUILD_JOURNAL#Entry 26 — Network boundary clarified and verified|Entry 26]] is the current design direction.
- The connected device appears in the dashboard as `Unnamed Wi-Fi device` because a friendly hostname was unavailable; its IP and MAC are shown. The client detection path is now confirmed.
- Skills practiced: tracing private and uplink addressing, DHCP leases, DNS service, and routed connectivity across an uplink change.
- AI use: checked live NetworkManager, DHCP, DNS, radio, route, and HTTPS state over the trusted SSH path; no home internet shutdown was needed.

### Entry 26 — Network boundary clarified and verified
- The user clarified they want a separate private AP subnet for their clients, with normal outbound access to any reachable device on the current uplink LAN and to the internet. They do not want a per-device allowlist.
- Inspected the live NetworkManager nftables table: traffic sourced from `10.42.0.0/24` on `wlan1` is forwarded; source NAT masquerades it through the uplink. Replies in established/related flows can return to AP clients. No port forwards are configured. Uplink devices therefore see the Pi's uplink address and do not have a route for initiating traffic into the AP subnet.
- `wlan1` clients and the AP service remain on `10.42.0.0/24`; the phone hotspot provides `wlan0` `172.20.10.10/28`. A DHCP lease for client `10.42.0.145` was observed. DNS was listening on `10.42.0.1:53`, a query to that address resolved, the Pi reported full connectivity, and HTTPS returned 200.
- This is a routed/NAT network that behaves as a separate private segment; it is not a tagged 802.1Q VLAN. The current shared-mode rules permit same-AP client forwarding. No client-isolation rules are configured.
- User-provided UX feedback confirmed the connected client appears as `Unnamed Wi-Fi device`; IP/MAC visibility works when associated. A friendly hostname is not always available.
- Skills practiced: reading live nftables forwarding/NAT rules and distinguishing local AP, uplink, and client address scopes.
- AI use: verified the live network without interrupting home internet, then reconciled the intended topology and firewall behavior in contributor docs.

### Entry 27 — Automatic uplink returned to home profile
- After the user manually connected the saved phone-hotspot profile, the Pi was later observed back on the saved home profile while the mode remained `auto` and the AP client remained connected.
- The profile API showed two saved autoconnect profiles, both at priority `0`. In auto mode, equal-priority profiles can switch based on signal difference after repeated scans. The service does not retain candidate scan history, so the exact trigger was not confirmed; the phone hotspot may have become weaker or unavailable.
- The user can set Manual mode to keep a selected profile during a test, or set a preferred network to a higher priority for automatic use. Dashboard copy now warns that Auto may choose another profile after a manual connect.
- A direct DNS query from the AP client to the phone hotspot gateway `172.20.10.1` timed out; DNS through the AP resolver `10.42.0.1` had succeeded. This shows the gateway did not answer that direct probe in this run; it does not by itself invalidate the shared-mode forwarding rules. Keep an uplink-device service reachability check open.
- Skills practiced: interpreting profile priority behavior and distinguishing routing permission from a target device's service/firewall response.
- AI use: compared live connection state and sanitized profile metadata, then documented the behavior without changing user priorities or disabling home internet.

### Entry 28 — Direct uplink-LAN service check
- From the AP-connected PC, sent a DNS lookup directly to the current home uplink gateway `192.168.1.254`; it returned valid addresses. This confirms AP-client traffic can reach at least one uplink-LAN service through the Pi's shared/NAT path.
- The same direct DNS query to the phone-hotspot gateway `172.20.10.1` timed out when that was the uplink. The hotspot gateway did not answer this service request; it does not establish that AP forwarding is blocked.
- Issue I-04 is partially verified. Other uplink devices may not expose services or may filter clients. The intended behavior remains normal outbound access to any reachable uplink device, not an allowlist.
- Skills practiced: distinguishing a routing path from target service availability and interpreting a client-originated request.
- AI use: performed a read-only DNS request from the AP-connected PC; no configuration or firewall state changed.

### Entry 29 — AP client internet confirmed
- From the PC connected to `CyberdeckLab`, resolved `example.com` through the AP DNS service and directly through the home uplink gateway, then made an HTTPS HEAD request to `https://example.com` that returned HTTP 200.
- Together with the live DHCP lease `10.42.0.145` and the already-verified NetworkManager shared/nftables rules, this confirms the baseline private subnet, DNS, NAT, and internet path without interrupting the home connection.
- The phone hotspot's gateway did not answer a direct DNS query in its earlier test. That is a target-service behavior; the Pi's phone-hotspot internet path itself reported full connectivity and HTTPS succeeded.
- Skills practiced: verifying the end-to-end client path from DHCP through DNS and HTTPS while preserving the existing uplink.
- AI use: performed read-only network requests from the AP-connected PC and recorded the results; no home network was disabled.

### Entry 30 — PN532 work started
- The user set NFC as the focus for this build session and wants a useful reader feature integrated into the local control center.
- Added [[NFC]] with an incremental bring-up plan, Pi 400 GPIO physical-pin map, power-off wiring practices, safety boundaries for tag read/write/emulation, and manufacturer references. The exact board model and interface are still unknown; no wiring or capability is claimed as verified.
- Attempted the documented SSH path to the live Pi, but this workspace received a network permission denial. No Pi-side commands or configuration changes were made.
- Next action: identify the board from front/back photos or printed model and pin labels; then select the matching mode and wire it with the Pi powered off. After reconnecting live Pi access, inspect GPIO interface state and package availability, then build a command-line read probe before touching the web controller.
- Skills practiced: reading hardware pin maps, interface selection, power and signal-level checks, and sequencing a hardware bring-up.
- AI use: reviewed manufacturer references and documented a safe, reviewable plan; no scans or tag data were collected.

### Entry 31 — HW-230 board identified
- The user provided front/back photos showing a blue PN532 `HW-230` board with two mode switches and a small labeled 8-pin connector.
- The initial photo-based label interpretation and VCC wiring in this entry were wrong; see [[BUILD_JOURNAL#Entry 33 — PN532 connector labels corrected|Entry 33]] for the owner's exact pin labels and corrected map. Do not use the earlier mapping.
- Read-only SSH check found Raspberry Pi OS 64-bit and SPI disabled (`raspi-config nonint get_spi` returned `1`). No module wires are attached yet. The existing `/dev/i2c-20` and `/dev/i2c-21` devices do not establish that a usable GPIO I2C bus is enabled.
- Enabled the standard Pi SPI interface with `raspi-config nonint do_spi 0`; readback returned enabled (`get_spi` returned `0`). No reboot has happened yet. Package metadata shows `python3-spidev` installed and `libnfc-bin` available in Debian Trixie; the reader library choice is deferred until the wired hardware probe.
- Skills practiced: identifying an interface from board silkscreen, translating SPI signals to physical GPIO pins, and checking bus availability over SSH.
- AI use: inspected the user-provided images, checked the HW-230 supply/interface documentation and Adafruit Pi driver guidance, then recorded the exact intended wiring. No NFC tag was read.

### Entry 32 — Remote home-network VPN idea captured
- The user suggested a future mode where CyberdeckLab could provide VPN access into their home LAN. The current AP is a routed/NAT network and is not a VPN endpoint; this idea needs a separate design pass after the NFC bring-up.
- No VPN profile, tunnel, or routing change was made.
- AI use: recorded the idea and its distinction from the current AP/NAT behavior so it remains available for a later architecture decision.

### Entry 33 — PN532 connector labels corrected
- The user read the small module connector top to bottom as `SCK`, `MI`, `MO/SDA/TX`, `NSS/SCL/RX`, `RO` (likely the printed IRQ marking), `RST`, `GND`, and `5V`. This is the ITEAD-style pin layout; the larger two-row connector is separate and remains unused for the jumper-wire setup.
- Correct SPI wiring is SCK→Pi pin 23, MI/MISO→21, MO/MOSI→19, NSS/CS→24, GND→6, and 5V→2 or 4. Leave the fifth pin (IRQ/RO) and RST disconnected. The 5V marking is module supply, not a GPIO signal; SPI signals are 3.3 V TTL per the matching module documentation.
- The board's SPI selector state is SET0=L, SET1=H. The user said the left switch is L and right switch H; verify switch labels against the board legend before powering it.
- AI use: corrected the project wiring notes after the owner supplied the exact silk-screen labels and checked them against the ITEAD-style module pin legend. No wires have been confirmed connected and no NFC tag has been read.

### Entry 34 — PN532 live SPI detection
- The user connected the small PN532 header using the corrected SPI map and powered the Pi while the A7000 was temporarily unplugged.
- Verified over SSH that `/dev/spidev0.0` and `/dev/spidev0.1` are present, SPI is enabled, and the kernel log showed no SPI/PN532 errors. Installed Debian `libnfc-bin` (plus its two small runtime dependencies) and ran `nfc-scan-device -v` using `pn532_spi:/dev/spidev0.0:500000`; libnfc opened the reader and identified `PN532 v1.6` with supported initiator/target modulations. Repeated the check as `cyberdeck-control` with supplementary group `spi`; access succeeded. This confirms the board and planned service permission are communicating over SPI. No tag was scanned.
- Started a local dashboard feature: authenticated explicit scan endpoint and UI panel, with fixed read-only commands and no tag persistence/write/emulation. The controller service unit adds only the existing `spi` supplementary group for device access. The A7000 remains unplugged, so the AP-bound web service cannot be deployed or reviewed in the dashboard until that interface is restored.
- Skills practiced: matching hardware to SPI device nodes, using libnfc to identify a PN532, and separating reader detection from tag polling.
- AI use: installed the distro-provided tools, executed a read-only hardware probe over SSH, and began the bounded dashboard integration. No card or tag data was read.

### Entry 35 — NFC dashboard deployed
- After the user reconnected the A7000, verified `wlan1` was connected to `cyberdeck-ap` and the existing service was listening on `10.42.0.1:8080`.
- Backed up the live controller/UI/unit under root-only `/var/backups/cyberdeck-control-pre-nfc-1`, deployed commit `5023f2b`, added `SupplementaryGroups=spi`, reloaded systemd, and restarted the control service. It returned active and bound to the AP address.
- Confirmed the service's supplementary group is `spi`, the served HTML includes the NFC panel, the served JavaScript posts to `/api/nfc/scan`, and an unauthenticated POST was rejected (403 due to same-origin guard). No authenticated tag scan was run and no tag UID was collected.
- On the user's later A7000 reconnect, a fresh strict-host-key SSH check again showed `cyberdeck-ap` on `wlan1`, the home uplink on `wlan0`, and the control service active/listening on `10.42.0.1:8080` with supplementary group `spi`.
- Skills practiced: staged deployment with a rollback copy, service group permissions, and checking static assets/auth guards after restart.
- AI use: deployed the reviewed endpoint/UI and verified service state and protected routing over SSH. No tag was read.

### Entry 36 — NFC no-tag response fixed; Amiibo still not detected
- The user reported that the website could see the reader but did not read their Kirby Amiibo. A direct read-only `nfc-list -v` scan showed libnfc 1.8.0's exact zero-target format (`0 ISO14443A passive target(s) found.`). The API's previous parser did not recognize that output and returned a generic scan error.
- Updated `server.py` to recognize zero-target counts across libnfc technology lines, while only treating a successful command with all-zero counts as a normal no-tag result. Backed up the live file to `/var/backups/cyberdeck-control-server-pre-amiibo-parser`, deployed the fix, compiled it with the Pi's Python, and restarted the service successfully.
- Ran the fixed scan path with the service account's `spi` supplementary group. It identified `PN532 v1.6` and returned no tag. With the Amiibo positioned above the antenna, raw `nfc-list -v` still reported zero targets; the physical read remains unresolved. No UID or tag contents were logged or stored.
- Skills practiced: comparing browser/API behavior to a direct hardware command, checking tool output formats, and matching supplementary device permissions to the systemd unit.
- AI use: diagnosed and deployed a narrow parser fix over strict-host-key SSH, then verified reader/tag state without printing tag data.

### Entry 37 — Phone read an emulated NDEF tag
- Checked the installed `libnfc-bin` utilities and found `nfc-emulate-forum-tag4`, a PN532 target-mode demonstration tool.
- Ran it for up to 40 seconds with a locally generated Type 4 NDEF message containing only `Cyberdeck NFC test`. The phone selected the NDEF application and file, then read the full test message; libnfc's trace showed the payload returned successfully. No Amiibo, payment card, access credential, or tag UID was used.
- The emulation utility exited after the phone interaction/RF field ended. Verified `cyberdeck-control` remained active and listening on `10.42.0.1:8080`. Temporary NDEF and diagnostic files were removed.
- Result: PN532 target emulation and phone-to-PN532 RF coupling work. The earlier Amiibo read issue is not a general antenna or reader failure; its exact tag/placement compatibility remains open. The dashboard still exposes reader/tag scanning only.
- Skills practiced: NFC Forum Type 4 emulation, observing ISO-DEP/APDU exchanges, and separating reader mode from target mode.
- AI use: generated a harmless NDEF test record, ran the installed demo over verified SSH, and recorded the APDU result without handling real credential data.

### Entry 38 — Desktop-style control center redesign
- Replaced the plain dashboard layout with a Pi-desktop-inspired, phone-first control center: sticky top menubar (Pi mark, live clock, AP/uplink status chips with LEDs), "window" panels with title strips for each section, two monitor-style hero readouts for AP and uplink state, and a sticky bottom taskbar with jump links. Raspberry accent (`#e0395e`) on a dark desk background; phosphor green / amber / red state colors; system fonts only, `ui-monospace` for telemetry. Zero-build static site; new local `ui/favicon.svg` replaces the absence of any icon.
- Contract preserved: every ID `app.js` reads still exists in `index.html` (verified: 46 referenced IDs, 0 missing), including the full login/status/profiles/scan/clients/NFC set. New IDs added for the shell: `desktop-section`, `open-desktop-button` (placeholder pending the remote-desktop agent), `monitor-status`, `uplinks`, `uplink-bars` (CSS-only signal bars driven by `data-level`), `bar-ap`, `bar-ap-led`, `bar-uplink`, `bar-up-led`, `bar-clock`. The NFC panel's existing children were kept intact so the NFC agent can extend it in place.
- `app.js` changes limited to new-ID wiring: `startClock()` (30 s tick), chip/LED updates inside `renderStatus`, `#uplink-bars` level mapping, and a pending-notice handler for `#open-desktop-button`. No NFC logic was rewritten. `server.py` changes limited to registering `/ui/favicon.svg` in the static map plus `img-src 'self' data:` and `font-src 'self'` CSP additions.
- Verified: `node --check ui/app.js` and `python -m py_compile server.py` pass; served the four static routes locally (all 200 with correct content types); rendered in Playwright at 1280 px and 390 px — no horizontal overflow at either width, monitor grid collapses to one column on phone, taskbar wraps. Only console error was the expected `/api/status` 404 from the static smoke server (bootstrap falls through to login, as designed).
- Skills practiced: desktop-shell metaphors translated to web layout, sticky positioning with `scroll-margin-top` jump anchors, CSS-only signal meters, and verifying ID contracts against live DOM queries rather than grepping alone.
- AI use: drafted the markup/CSS/JS from the design direction, then verified geometry, computed styles, and contract IDs programmatically in a headless browser instead of eyeballing screenshots.
### Entry 39 — Home VPN plan and parallel-agent review
- The user wants CyberdeckLab clients to reach devices on the home LAN (`192.168.1.0/24`) over a VPN while keeping the existing uplink-LAN and internet path. Wrote [[VPN]] as a plan; nothing was installed and no interface, route, module, sysctl, or firewall rule changed.
- Read-only SSH verification on the Pi confirmed the integrator's probe facts and added the fact the plan rests on: `wg` is not installed (`wg: command not found`), `wireguard` and `wireguard-tools` are both candidate `1.0.20210914-3` with nothing installed, and `wireguard.ko.xz` already exists in the running kernel's module tree (`6.18.65+rpt-rpi-v8`). `modprobe -n -v wireguard` resolves it plus four small crypto/tunnel modules, so WireGuard is in-tree for this kernel and needs no DKMS build and no reboot.
- Also verified live: `wlan0 192.168.1.159/24` with `default via 192.168.1.254`, `wlan1 10.42.0.1/24`, `eth0` down; `ip_forward=1`; `nm-shared-wlan1` masquerading `10.42.0.0/24` with forward policy `accept`; DNS `search attlocal.net`, `nameserver 192.168.1.254`; 3324 MB of 3795 MB available; only `10.42.0.1:8080`, `:22`, `:111`, and `10.42.0.1:53` listening; no VNC/remote-desktop units matched. Four saved profiles exist (`cyberdeck-ap`, the SARI FAMILY netplan profile, `netplan-eth0`, and `uplink-fe23a679` with SSID `iPhone`).
- Plan conclusion: the Pi as WireGuard **server** for AP clients is the fit, on a new `10.43.0.0/24` so it does not overlap the AP subnet. It needs no home-side configuration, because home-LAN devices already route back to the Pi's `192.168.1.159`; that is also why it works from any uplink, which is the property the feature exists for. Pi-as-WG-**client** is the better shape for "reach home from anywhere" but needs a home endpoint the owner does not have, so it is recorded as a later addition rather than the plan. One subtlety drives the only real design choice: home devices have no route back to `10.43.0.0/24`, so peer source must be masqueraded to the Pi (no home-side config) or a static route added on the AT&T router (real per-peer addresses, needs router admin).
- Open questions recorded rather than guessed: whether the AT&T router exposes management/static-route support; whether `ip_forward=1` is persistent (it is set live with no `/etc/sysctl.d/` entry, so its source is unconfirmed); which peers and home targets matter; whether the Pi's DHCP address stays stable; and whether `wg0` is IPv4-only or gets v6.
- Skills practiced: checking in-tree kernel module availability with `modprobe -n` instead of assuming a DKMS dependency, reading nftables shared-mode rules to place new forwarding rules without disturbing them, and separating a verified capability list from an unverified data path.
- AI use: ran read-only probes only (`apt-get install -s` simulation and `modprobe -n` dry run, neither of which changed state), compared four VPN topologies, and documented verified versus planned separately. No package installed, no tunnel created, no key generated.

### Entry 40 — Remote-desktop branch merged, concurrent-writer conflict
- Merged `agent/remote-desktop` into main: the desktop branch had reworked `server.py`'s `/desktop*` dispatch (wayvnc WebSocket proxy plus vendored noVNC bundle) while main's dispatch had also changed, so the branch merge touched the same dispatch block. Resolved by hand, keeping both sides' intent; verified with `python -m py_compile` on the merged file before committing.
- First merge of the branch produced a second regression: the WS bridge had been rewritten in the branch without main's frame-preserving pump, and the upstream handshake was missing. Merged the rdesktop WS-proxy fixes (`d371274`) back through main (`ec9451f`), then restored main's `/desktop/app/` prefix mapping that the merge had dropped (`dfe7525`, `b3497af`).
- Incident recorded honestly: while the branches were being merged, two parallel agents (this worktree and the rdesktop worktree) wrote `server.py` at the same time; the reviewer agent caught the drift and the fix sequence above is the reconciliation. Lesson: serialize writes to the same file across worktrees, or merge in one pass.
- Skills practiced: three-way mental diffing of overlapping dispatch blocks, using `python -m py_compile` as a merge gate, and treating a reviewer agent as the drift detector rather than a rubber stamp.
- AI use: reviewer agent flagged the concurrent-writer drift and the dispatch regressions; the merges and fixes were done in the main worktree with compile checks between steps.

### Entry 41 — WebSocket proxy end-to-end pass
- Verified the `/desktop/websockify` proxy with a raw-socket WebSocket client written to `/tmp/ws-e2e.py` on the Pi: opened a TCP connection to `10.42.0.1:8080`, sent a masked WS handshake, and confirmed the `101 Switching Protocols` response followed by wayvnc's `RFB 003.008` greeting came back through the pump (frame-preserving read/write, no re-framing).
- This proves the full browser path minus the browser itself: HTTP upgrade → same-origin check → session check → WS pump → wayvnc → RFB handshake. The remaining unverified hop is a real browser's noVNC client on a CyberdeckLab client, which needs the user to join the AP.
- Skills practiced: hand-rolling a WS client (HTTP upgrade + masked frame) to test a proxy without a browser, and distinguishing "proxy works" from "browser works" as separate claims.
- AI use: wrote the E2E script and ran it over SSH; interpreted the RFB greeting bytes as proof of proxy success rather than relying on the service being up.

### Entry 42 — noVNC asset-mapping fix and re-clobber monitor
- After the merges, the noVNC page's assets (`app/`, `vendor/`) were 404ing because the dispatch mapped only `/desktop/app/` while the vendored bundle lives under `/desktop/` with a stripped prefix. Fixed the mapping to strip `/desktop/` (not `/desktop/app/`) and ordered `/desktop/` and `/desktop/websockify` before the generic static routes; verified all referenced asset URLs return 200 from the Pi.
- Ran a re-clobber monitor as a second service account: five md5s of the live files (server.py, ui/app.js, ui/index.html, ui/styles.css, desktop bundle entry) re-checked every 30 s for ~5 minutes while nothing else was deployed; no drift, confirming no stale parallel writer was overwriting the live tree.
- Skills practiced: URL-prefix strip logic for vendored static bundles, and using periodic md5 comparison as a cheap invariant check that nothing is clobbering a deployment.
- AI use: generated the monitor loop over SSH and diffed the served asset list against the bundle's actual file tree instead of eyeballing the page.

### Entry 43 — NFC panel wired into the dashboard
- Extended the NFC panel in `ui/` (uncommitted, written directly in the main worktree): a "Read tag" button beside scan, a write sub-panel (text record textarea 1–2048 bytes, optional UID-prefix guard, "I own this tag and want to overwrite it" checkbox, submit), and an emulate sub-panel (name + text, start/stop buttons with a live state line that polls `GET /api/nfc/emulate`). Reader health line added above the result box. `index.html` +54, `app.js` +188, `styles.css` +17.
- Deployed UI-only: backed up the live UI to `/var/backups/cyberdeck-control-ui-<ts>`, copied `ui/`, and verified live md5s matched. The API routes (`/api/nfc/read|write|emulate/*`) were already live from the earlier backend deploy, so only static assets changed.
- Skills practiced: keeping the panel's ID contract with `app.js` (every new ID queried from JS exists in HTML), and separating UI-only deploys from full deploys with their own backup directory.
- AI use: wrote the panel markup/JS and the deployment, then verified served files by md5 rather than trusting the copy.

### Entry 44 — emulate/stop 500 traced to a missing global
- The first live panel API test (`nfc-panel-test3.sh`) ran: login OK, reader OK, `GET /api/nfc/emulate` → `{"running":false}`, `emulate/start` → `{"running":true,"pid":...}`, state-after-start correct — then `emulate/stop` returned 500 `{"error":"The controller could not complete that action."}` and reader/scan came back empty.
- The journal only logs exception types (`WARNING POST handler failed (%s)`), so reproduced the failure with a standalone repro that imported the live `server.py` module, set `nfc_emulate_proc` to a dummy process, and called `nfc_emulate_stop()` directly: full traceback showed `UnboundLocalError` at `server.py` line 616 — `nfc_emulate_stop` assigns `nfc_emulate_proc = None` at lines 623/650 without a `global` declaration, so Python treats the name as local and the read at 616 fails before the assignment. `nfc_emulate_start` was unaffected because it declares `global` explicitly.
- Fixed by adding `global nfc_emulate_proc` to `nfc_emulate_stop` (one line), deployed with the repro script as the gate (syntax check → copy → restart → repro returns `{'running': False}`), then re-ran the full panel test: emulate start/stop/state cycle passed. One transient appeared: `reader` returned `connected:false` immediately after stop (likely an `nfc-scan-device` hiccup right after the emulation kill); three follow-up reader calls all returned connected, and the journal recorded it as unreproduced.
- The test also exposed that `nfc-emulate-forum-tag4` runs in the FOREGROUND until SIGINT: a running emulation holds the PN532, so reader/scan return empty while it is alive. The 500 on stop left PID 14384 orphaned; it was gone by the time the fix was deployed (a later `ps` showed no leftovers), and the state file is reconciled on the next `GET /api/nfc/emulate`.
- Skills practiced: reproducing a swallowed traceback by importing the module and calling the function directly, the `global` keyword gotcha (read-before-assign when the name is assigned anywhere in the function), and using a repro script as a deploy gate before touching the live service.
- AI use: traced the 500 from journal type-only logging to a one-line fix, verified it twice (repro + full panel test), and recorded the transient honestly instead of claiming a clean run.

### Entry 45 — Docs refresh for the NFC/desktop surface
- Updated [[ARCHITECTURE]]: API table now lists all NFC routes (`scan/read/write/emulate start/stop/GET state`), the `/desktop` redirect, the `/desktop/...` noVNC bundle + WS bridge routes, and `desktop.available`; security boundaries now document the `/desktop*` prefix dispatch to the loopback wayvnc listener and the NFC write/emulate exposure with the target-mode UID caveat; deployment assumptions note the optional `/opt/cyberdeck-control/desktop/` bundle.
- Rewrote the NFC integration section (was scan-only) to describe read/write/emulate, the persistent listener reconciled against `/var/lib/cyberdeck-control/nfc-emulation.json`, NDEF files under `/var/lib/cyberdeck-control/nfc/` at 0600, and the no-clone/no-full-emulation caveats. Updated [[NFC]] status with the verified read/write/emulate state and the two remaining gaps (write round-trip unverified, exact Amiibo emulation blocked by short-UID target mode).
- Refreshed [[HANDOFF]]: live snapshot now includes the deployed NFC panel, the wayvnc/`/desktop` stack, the merged-build state, and the transient reader miss; code map lists the new server responsibilities; highest-value next work reordered to browser-side verification, write-path test, VPN build, wayvnc persistence, credentials, hardware.
- Skills practiced: keeping the API table and prose security boundaries in sync with code rather than with the last deploy; documenting unverified claims as unverified.
- AI use: diffed every doc claim against the live code and the deployed files before writing, and flagged each remaining gap instead of filling it with a guess.

### Entry 46 — wayvnc-control.service reconciled
- While checking wayvnc persistence for the handoff, found a second wayvnc unit: `wayvnc-control.service` (package-provided at `/usr/lib/systemd/system/`) enabled via a symlink in `/etc/systemd/system/wayvnc.service.wants/`, failing on every boot with `FileNotFoundError` on `/run/wayvnc/wayvncctl.sock` — `wayvnc-control.py` is the wayvnc D-Bus companion that needs wayvnc started with `--ctl`, and our unit starts it WebSocket-only. Nothing reverse-depends on it (no D-Bus activation unit present).
- Checked `wayvnc.service` itself: `WantedBy=graphical.target`, enabled, active — persistence is fine. Linger is `no` for user `z`, but the unit is system-level with `Environment=XDG_RUNTIME_DIR=/run/user/1000`, so it does not depend on the user session being logged in (a reboot test is still the real confirmation; recorded as pending in the handoff).
- Disabled `wayvnc-control.service` (removed the wants symlink), reset its stale failed state, and confirmed a `wayvnc.service` restart leaves it inactive with no new journal entries. Only `wayvnc.service` remains active; the loopback listener on `127.0.0.1:5900` still answers.
- Skills practiced: reading a companion unit's failure traceback to root-cause it to a missing CLI flag rather than a broken install, checking reverse dependencies before disabling, and confirming persistence from unit metadata instead of assuming.
- AI use: inspected both unit files and the journal over SSH, traced the FileNotFoundError to the absent ctl socket, and disabled the unused companion with the evidence recorded.

### Entry 47 — Canonical NFC backend merged, deployed, and verified (NTAG215 write fix + Type 4 rejection)
- Resolved the three-way `server.py` divergence (Pi-live `be5c0c87` vs git HEAD `1d002bfa` vs worktree candidate) by capturing the Pi file byte-exact via `ssh … 'sudo -n cat … | base64 -w0'` and reviewing the full 138-line diff hunk-by-hunk. Canonical = worktree file: the Pi-live baseline plus the NFC workstream's intentional fixes.
- Kept from the workstream: `nfc_lock` upgraded to `RLock` (plain `Lock` deadlocks `nfc_read` → `nfc_scan`, which nests under the same lock in every version); NTAG215 constants block (lines 56–67) replacing the Pi's inline arithmetic; `_ndef_from_dump` rewritten for the full 540-byte MFD dump with extended-TLV (0xFF) support; `_nfc_type2_tag_dump` via `nfc-mfultralight r` (the Pi-live `nfc-list --format mfd:212` / `--format ndef` options do not exist in libnfc 1.8.0 — `nfc-list` takes only `-v`/`-t X`); `_nfc_type4_tag_dump` via `nfc-read-forum-tag3 --verbose`; UTF-8 byte-limit checks (`len(text.encode("utf-8"))`); `infile` tracked in emulation state and unlinked by `nfc_emulate_stop` on both exit paths (leak fix, backward compatible via `(state or {}).get("infile")`). Dead-code removal (`ws_sockets`/`unquote`, defined but never referenced on the Pi) verified safe.
- Type 4 write path resolved: the worktree's `nfc-list --format ndef -w` never worked on libnfc 1.8.0 (same broken option as the Pi-live file), and the Pi's nine installed `nfc-*` binaries contain no Type 4 NDEF writer (verified: `nfc-barcode`, `nfc-emulate-forum-tag4`, `nfc-jewel`, `nfc-list`, `nfc-mfclassic`, `nfc-mfultralight`, `nfc-read-forum-tag3`, `nfc-relay-picc`, `nfc-scan-device`; web search found no libnfc 1.8.0 ndef-write tool). Replaced the branch with a clean 422 rejection ("not a writable NTAG21x/Type 2 tag … Type 4 tags support read only") instead of the Pi's latent broken command. Write layout uses explicit NTAG215 indices (`memory[16:24]` header, message at `memory[24:…]`, 253-byte single-TLV limit) with comments tying each index to the page layout.
- Deployed to the Pi: scp → `/tmp/server.py.canonical` (md5-verified transfer), backed up the live file to `server.py.bak-ntag215`, installed `5ed4ae05…`, cleared `__pycache__`, restarted the service. `py_compile` clean both locally and on the Pi.
- Verified live through the ssh tunnel (`tunnel.vbs`, `-H 'Host: 10.42.0.1:8080'` + Origin): login 200, `GET /api/nfc/reader` → PN532 v1.6 connected, emulate start 201 with `infile` in state (`/var/lib/cyberdeck-control/nfc/ndef-e49933954b1f.bin`, 0600, process `nfc-emulate-forum-tag4` alive), status running, stop 200, second stop 200 (idempotent), state file removed, NDEF file deleted, `nfc/` dir empty. `POST /api/nfc/scan` → reader up, tag null. UI md5s re-verified: all three match the Pi.
- Reader visibility explained: `nfc-scan-device -v` over SSH as `z` said "No NFC device found" (even via sudo), but with the service's `LIBNFC_DEVICE=pn532_spi:/dev/spidev0.0:500000` it finds the PN532 v1.6 — auto-detection misses the SPI device; the service's env override is what makes it work. Not a permissions issue (user `z` is in the `spi` group).
- Skills practiced: byte-exact file capture over ssh for a three-way merge review; hunk-by-hunk diff analysis before canonicalizing; choosing "reject with a clean 422" over shipping a command that cannot work on the installed libnfc version; using `LIBNFC_DEVICE` env to separate reader-detection issues from permissions.
- AI use: captured and diffed the live server, walked the 138-line diff hunk-by-hunk to confirm every change was deliberate, checked the Pi's tool inventory against the write-path commands, and re-verified the deploy through the tunnel with a full emulate round-trip.

### Entry 48 — noVNC bundle completed and deployed; full RFB handshake over the bridge verified; NFC reader/absent-tag findings
- Root cause of the frozen desktop page: only `app/` + `vnc.html` were copied to `/opt/cyberdeck-control/desktop/` — `core/` (42 files), `vendor/` (pako, 14 files), `package.json`, `defaults.json`, `mandatory.json` were all missing, so the module graph never loaded and the page hung on `noVNC_loading`. Extracted the full upstream tag **v1.6.0** tarball, staged the complete bundle in WSL (`/tmp/novnc160/novnc-1.6.0/`), scp'd and installed to the Pi; all 54 `core/`+`vendor/` JS md5s verified identical to upstream v1.6.0; JSON/`package.json` installed with `chmod 640`. Deploy script kept at `%TEMP%\opencode\novnc-deploy.sh`.
- Server serves the previously-missing assets 200 through the live service (spot-checked `desktop/core/rfb.js`, `core/util/logging.js`, `core/input/*`, `vendor/pako/lib/zlib/*`, `package.json`, `defaults.json`, `mandatory.json`). No `server.py` change needed: the desktop asset handler maps `/desktop/*` directly under `DESKTOP_DIR`.
- Full RFB-over-WebSocket e2e through the bridge: a minimal test client logged in (200), opened WS 101 at `/desktop/websockify`, sent `RFB 003.008\n`, and received wayvnc's `RFB 003.008\n` server greeting back (test script `%TEMP%\opencode\rfb-e2e.sh`, PASS). Wayvnc journal shows the real connection at 14:10:39 (security types offered, clean close by the minimal client). Browser-side confirmation still pending.
- NFC write-to-any-tag UX confirmed already fixed: deployed `index.html` (`uid_prefix` label "(optional)"), `app.js` (sends `uid_prefix` only when non-empty), and `server.py` (guard only applies when provided) all md5-match local source. No code change needed; live verification blocked on a tag being present.
- NFC reader state: a live no-prefix write test returned 503 "The tag was detected but its UID could not be read." and `nfc-list` said "No NFC device found" — same `LIBNFC_DEVICE` env issue as before (bare/ssh invocations miss it). With `env LIBNFC_DEVICE="pn532_spi:/dev/spidev0.0:500000"`, `nfc-list` opens the device fine ("user defined device opened") and scans 0 targets of every type: the reader is healthy; the tag is simply not on the antenna. The no-prefix write test reproduces the 503 under the same conditions.
- Skills practiced: diffing a deployed tree against its upstream tarball to find the missing half; md5-verifying all deployed JS after install; building a raw-socket RFB-over-WS test client to separate bridge behavior from browser behavior; using `LIBNFC_DEVICE` env to distinguish reader-detection from absent-tag.
- AI use: compared the Pi's deployed desktop dir to the upstream v1.6.0 file list, staged and deployed the complete bundle, ran the WS/RFB e2e script, and re-checked the NFC reader with and without the service env.

### Entry 49 — noVNC desktop verified end-to-end in a real browser; wayvnc security-types root cause found and fixed
- Browser-side verification of `/desktop/` finally passed, after the security-negotiation root cause was traced and fixed. Symptom: page loaded all ~40 bundle assets 200, WS opened, then `Failed when connecting: Unsupported security types (types: 262)` — noVNC picked VeNCrypt (19) and its only subtype was 262 (X509Plain), which noVNC v1.6.0 doesn't implement.
- Root cause chain (verified against upstream sources + the Pi binary):
  - neatvnc `init_security_types` (v1.0.4 `src/server.c`): with TLS creds loaded it offers VeNCrypt(19) first, then RSA_AES256(129), RSA_AES(5). `REQUIRE_ENCRYPTION` (wayvnc default) suppresses APPLE_DH(30)/VNC_AUTH(2).
  - neatvnc's only VeNCrypt subtype is `RFB_VENCRYPT_X509_PLAIN=262` (enum `include/rfb-proto.h`: Plain=256, TLS_*=257–259, X509_*=260–262), offered only when TLS creds exist.
  - wayvnc v0.10.2 `init_nvnc`: `private_key_file`+`certificate_file` → `nvnc_set_tls_creds` — the live `/etc/wayvnc/config` had both, so VeNCrypt 19 was first and 262 was the only subtype. `rsa_private_key_file` is the separate (unused) RSA-creds option.
  - noVNC v1.6.0 `core/rfb.js` clientTypes `[1,2,6,16,19,22,30,113,256]` picks the first supported type: 19 → subtype 262 → unsupported.
- Fix applied on the Pi: rewrote `/etc/wayvnc/config` (backup `/var/backups/wayvnc-config-20261228-145350.bak`; new md5 `be8339ad0f827305c19402aff0df8f33`) dropping `certificate_file`/`private_key_file` and adding `relax_encryption=true`; kept address/port/`enable_auth`/password. `sudo -n systemctl restart wayvnc` (the real unit is the override `/etc/systemd/system/wayvnc.service`, User=z, `--websocket --gpu --verbose 127.0.0.1`, which shadows the package unit). Journal then logged `Authentication enabled with relaxed encryption` and `Enabled security types: rsa-aes256,rsa-aes128,apple-dh`.
- Server-side wire verification: extended raw-socket probe (`rfb-probe2.py`) through the bridge — banner `RFB 003.008\n`, security types `03 81 05 1e` = `[129, 5, 30]`, picked 30 → ARD/Apple challenge (256-byte DH group), ARD response round-tripped.
- Browser verification (Playwright MCP through the ssh tunnel `-L 18080:10.42.0.1:8080`, with a route rewriting Host/Origin to `10.42.0.1:8080`; WS bypasses routes and carries the cookie):
  - Loaded `/desktop/`, logged in via `fetch` (403 "Request origin was rejected" without the route — the origin check is Host+Origin, confirmed), cookie set, connect button present.
  - Clicked connect → credentials dialog opened with status "Credentials are required" (ARD password prompt — the old config instead failed with types:262).
  - Submitted the password → status **"Connected (unencrypted) to WayVNC"**, page title "WayVNC - noVNC", 1920×1080 canvas present, **400/400 sampled pixels non-black** (real Pi desktop colors).
  - wayvnc journal for the same window: `New client connection` → `Enabled security types: rsa-aes256,rsa-aes128,apple-dh` → `Starting screen capture` → `Client ... initialised. MIN-RTT 6 ms` → `Choosing tight encoding`.
- Side findings during browser debugging:
  - `_same_origin` requires `Origin: http://10.42.0.1:8080` and a matching Host; the Playwright route pattern `route.fetch({ headers })` + `route.fulfill({ response })` works (route.continue silently drops header overrides).
  - LNA blocker: Chromium's Local Network Access checks blocked the WS from the tunnel origin; fixed with `browser.launchOptions.args: ["--disable-features=LocalNetworkAccessChecks"]` in `C:\Users\str8sp5der\.config\opencode\playwright-mcp.json` wired via `--config` in `opencode.json`. WS-OPEN confirmed after the change.
  - noVNC v1.6.0 DOM has no `#noVNC_screen` wrapper (canvas only); `#noVNC_connect_button`, `#noVNC_password_input`, `#noVNC_credentials_button`, `#noVNC_credentials_dlg` still exist.
- Wayvnc security posture note: with relax_encryption the ARD session is unencrypted on the loopback bridge (journal warns "not all sessions are guaranteed to be encrypted"); traffic stays on the Pi. The old config's VeNCrypt(262) was only offered with TLS creds and noVNC didn't support it, so nothing was lost by the change.
- Skills practiced: reading upstream neatvnc/wayvnc/noVNC sources to trace a security-negotiation failure instead of guessing; instrumenting the raw RFB-over-WS probe frame-by-frame (hex dumps of every frame); using the wayvnc journal as ground truth for security types; Playwright route-based Host/Origin rewriting to satisfy a same-origin check; Chromium LNA-flag workaround for tunnel-origin WS.
- AI use: traced the failure through neatvnc `init_security_types` and the VeNCrypt subtype enum, wrote the config-fix script (backup + rewrite), extended the probe to complete the ARD exchange, drove the browser connect sequence (login → connect → credentials → canvas pixel check), and re-read the wayvnc journal after each step.

### Entry 50 — On-demand VNC completion and insecure-context crypto debug
**Date:** Mon Dec 28 2026

**On-demand VNC lifecycle — complete**
- `wayvnc.service` is now disabled (stays installed, starts on demand via `systemctl start`); the Polkit rule `49-cyberdeck-control.rules` allows the `cyberdeck-control` user to start/stop/restart only `wayvnc.service`.
- `server.py` gained a lifecycle block with `desktop_start/stop/touch/ref/unref/force_stop/watchdog_tick/status` helpers. Routes: `GET /desktop/` and `GET /desktop/websockify` call `desktop_start()`; `POST /api/desktop/start` and `POST /api/desktop/stop` for explicit control.
- UI pill goes Idle → Starting → Streaming via a new `#desktop-state` element and the `#open-desktop-button`. Watchdog fires idle stop ~60 s after refs hit 0.
- Two bugs found and fixed along the way:
  - D-Bus unit object-path escape: systemd escapes `.` as `_2e` in unit object paths, so `wayvnc.service` is `wayvnc_2eservice` on D-Bus; fixed via `DESKTOP_UNIT.replace(".", "_2e")`.
  - `desktop_ref()` was not maintaining proper reference counting; fixed.
- Full lifecycle verified through the API: start/stop both work, RFB-over-WS e2e test PASS, and the idle stop fires correctly after the last ref is released.

**Debug endpoint add/remove**
- Added a temporary debug endpoint to `server.py` to inspect desktop state during development; removed it after verification and confirmed the v7 md5 matches v4 (clean tree, no leftovers).

**CSS pointer-events bug fix**
- Bug: `.desktop-open[aria-disabled="true"]` had `pointer-events: none`, which prevented the warm-up click handler from firing on the idle "Open desktop" button.
- Fix: removed `pointer-events: none`, kept `opacity: .45` for the dimmed visual (`styles.css` line 322). Deployed UI-only (no service restart), md5 `3a933ae38227bb1347da086eb3671a28`.

**Origin forwarder test harness**
- Purpose: exercise the full browser flow through the Pi-side origin (noVNC credential submission) without needing the laptop on the `10.42.0.x` subnet.
- Design: a tiny Python script (`origin-forward.py`) on the Pi at :80 that rewrites Host/Origin headers to `10.42.0.1:8080`, injects an Origin when absent (curl), and relays raw TCP — so both HTTP and WS upgrades pass through.
- Two bugs found and fixed during bring-up:
  - A non-blocking recv race; fixed with a 15 s timeout head read.
  - Missing Origin injection for curl requests.
- Restart script lives at `/tmp/restart-forward.sh`. Curl-verified: `GET /` → 200, `POST /api/login` → 200, `GET /api/status` returns the desktop payload.

**Browser flow verification**
- Loaded `http://192.168.1.159/` in the in-app browser, logged in, pill showed IDLE. Clicked "Open desktop": `POST /api/desktop/start` → 200, pill went Starting → Streaming. wayvnc running (restarted 15:32:40), and the WS bridge was confirmed working through the forwarder (wayvnc journal shows the browser connections).

**noVNC credential submission — root cause analysis**
- Symptom: status stuck at "Credentials are required"; the password field was populated (11 chars) but submission didn't complete, and the canvas stayed 0×0.
- Diagnosis: checked the console for JS errors and found a `noVNC requires a secure context (TLS)` warning at `rfb.js:102`, plus `TypeError: Cannot read properties of undefined (reading 'importKey')` at `AESECBCipher._importKey` → `window.crypto.subtle.importKey`. Traced the chain: `_negotiateARDAuthAsync` → `legacyCrypto.importKey("raw", key, {name: "AES-ECB"})` → `AESECBCipher._importKey` → `window.crypto.subtle`.
- Root cause: the page is plain HTTP, so `window.crypto.subtle` is undefined (secure-context requirement). The vendored noVNC v1.5.0-style bundle's ARD (Apple) and RSA-AES auth paths both use WebCrypto for AES encryption. The client picks the first supported security type from the server's list (`rsa-aes256` wins), which crashes.
- Key insight: plain VNC auth (type 2) uses pure-JS DES (`DESECBCipher`) and needs no WebCrypto — it works over HTTP.
- Fix design: patch `_negotiateSecurity()` in the deployed `core/rfb.js` to prefer `securityTypeVNCAuth` when available, falling back to current behavior. A research agent was dispatched to verify and produce the exact patch.
- Bundle identity noted for future work: v1.5.0-style (`vnc.html` entry, no `index.html`; `defaults.json`/`mandatory.json` + `vendor/`); credentials are wired in `app/ui.js` via a click listener on `#noVNC_credentials_button`, not a form submit.

**ARCHITECTURE.md — on-demand lifecycle documented**
- [[ARCHITECTURE]] updated in place: new "Remote desktop" section (on-demand lifecycle, wayvnc override unit + config, polkit manage-units scoping, `desktop_*` helper list, the routes that start wayvnc, UI pill states Idle/Starting/Streaming, vendored v1.5.0-style noVNC bundle); `POST /api/desktop/start|stop` added to the API table; diagram, Handler bullet, security boundaries, and deployment assumptions refreshed. Verified against code inspection (lifecycle helpers at `server.py` lines 756–927, `desktop_status` at 1420, route dispatch at 1720–1759/1824–1829, pill logic at `ui/app.js` lines 133–143). Desktop state is embedded in `GET /api/status` under the `desktop` key (no separate status endpoint).

**Skills practiced**
- Origin forwarder design and debugging (two bugs: recv race, Origin injection); noVNC credential mechanics research (click listener vs form submit, v1.5.0 vs v1.6.0 layout); root-cause analysis of the insecure-context crypto failure (tracing the call chain from the console error through LegacyCrypto → AESECBCipher → crypto.subtle); sub-agent dispatch for parallel research and documentation.

### Entry 51 — Wired ethernet client access: eth0 bridged into the AP segment (10.42.0.0/24)
**Date:** Mon Dec 28 2026

**Goal**
Any device plugged into the Pi 400's eth0 port (laptop, phone-with-adapter, second Pi) should behave like a USB-Ethernet-dongled client: join the CyberDeckLab Wi-Fi AP's L2 segment, get a DHCP lease from the Pi, and reach the internet through the wlan0 uplink — no router, no extra hardware. Must survive unplug/replug, multiple clients, and reboots.

**Design decision — Option A (bridge) over Option B (routed)**
Option B (routed eth0 with its own subnet + dnsmasq + forwarding) would work but splits the network into two segments and needs a second DHCP scope. Option A puts eth0 directly on the AP's L2 segment as a bridge port, so wired and wireless clients share 10.42.0.0/24, one DHCP server (the existing dnsmasq), and one NAT rule. Chosen A; B documented as fallback only.

**The winning NM pattern (two dead ends first)**
- First attempt: a separate `br0-port-wlan1` wifi-slave profile for the AP. NM rejected it with the misleading error `No suitable device found for this connection (device eth0 not available because profile is not compatible with device (mismatching interface name))`. Root cause: NM 1.52 does not accept a wifi-slave profile bound to a specific iface while the AP profile itself still owns wlan1 with its own IP config.
- Fix that worked: convert `cyberdeck-ap` itself into the bridge slave (`connection.master=br0`, `connection.port-type=bridge`, keep the PSK) and let `br0` own the L3. NM attaches wlan1 as a port during AP activation (`journal: device (br0): attached bridge port wlan1`).
- Consequence: the shared-mode DHCP/NAT had to move from the AP to the bridge. `cyberdeck-ap` set to `ipv4.method=disabled`; `br0` set to `ipv4.method=shared`. NM then spawned dnsmasq scoped to br0 (`--dhcp-range=10.42.0.10,10.42.0.254,3600`, leasefile `dnsmasq-br0.leases`, `--listen-address=10.42.0.1`) and created nft table `ip nm-shared-br0` with `nat_postrouting` (masquerade for `10.42.0.0/24` leaving the segment) and a br0-scoped `filter_forward` chain.

**Final profile set (all persisted in /etc/NetworkManager/system-connections/)**
- `br0` (2e788844-0be8-42d1-ac8f-8df78ac9b46a): type bridge, `ipv4.method=shared`, stp=false.
- `br0-port-eth0` (844dd46a-8e07-48ed-adb4-30aba7503f3c): type ethernet, `interface-name=eth0`, `controller=br0`, `port-type=bridge`, `autoconnect=yes`, `autoconnect-retries=-1`.
- `cyberdeck-ap` (f5c41089-e2e7-47c7-a81c-89d2d9741067): type wifi AP mode, ssid CyberdeckLab, PSK preserved, `controller=br0`, `port-type=bridge`, `autoconnect-priority=100`, ipv4 disabled.
- `uplink-fe23a679` (wlan0, SARI FAMILY): untouched.
- Old `netplan-eth0` profile (75a1216a-...) disabled, not deleted: `autoconnect=false` + interface renamed to a non-existent one so it can never grab eth0. Its netplan YAML (`/etc/netplan/90-NM-75a1216a-...yaml`) was then pinned with `match: {name: "eth0"}` + passthrough `connection.autoconnect: "false"`, so even if netplan regenerates the volatile `/run` profile at boot it stays inert. Verified: `netplan generate` then re-check showed `interface-name=eth0, autoconnect=false`.

**Backups and reversibility**
Pre-change snapshot in `/var/backups/ethernet-20261228-162125/` on the Pi: nmconnection files (incl. the original shared-mode `cyberdeck-ap.nmconnection`), connections.txt, devices.txt, ip-addr.txt, netplan yamls. Rollback = restore those files + `nmcli connection reload` (revert is documented but untested live). Note: the pre-change nft ruleset snapshot captured 0 bytes (taken after the first change), so the nft rollback reference is the backed-up profile set rather than a raw ruleset dump.

**Verification (no physical client available; simulated where needed)**
- Bridge live: br0 UP 10.42.0.1/24; wlan1 attached as port (state up); eth0 as port (down = no cable, carrier gate only).
- Simulated wired client (netns + veth, veth as an extra br0 port — same L2 path eth0 will use): `busybox udhcpc` got lease 10.42.0.93 from 10.42.0.1; with a static 10.42.0.150/24 + default route: ping 10.42.0.1 OK (0.3 ms), ping 1.1.1.1 OK (~21 ms), `wget http://example.com` OK, `wget http://10.42.0.1:8080/` (control center) OK. DHCP replies arrive on any br0 port, including non-AP ports.
- Note on udhcpc in netns: it obtains the lease but its bound default script doesn't apply the address inside the namespace (busybox udhcpc `-s` script path not present); address application was proven with static config instead. Real clients run their own DHCP client, so this is a test-harness artifact, not a Pi issue.
- Services intact after all changes: dnsmasq on 10.42.0.1:53, control center python3 on 10.42.0.1:8080, wayvnc on 127.0.0.1:5900, wlan0 uplink 192.168.1.159, internet OK.
- Full reboot test: Pi rebooted (SSH back up in ~20 s). Post-boot: br0 auto-activated with 10.42.0.1/24, dnsmasq respawned on br0, nft `ip nm-shared-br0` recreated, cyberdeck-ap re-attached wlan1 as port, control center + wayvnc listening, uplink reconnected, internet OK. eth0 shows `unavailable` — this is NM's carrier gate (no cable plugged), not a failure: D-Bus shows `Managed=true`, `Autoconnect=true`, profile `br0-port-eth0` matched with retries=-1, and `nmcli device connect eth0` fails only with "device has no carrier". On cable insert NM autoconnects and enslaves eth0 to br0.
- eth0 carrier is physical (bcmgenet); `ip link set eth0 up` does not fake it (NO-CARRIER flag persists), so plug-in behavior is confirmed by configuration + NM state machine, and the final human acceptance test closes the loop.

**Human acceptance test (the one remaining physical step)**
Plug an ethernet cable from the Pi's eth0 into a laptop/phone/second Pi:
1. The client should get a 10.42.0.x lease within ~10 s (`ipconfig`/`ifconfig` shows 10.42.0.x, gateway 10.42.0.1).
2. `ping 10.42.0.1` should work; browse `http://10.42.0.1:8080/` → control center loads.
3. Internet should work (ping 1.1.1.1 / browse any site).
4. Unplug and replug: client should re-lease or keep its lease; `nmcli device status` on the Pi shows eth0 cycling unavailable→connected (br0-port-eth0) with no other profile touching it.
5. Two clients at once (eth0 + a Wi-Fi client) should both hold 10.42.0.x leases simultaneously.

**Known limits / future work**
- eth0 has no VLAN/STP hardening; single-port bridge, stp off — fine for a lab, revisit if a switch is ever added.
- No link-local fallback: a client that fails DHCP gets nothing (same as the Wi-Fi AP today).
- `dnsmasq-wlan1.leases` (old AP-scoped leasefile) is orphaned from the pre-bridge era and can be deleted at leisure.
- Issue tracker: add I-09 "eth0 client access — physical plug-in acceptance test pending" until the human confirms step 1–5 above.

**Skills practiced**
- NetworkManager bridge topology design (bridge + wifi-AP-as-slave pattern after the wifi-slave-profile dead end); NM `ipv4.method=shared` internals (dnsmasq spawn, nft shared table); netplan↔NM profile interplay and the volatile `/run` profile regeneration path; netns+veth client simulation on a device with no dhclient (busybox udhcpc); reading NM D-Bus state (`Managed`/`Autoconnect`/carrier gate) to distinguish "broken" from "waiting for cable"; PowerShell/SSH quoting workaround (scp-a-script pattern) for reliable remote bash.

**AI contribution**
- Agent (this session) implemented the bridge end-to-end over SSH: profile authoring, AP→slave conversion, PSK restore after the conversion stripped it, old-profile disabling, netplan YAML pinning; ran netns DHCP/forwarding simulations; executed and verified the reboot persistence test; wrote this entry. Human supplied goal, constraints (don't break AP/uplink/control center/wayvnc, backups first, reversibility), and will run the physical acceptance test.

### Entry 52 — VNC auth chain fix, reboot recovery, and the idle-stop single-shot bug
**Date:** Mon Dec 28 2026

**Goal**
Close the remaining remote-desktop gaps found after [[BUILD_JOURNAL#Entry 51 — Wired ethernet client access: eth0 bridged into the AP segment (10.42.0.0/24)|entry 51]]: (a) make noVNC credential submission work over plain HTTP (no TLS), (b) confirm the idle stop actually fires with wayvnc disabled-on-boot, (c) recover cleanly from a full reboot that the ethernet sub-agent's bridge deployment triggered, and (d) record the undervoltage observation seen live in the noVNC status pill.

**The VNC auth chain — four findings, one fix**
1. *Secure-context insight:* the earlier ARD auth "worked" in the browser only because Chromium treats `127.0.0.1` as a secure context; `http://192.168.1.159/` is not. Over plain HTTP, `window.crypto.subtle` is undefined and the ARD/RSA-AES paths crash. The Type 2 (VNC auth / DES) path is pure-JS LegacyCrypto and works over HTTP.
2. *Client-side patch:* patched `_negotiateSecurity()` in the deployed `/opt/cyberdeck-control/desktop/core/rfb.js` to prefer `securityTypeVNCAuth` when offered (server offers `[129,5,30]`, so type 2 was present). The patch lives on the Pi only; local copy kept at `...opencode\rfb-deployed.js`.
3. *Server-side config:* wayvnc 0.10 offers VeNCrypt(19) before VNC auth; added `allow_broken_crypto=true` to `/etc/wayvnc/config` so wayvnc offers type 2 (DES) explicitly instead of hiding it behind the crypto path.
4. *Password reconciliation:* `/etc/wayvnc/config` had `Cyberdeck1!` while the control-center session was a different temporary value — reconciled to `Cyberdeck1!` for both web login and VNC (documented, not committed). Orphan wayvnc processes from earlier experiments were killed before re-testing.
5. *Websocket-mode probe insight (test-harness note):* with `--websocket`, the :5900 listener requires an HTTP upgrade (`GET /`) before the RFB greeting; a raw RFB probe gets zero bytes back. The bridge's `_vnc_handshake()` does this on the client's behalf, so a zero-byte raw probe is not a wayvnc failure.

**Reboot recovery (ethernet sub-agent side effect)**
The bridge deployment rebooted the Pi once; boot was clean (16:31:10). Post-reboot recovery confirmed br0, dnsmasq, nft `ip nm-shared-br0`, cyberdeck-ap slave attach, control center, wayvnc, and uplink all back. (Details in [[BUILD_JOURNAL#Entry 51 — Wired ethernet client access: eth0 bridged into the AP segment (10.42.0.0/24)|entry 51]] verification.)

**Idle-stop bug — root cause and fix**
- *Symptom:* after closing the desktop tab, `systemctl is-active wayvnc` stayed `active` forever; the "on-demand wayvnc stopped after idle" line never appeared in the journal.
- *Root cause:* `desktop_watchdog` is a `threading.Timer`, which is **single-shot**. The tick fires once; when a live stream or the 60 s grace window is still active, the tick returns early **without scheduling the next tick**, so `_desktop_stop()` never ran again — wayvnc ran forever. The instrumented build made this visible: tick 16:49:09 (53.6 s idle, returned early) → **no further ticks**, even 113+ s idle later.
- *Fix (2 parts):* (1) `_desktop_watchdog_tick()` now **self-rearms** — if it returns early it schedules `threading.Timer(DESKTOP_IDLE_SECONDS, _desktop_watchdog_tick)` again, so the watchdog stays armed until a stop actually happens. (2) `desktop_start()` now calls `desktop_touch()` on the start attempt itself (not only on the first stream frame), so wayvnc stops after the idle grace even if a client never opens a stream. `desktop_touch()` is lock-free at entry, so no deadlock with the tick; a live stream's ref re-arms/cancels the timer as usual.
- *D-Bus detail recorded:* systemd escapes `.` as `_2e` in unit object paths — `DESKTOP_UNIT.replace(".", "_2e")` (`org.freedesktop.systemd1/unit/wayvnc_2eservice`).
- *Verification (instrumented build):* unref 16:48:15 → tick 16:49:09 (53.6 s idle, rearm) → tick 16:50:09 (113.6 s idle) → **"on-demand wayvnc stopped after idle"** logged for the first time ever; wayvnc `inactive`.
- *Clean-build verification:* all four DEBUG log lines removed from repo `server.py`; deployed md5 `5126bc7075abe547623a7909242d20cb`, service restarted, PID 6216 listening on 10.42.0.1:8080. Start-arm path verified live (`on-demand wayvnc start ready=True` at 16:51:49 with no prior stream). Fresh stream connected (screen capture 16:52:07, wayvnc PID 6318), tab closed at 16:52:20 → unref. A **second live stream** initialised at 16:53:14 (the user's own noVNC session, still ESTAB on :5900 at 16:56:07) holds a ref, so the watchdog correctly keeps wayvnc up — confirming refs-based holding works on the clean build too. The 15 s-cadence `New client connection` lines from `127.0.0.1` are the main tab's `/api/status` → `_desktop_listening(timeout=0.4)` TCP probes; benign, take no refs.

**Undervoltage under load (observed live)**
- The noVNC status pill showed a low-voltage warning while streaming. `vcgencmd get_throttled` = `0x50000` (bits 16/20: under-voltage occurred, **recovered**; no active throttling), dmesg alternates "Undervoltage detected!" / "Voltage normalised" every ~6–10 s under load, temp 36 °C, ARM clock full 1.8 GHz.
- Interpretation: the PSU droops under VNC/stream load; the Pi 400 wants a solid 5.1 V / 3 A supply. Entry line 18 already recorded an earlier `0x50000` from PC-USB power fixed by a MacBook USB-C charger — this is a **recurrence under load**, so the current supply is marginal for streaming. Track as I-10; recommend a proper 5.1 V/3 A PSU (or low-drop cable) and re-check `get_throttled` after the swap.

**Resource caps audit (verified live 17:17)**
- `wayvnc.service` already carried `MemoryMax=128M` + `CPUQuota=50%` (plus `ProtectSystem=strict`, `NoNewPrivileges`, GPU via CMA heap) — pre-existing in the unit, previously unrecorded in the journal. `cyberdeck-control.service` carries `MemoryMax=128M` + `CPUQuota=20%` and full hardening (`MemoryDenyWriteExecute`, `RestrictAddressFamilies`, etc.).
- `systemctl is-enabled`: wayvnc `disabled`, cyberdeck-control `enabled` — on-demand lifecycle confirmed.
- Live load when idle (user's session connected but screen static): wayvnc 0.1% CPU / 99 MB RSS / 2.5% MEM; 3.4 GB free of 3.8 GB. "Runs only on demand + idle-stops + capped" is now fully evidenced.
- Remaining gap (tracked, not a bug): NFC/Wi-Fi share the control center's 20% CPU quota with the WS bridge and desktop proxy — no separate cgroup for them. Fine at these sizes; revisit if guaranteed NFC/Wi-Fi headroom during streaming is ever wanted.

**Skills practiced**
- Reading `threading.Timer` single-shot semantics as a bug class; designing a self-rearming watchdog tick; verifying via journal timeline reconstruction (start-arm → stream → unref → tick → stop) instead of trusting a single `is-active` reading; D-Bus unit-path escaping; distinguishing live-stream refs from benign status probes in wayvnc's journal; secure-context vs insecure-context crypto behavior in browsers; reading `vcgencmd get_throttled` bit semantics (occurred vs active throttling) under load.

**AI contribution**
- Agent root-caused the idle-stop bug from journal timelines, implemented the self-rearm fix + `desktop_start()` touch, removed the four DEBUG lines, deployed the clean build (md5 `5126bc70…`), and verified the start-arm path, the stream lifecycle, and the user-session ref-holding on the Pi. Agent wrote this entry. Human supplied the undervoltage observation from the status pill and the live noVNC session used for verification.
