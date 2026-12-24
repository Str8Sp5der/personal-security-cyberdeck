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

## Backend responsibilities

`server.py` uses only Python's standard library plus the Raspberry Pi OS `python3-dbus` binding. It has these main areas:

- `run`, `nm_objects`, and profile helpers: fixed-argument local commands and NetworkManager D-Bus operations.
- `scan_networks`, `_iw_link`, `_ap_clients`, and `status_payload`: current wireless and client state. Client rows are limited to currently associated `wlan1` stations; the service enriches them from DHCP leases when readable, then `/proc/net/arp` for IP/MAC data. It does not need read access to NetworkManager's root-only state directory.
- `UplinkSelector`: every 35 seconds scans and considers only saved profiles with autoconnect enabled. Higher profile priority wins. Equal-priority switching needs a signal improvement of 22 percentage points. It requires two consecutive observations and has a 60-second switch cooldown. Manual mode disables proactive switching.
- `Handler`: static file serving, session login, same-origin guarded mutations, and JSON API.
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

## Security boundaries

- Bind defaults to `10.42.0.1:8080`; do not expose this controller on the uplink or public interfaces.
- The service runs as the unprivileged `cyberdeck-control` account with systemd resource and filesystem restrictions. The Polkit rule grants only NetworkManager scan, network control, system-profile modification, and protected Wi-Fi sharing actions to that account.
- The web service does not execute user-provided shell commands. Keep subprocess argument lists fixed and avoid logging request bodies, URLs with secrets, or credentials.
- The UI uses HTTP, so protection depends on the private WPA2 AP and application login. Do not describe this as end-to-end encrypted.
- The SSH account `z` currently has a no-password full sudo rule for automation. It is a distinct security debt, not a capability that should be copied into this service.

## Deployment assumptions

The systemd unit expects the source at `/opt/cyberdeck-control/server.py`, UI at `/opt/cyberdeck-control/ui`, and credentials at `/etc/cyberdeck-control/credentials.json`. NetworkManager must be active and expose `wlan0` and `wlan1`. The AP profile `cyberdeck-ap` must already exist. These are current device assumptions, not a general installer; update deployment docs if they change.

## Known limitations

- WPA-Enterprise/EAP and captive portal workflows are not supported.
- Saved profile prioritization is a lightweight heuristic, not a full route-quality monitor.
- AP setting save responds before the background AP restart completes. If reactivation fails, the service logs an error but there is no automatic rollback yet.
- End-to-end client validation (phone/Retroid joins AP and reaches internet) is still needed.
- The current temporary dashboard and AP password is shared during bring-up and intentionally is not recorded in Git. Replace it with distinct strong passwords before relying on the cyberdeck outside this build phase.
