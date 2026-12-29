# Cyberdeck local network dashboard

> Part of the [[Vault-Index|cyberdeck vault]]; see [[ARCHITECTURE]] for the full API and [[BUILD_JOURNAL]] for history.

Static, dependency-free dashboard assets for the local control service. It is designed for phones and the Retroid Pocket 5 and should be served from the same origin as the API at `http://10.42.0.1:8080`.

## Security and behavior

- The page sends requests only to same-origin API paths and does not write Wi-Fi credentials to browser storage.
- The password input is cleared after every add attempt, including failed requests.
- Profile names are inserted as text, not HTML.
- This UI expects the backend to authenticate clients, bind the service to the private AP address, validate SSIDs/passwords/priorities, avoid logging submitted credentials, and protect mutating endpoints against cross-site requests.
- The UI manages only profiles that the user explicitly adds; it does not scan and join unknown secured networks.
- After successful sign-in, the page scrolls to the dashboard heading and announces that controls are ready. The client panel shows associated AP stations, enriching them with IP/MAC data from local system tables when DHCP lease details are not readable by the service account.
- The NFC panel performs an explicit, authenticated, read-only scan when its button is pressed. It shows the reader model and, if a tag is present, the tag technology and UID. It does not poll automatically, write to tags, or emulate cards. Scan only tags you own or have permission to test.

## API expected

- `GET /api/status` → `{ ap: { ssid, ip, clients: [{ name, ip, mac }] }, uplink: { connected, ssid, signal, internet }, mode: "auto" | "manual" }`
- `GET /api/profiles` → `[{ id, ssid, priority, autoconnect, active }]`
- `PATCH /api/profiles/{id}` JSON `{ priority, autoconnect }` (edit only; must not connect or switch uplink)
- `GET /api/scan` → `[{ ssid, signal, security }]` (`signal` is a percentage; hidden/empty SSIDs should be omitted)
- `POST /api/profiles` JSON `{ ssid, password, priority, autoconnect }`
- `POST /api/profiles/{id}/connect`
- `DELETE /api/profiles/{id}`
- `POST /api/mode` JSON `{ mode: "auto" | "manual" }`
- `POST /api/ap` JSON `{ ssid, password, confirm_disconnect: true }` (`password` may be empty to retain the current AP password)
- `POST /api/login` JSON `{ password }`; successful response sets a same-origin, `HttpOnly`, `SameSite=Strict` session cookie.
- `POST /api/logout` clears the session cookie.
- `POST /api/nfc/scan` → `{ reader: { connected, chip }, tag: null | { technology, uid } }` (explicit read-only reader check and tag scan)

The backend should return a useful `error` or `message` string for non-2xx responses. Profile IDs must be URL-safe after encoding.
