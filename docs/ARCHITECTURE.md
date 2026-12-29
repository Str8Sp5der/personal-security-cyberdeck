# Architecture and API

## Runtime shape

```text
Phone / Retroid browser
        |
        | HTTP + WebSocket, private AP only (10.42.0.1:8080)
        v
Static UI + Python controller (`cyberdeck-control` user)
        |               |                  |
        | NetworkManager | read-only radio  | VNC bridge + noVNC
        | D-Bus          | status (`iw`)     | bundle (`/desktop`)
        v               v                  v
NetworkManager       wlan0/wlan1      wayvnc (127.0.0.1:5900)
        |                              Labwc session, user z,
        |                              started on demand
        +-- saved uplink profiles, DHCP/DNS/NAT shared AP
```

The Raspberry Pi 400 is the host. The Netgear A7000 is currently `wlan1` and hosts `cyberdeck-ap` / SSID `CyberdeckLab` at `10.42.0.1/24`. The built-in `wlan0` is the upstream Wi-Fi interface. NetworkManager shared mode on the AP provides DHCP, DNS forwarding, and NAT through the Pi's active default route. The AP can remain local when the uplink is absent.

This is a separate routed Layer 3 network for CyberdeckLab clients, not a tagged 802.1Q VLAN. AP clients receive `10.42.0.x/24`, with the Pi at `10.42.0.1` as their local gateway and DNS server. The Pi's `wlan0` separately gets an address from whichever saved uplink is active. Switching uplinks changes the Pi's upstream address and route; it does not move AP clients into the uplink's subnet. NAT carries outbound traffic through the selected uplink.

Observed during the phone-hotspot check: an AP client retained `10.42.0.145`; the Pi's uplink was `172.20.10.10/28` via `172.20.10.1`. NetworkManager reported `ipv4.method=shared`, dnsmasq listened on `10.42.0.1:53` and UDP 67, and a query sent to `10.42.0.1` resolved successfully. The Pi also reported full connectivity and an HTTPS request succeeded.

From that same AP client, a DNS query sent directly to the home uplink gateway at `192.168.1.254` later succeeded. A direct DNS query to the phone-hotspot gateway at `172.20.10.1` timed out. This shows one reachable uplink-LAN service and one target that did not answer; it does not imply an allowlist. The forwarding path permits outbound AP-client traffic, while each uplink device decides which services to answer.

The private AP subnet is available to devices associated with CyberdeckLab. It is separate from the active uplink subnet and is not a tagged 802.1Q VLAN. Uplink devices do not have a route to AP clients by default; the local control center also binds only to the AP address.

**Desired access policy:** AP clients may initiate connections to the internet and to any reachable device on the active uplink LAN. NetworkManager's shared-mode rules allow forwarding from `wlan1` and masquerade AP client traffic through the Pi's `wlan0` address, so uplink devices see the Pi as the source. Uplink devices do not get a route to the AP subnet and cannot initiate sessions to AP clients by default; no port forwards are configured. A destination device's own firewall or service can still refuse a connection. Clients associated to the same AP may communicate with one another; client-to-client isolation is not configured.

## Backend responsibilities

`server.py` uses only Python's standard library plus the Raspberry Pi OS `python3-dbus` binding. It has these main areas:

- `run`, `nm_objects`, and profile helpers: fixed-argument local commands and NetworkManager D-Bus operations.
- `scan_networks`, `_iw_link`, `_ap_clients`, and `status_payload`: current wireless and client state. Client rows are limited to currently associated `wlan1` stations; the service enriches them from DHCP leases when readable, then `/proc/net/arp` for IP/MAC data. If a friendly hostname is unavailable, the UI labels the client `Unnamed Wi-Fi device`. The service does not need read access to NetworkManager's root-only state directory.
- `UplinkSelector`: every 35 seconds scans and considers only saved profiles with autoconnect enabled. Higher profile priority wins. Equal-priority switching needs a signal improvement of 22 percentage points. It requires two consecutive observations and has a 60-second switch cooldown. Manual mode disables proactive switching.
- `Handler`: static file serving, session login, same-origin guarded mutations, and JSON API. The `/desktop*` prefix is dispatched before the static routes: `/desktop` redirects to `/desktop/`, `/desktop/websockify` performs the WebSocket upgrade and bridges the VNC stream, and any other `/desktop/...` path serves the vendored noVNC bundle with the `/desktop/` prefix stripped (so `/desktop/app/ui.js` maps to `desktop/app/ui.js`). The bundle is at `/opt/cyberdeck-control/desktop/` (root-owned, group-readable), pointed at by `CYBERDECK_DESKTOP`. See [Remote desktop](#remote-desktop) for the on-demand lifecycle that surrounds these routes.
- `POST /api/nfc/scan` runs bounded `nfc-scan-device -v` and `nfc-list -v` commands against the fixed SPI device and returns the chip model and at most a present tag's technology/UID. `POST /api/nfc/read` reads the presented tag as a Type 2 dump or Type 4 NDEF file (bounded timeouts, `nfc_lock`), parses NDEF records, and returns the raw dump hex; `POST /api/nfc/write` writes one UTF-8 text record (optionally guarded by a UID prefix the caller must confirm) to a presented NTAG21x/Type 2 tag (libnfc 1.8.0 has no Type 4 NDEF writer; Type 4 targets are rejected with a 422). `POST /api/nfc/emulate/start` launches `nfc-emulate-forum-tag4` on a generated Type 4 TLV file with one text record (≤2048 bytes); `POST /api/nfc/emulate/stop` SIGINTs then SIGKILLs it; `GET /api/nfc/emulate` reports the reconciled state (persisted PID + live process check). Emulation state lives in `/var/lib/cyberdeck-control/nfc-emulation.json`; NDEF files are written under `/var/lib/cyberdeck-control/nfc/` with 0600 permissions. The controller service needs supplementary membership in the OS `spi` group to access `/dev/spidev0.0`.
- `_restart_ap`: applies a brief delayed down/up to `cyberdeck-ap` after an AP setting change; client disconnection is expected.

Profile credentials are owned by NetworkManager. The controller password verifier is read from `/etc/cyberdeck-control/credentials.json`, not from this repository. Runtime state (including auto/manual mode) is stored under `/var/lib/cyberdeck-control/`.

## API

All routes are same-origin at `http://10.42.0.1:8080`. Login creates an HttpOnly, SameSite=Strict session cookie with a 12-hour lifetime. Authenticated mutations also require an Origin matching this host. JSON request bodies are limited to 8 KiB (4 KiB on the NFC write and emulate-start routes). Error responses use an `error` field.

| Method and path | Authentication | Purpose |
| --- | --- | --- |
| `GET /api/status` | Session | AP, uplink, internet reachability, mode, clients, and `desktop.available` (whether the wayvnc listener answers) |
| `GET /api/profiles` | Session | Saved profile metadata (never returns passwords) |
| `GET /api/scan` | Session | Visible uplink networks from `wlan0` |
| `POST /api/login` | No session; same origin | Body `{password}`; creates session |
| `POST /api/logout` | Session + same origin | Ends session |
| `POST /api/profiles` | Session + same origin | Body `{ssid,password,priority,autoconnect}`; saves authorized open/WPA-Personal profile |
| `POST /api/profiles/{uuid}/connect` | Session + same origin | Connects one saved profile on `wlan0` |
| `PATCH /api/profiles/{uuid}` | Session + same origin | Body `{priority,autoconnect}` |
| `DELETE /api/profiles/{uuid}` | Session + same origin | Removes a saved profile |
| `POST /api/mode` | Session + same origin | Body `{mode:"auto"}` or `{mode:"manual"}` |
| `POST /api/ap` | Session + same origin | Body `{ssid,password,confirm_disconnect:true}`; blank password retains current key |
| `POST /api/nfc/scan` | Session | Reader health plus, when a tag is present, its technology/UID and a parsed NDEF preview |
| `POST /api/nfc/read` | Session | Reads the presented tag: Type 2 raw dump hex, or Type 4 NDEF records; bounded 15 s tag wait |
| `POST /api/nfc/write` | Session | Body `{text,uid_prefix}`; writes one text record to a presented NTAG21x/Type 2 tag (Type 4 rejected with 422); the caller must confirm a non-empty UID prefix |
| `GET /api/nfc/emulate` | Session | Reconciled emulation state (`running`, `name`, `pid`, `started_at`) |
| `POST /api/nfc/emulate/start` | Session | Body `{name,text}`; starts a persistent Type 4 text-record emulation |
| `POST /api/nfc/emulate/stop` | Session | Stops the emulation (SIGINT, then SIGKILL after 2 s); idempotent |
| `POST /api/desktop/start` | Session + same origin | Starts wayvnc on demand and waits for its listener; body `{}`; responds with `{started, ...status}` |
| `POST /api/desktop/stop` | Session + same origin | Stops wayvnc immediately (drops live-stream refs and cancels the watchdog); responds with `{stopped, ...status}` |
| `GET /desktop` | Session | Redirects to `/desktop/` (the noVNC page) |
| `GET /desktop/...` | Session | Vendored noVNC bundle and WebSocket bridge (`/desktop/websockify`) to `127.0.0.1:5900` |

The static UI is served at `/`, `/ui/index.html`, `/ui/app.js`, and `/ui/styles.css`. Frontend request details are also in [[../ui/README|ui/README.md]].

## Remote desktop

The Pi's own screen is served over VNC through the controller, so the whole desktop experience stays on one origin behind the same login. wayvnc listens on `127.0.0.1:5900` in native WebSocket mode and runs under the session owner `z`; the controller proxies the noVNC page, its static assets, and the raw WebSocket stream through port 8080.

### On-demand lifecycle

wayvnc is not always on. It is installed but `systemctl disable`d, so it does not start at boot; the control center starts it the first time the desktop is opened and stops it again after a quiet period, so an idle deck is not carrying a VNC server.

**`wayvnc.service`** (override unit at `/etc/systemd/system/wayvnc.service`, shadowing the package unit): `Type=simple`, `User=z`, Wayland/Labwc session, `MemoryMax=128M`, `CPUQuota=50%`, `ProtectSystem=strict`, `PrivateTmp`. Its config lives at `/etc/wayvnc/config`: loopback only (`127.0.0.1:5900`), `enable_auth=true` with a VNC password, `relax_encryption=true`, and no TLS certs — which makes wayvnc offer `[rsa-aes256, rsa-aes128, apple-dh]` and noVNC pick ARD(30) + password (see BUILD_JOURNAL [[BUILD_JOURNAL#Entry 49 — noVNC desktop verified end-to-end in a real browser; wayvnc security-types root cause found and fixed|entry 49]] for why the old TLS-cred config failed).

**Polkit rule** (`/etc/polkit-1/rules.d/49-cyberdeck-control.rules`, deployed from `deploy/49-cyberdeck-control.rules`): the `cyberdeck-control` user may invoke `org.freedesktop.systemd1.manage-units` only for `wayvnc.service`, and only with verbs `start`, `stop`, or `restart`. It cannot reload, mask, preset, or touch any other unit.

**`server.py` lifecycle helpers:**

- `desktop_start()` — starts wayvnc via systemd D-Bus (`org.freedesktop.systemd1` `StartUnit`), then blocks up to `DESKTOP_START_TIMEOUT` (30 s) for the loopback listener to answer. Fast path when the listener already answers.
- `desktop_stop()` (via `_desktop_stop()`) — stops wayvnc via D-Bus `StopUnit`.
- `desktop_ref()` / `desktop_unref()` — reference counting for live client streams; the first ref cancels a pending idle stop, the last unref arms the watchdog.
- `desktop_touch()` — records activity and (re)arms the idle watchdog.
- `desktop_force_stop()` — immediate stop used by `POST /api/desktop/stop`: drops live-stream refs and cancels the watchdog first, so a connected client simply loses its stream and the next page load restarts wayvnc.
- `desktop_watchdog_tick()` — fires ~60 s (`DESKTOP_IDLE_SECONDS`, env-overridable) after the last activity; stops wayvnc when refs are 0.
- `desktop_status()` — returns `{available, running, unit, load_state, active_state}`; `available` is the cheap listener probe, `running` reflects the unit's ActiveState so the UI can tell "stopped, will start" from "starting". This payload is embedded in `GET /api/status` under `desktop`.
- Unit state is read from systemd D-Bus; the unit object path escapes `.` as `_2e` (`wayvnc.service` → `/org/freedesktop/systemd1/unit/wayvnc_2eservice`).

**Routes that start wayvnc:** `GET /desktop/` (serves the noVNC `vnc.html`) and `GET /desktop/websockify` (the WebSocket bridge to `127.0.0.1:5900`) both call `desktop_start()` on request, so a page load or a racing client stream brings the listener up either way. `POST /api/desktop/start` and `POST /api/desktop/stop` give explicit control.

### UI pill

The desktop card carries a `#desktop-state` pill driven from `GET /api/status`: **Idle** (gray) when the unit is stopped, **Starting** (yellow) when the unit is active but the listener has not answered yet, **Streaming** (green) when wayvnc's listener answers. The `#open-desktop-button` link sets `aria-disabled="true"` while idle — dimmed but still clickable (the CSS only lowers opacity; `pointer-events` stays enabled). Its click handler intercepts the idle case: `preventDefault` → pill to Starting → `POST /api/desktop/start` (best-effort head start; the page load also retries the start server-side) → `window.open("desktop/")`.

### noVNC bundle

The bundle at `/opt/cyberdeck-control/desktop/` is a vendored noVNC v1.5.0-style tree (entry point `vnc.html`, not `index.html`). Structure: `app/` (UI, including `app/ui.js` where the VNC password is wired in via a click listener on `#noVNC_credentials_button`), `core/` (RFB client + crypto), `vendor/` (browserfs and friends), plus `defaults.json`, `mandatory.json`, and `package.json`. The tree is served as-is from `DESKTOP_DIR` with the `/desktop/` prefix stripped.

## NFC integration

The PN532 is an HW-230/ITEAD-style board and is verified communicating as `PN532 v1.6` over SPI. See [[NFC]] for the pin map and bring-up record. Beyond the bounded scan, the controller exposes read (Type 2 dump or Type 4 NDEF file), write (one text record, Type 2 or Type 4 depending on the detected tag), and Type 4 text-record emulation (`nfc-emulate-forum-tag4` on a generated TLV file). Emulation is a persistent listener process reconciled against `/var/lib/cyberdeck-control/nfc-emulation.json`, so it survives a service restart; NDEF files are written under `/var/lib/cyberdeck-control/nfc/` with 0600 permissions. Do not claim generic card cloning or full tag-type emulation: supported behavior depends on the tag type and the PN532's target mode (target mode exposes only a short UID, so exact 7-byte-UID tags such as Amiibos cannot be replicated). Do not claim write-path verification for a tag type until a known tag of that type has been written and read back.

## Security boundaries

- Bind defaults to `10.42.0.1:8080`; do not expose this controller on the uplink or public interfaces.
- The service runs as the unprivileged `cyberdeck-control` account with systemd resource and filesystem restrictions. The Polkit rule grants only NetworkManager scan, network control, system-profile modification, and protected Wi-Fi sharing actions to that account, plus `org.freedesktop.systemd1.manage-units` scoped to `wayvnc.service` with verbs `start`/`stop`/`restart` only.
- The service also receives the existing `spi` group so its fixed NFC endpoints can access the PN532. NFC read/write/emulate run as the service account with a fixed environment and argument lists; emulation state is written under `/var/lib/cyberdeck-control/`.
- The `/desktop*` prefix proxies to a local wayvnc listener on `127.0.0.1:5900` that runs as the session owner `z` under the override `wayvnc.service`; only the WebSocket bridge and bundle assets traverse the controller, and the noVNC page itself is served from the same origin. The wayvnc listener is loopback-only and not exposed on the AP interface, and the unit is started on demand (disabled at boot, stopped after ~60 s idle) rather than always running.
- The web service does not execute user-provided shell commands. Keep subprocess argument lists fixed and avoid logging request bodies, URLs with secrets, or credentials.
- The UI uses HTTP, so protection depends on the private WPA2 AP and application login. Do not describe this as end-to-end encrypted.
- The SSH account `z` currently has a no-password full sudo rule for automation. It is a distinct security debt, not a capability that should be copied into this service.

## Deployment assumptions

The systemd unit expects the source at `/opt/cyberdeck-control/server.py`, UI at `/opt/cyberdeck-control/ui`, credentials at `/etc/cyberdeck-control/credentials.json`, the Polkit rule at `/etc/polkit-1/rules.d/49-cyberdeck-control.rules`, the override `wayvnc.service` at `/etc/systemd/system/wayvnc.service` with its config at `/etc/wayvnc/config` (disabled at boot; started on demand), and (optionally) the noVNC bundle at `/opt/cyberdeck-control/desktop/`. NetworkManager must be active and expose `wlan0` and `wlan1`. The AP profile `cyberdeck-ap` must already exist. These are current device assumptions, not a general installer; update deployment docs if they change.

## Known limitations

- WPA-Enterprise/EAP and captive portal workflows are not supported.
- Saved profile prioritization is a lightweight heuristic, not a full route-quality monitor.
- AP setting save responds before the background AP restart completes. If reactivation fails, the service logs an error but there is no automatic rollback yet.
- A phone-hotspot uplink, AP-client address/DNS path, client internet, and direct access to the home gateway's DNS service have been observed. Other uplink devices may not expose services or answer requests; document client-to-client behavior if it matters for the intended lab use.
- The current temporary dashboard and AP password is shared during bring-up and intentionally is not recorded in Git. Replace it with distinct strong passwords before relying on the cyberdeck outside this build phase.
