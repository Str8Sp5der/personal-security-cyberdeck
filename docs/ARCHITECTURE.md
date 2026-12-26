# Architecture and API

## Runtime shape

```text
Phone / Retroid browser
        |
        | HTTP, private AP only (10.42.0.1:8080)
        v
Static UI + Python controller (`cyberdeck-control` user)
        |                         |
        | NetworkManager D-Bus     | read-only radio status (`iw`)
        v                         v
NetworkManager                 wlan0 uplink / wlan1 AP
        |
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
- `Handler`: static file serving, session login, same-origin guarded mutations, and JSON API.
- The explicit `POST /api/nfc/scan` route runs bounded `nfc-scan-device -v` and `nfc-list -v` commands against the fixed SPI device, returns the chip model and at most a present tag's technology/UID, and does not store scan data. The controller service needs supplementary membership in the OS `spi` group to access `/dev/spidev0.0`.
- `_restart_ap`: applies a brief delayed down/up to `cyberdeck-ap` after an AP setting change; client disconnection is expected.

Profile credentials are owned by NetworkManager. The controller password verifier is read from `/etc/cyberdeck-control/credentials.json`, not from this repository. Runtime state (including auto/manual mode) is stored under `/var/lib/cyberdeck-control/`.

## API

All routes are same-origin at `http://10.42.0.1:8080`. Login creates an HttpOnly, SameSite=Strict session cookie with a 12-hour lifetime. Authenticated mutations also require an Origin matching this host. JSON request bodies are limited to 8 KiB. Error responses use an `error` field.

| Method and path | Authentication | Purpose |
| --- | --- | --- |
| `GET /api/status` | Session | AP, uplink, internet reachability, mode, and clients |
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

The static UI is served at `/`, `/ui/index.html`, `/ui/app.js`, and `/ui/styles.css`. Frontend request details are also in `ui/README.md`.

## NFC integration

The PN532 is an HW-230/ITEAD-style board and is verified communicating as `PN532 v1.6` over SPI. See [`NFC.md`](NFC.md) for the pin map and bring-up record. Local code now has a bounded explicit scan route and authenticated UI panel; deployment awaits restoration of the A7000 AP interface. The scan only returns chip model and, when present, a tag's technology/UID. It does not store tag data. Do not claim generic card cloning or emulation support: supported behavior depends on the tag type and library.

## Security boundaries

- Bind defaults to `10.42.0.1:8080`; do not expose this controller on the uplink or public interfaces.
- The service runs as the unprivileged `cyberdeck-control` account with systemd resource and filesystem restrictions. The Polkit rule grants only NetworkManager scan, network control, system-profile modification, and protected Wi-Fi sharing actions to that account.
- The service also receives the existing `spi` group so its fixed read-only NFC endpoint can access the PN532. No tag-write or emulation command is exposed.
- The web service does not execute user-provided shell commands. Keep subprocess argument lists fixed and avoid logging request bodies, URLs with secrets, or credentials.
- The UI uses HTTP, so protection depends on the private WPA2 AP and application login. Do not describe this as end-to-end encrypted.
- The SSH account `z` currently has a no-password full sudo rule for automation. It is a distinct security debt, not a capability that should be copied into this service.

## Deployment assumptions

The systemd unit expects the source at `/opt/cyberdeck-control/server.py`, UI at `/opt/cyberdeck-control/ui`, and credentials at `/etc/cyberdeck-control/credentials.json`. NetworkManager must be active and expose `wlan0` and `wlan1`. The AP profile `cyberdeck-ap` must already exist. These are current device assumptions, not a general installer; update deployment docs if they change.

## Known limitations

- WPA-Enterprise/EAP and captive portal workflows are not supported.
- Saved profile prioritization is a lightweight heuristic, not a full route-quality monitor.
- AP setting save responds before the background AP restart completes. If reactivation fails, the service logs an error but there is no automatic rollback yet.
- A phone-hotspot uplink, AP-client address/DNS path, client internet, and direct access to the home gateway's DNS service have been observed. Other uplink devices may not expose services or answer requests; document client-to-client behavior if it matters for the intended lab use.
- The current temporary dashboard and AP password is shared during bring-up and intentionally is not recorded in Git. Replace it with distinct strong passwords before relying on the cyberdeck outside this build phase.
