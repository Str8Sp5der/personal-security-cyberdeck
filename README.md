# Personal Security Cyberdeck

A staged, documented build of a Raspberry Pi 400 based portable security lab. The Pi hosts a private Wi-Fi network, shares authorized uplinks when available, and provides a lightweight local control center. NFC experiments, authorized Wi-Fi diagnostics, and an Android companion are planned extensions.

## For contributors and agents

Read [`AGENTS.md`](AGENTS.md) first for change and safety expectations, then [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the current service and API design. The [build journal](docs/BUILD_JOURNAL.md) is the project record for verified state, decisions, issues, learning, and AI use.

## Hardware and current state

- Raspberry Pi 400, Raspberry Pi OS 64-bit, NetworkManager
- Netgear Nighthawk A7000 USB Wi-Fi adapter (`rtw88_8814au` detected)
- Private AP: `CyberdeckLab` on `wlan1`, `10.42.0.1/24`
- Built-in `wlan0` is the uplink interface
- Local control center: `http://10.42.0.1:8080`
- Control center runs as a constrained, unprivileged Linux service account

## Repository layout

- `server.py` — small Python standard-library HTTP/API service
- `ui/` — dependency-free browser interface
- `deploy/` — systemd unit and narrowly scoped Polkit rule
- `docs/ARCHITECTURE.md` — runtime, API, and deployment assumptions
- `docs/PI_ACCESS.md` — authorized local SSH access and trust boundaries
- `docs/NFC.md` — PN532 identification, wiring map, and staged software plan
- `docs/HANDOFF.md` — current state and next-agent starting point
- `docs/BUILD_JOURNAL.md` — build log and issue tracker

## Security and scope

Only use saved Wi-Fi profiles for networks you are authorized to access. Wi-Fi testing and NFC experiments are for equipment and tags you own or have explicit permission to test. The first uplink manager supports open and WPA-Personal networks; WPA-Enterprise and captive portal handling remain future work.

Do not commit credentials, private keys, device-specific configuration, or password hashes. A local credential file may be needed when deploying; `.gitignore` excludes it. Keep secrets in the Pi's protected `/etc/cyberdeck-control/` configuration.

## Development

The controller targets the Raspberry Pi OS system Python and its installed `python3-dbus` binding. The service runs on the AP address only. The unit file and Polkit policy are in `deploy/`; deployment and rollback notes will be expanded as the setup stabilizes. The PN532 read-only dashboard feature uses Debian's `libnfc-bin` and the enabled SPI0 interface.

No external Python packages or frontend build chain are required by the current implementation.

## Roadmap

1. Validate client DHCP, DNS, and internet access from a phone/Retroid.
2. Improve uplink onboarding and report unsupported WPA-Enterprise networks clearly.
3. Add operational checks and safer AP change rollback.
4. Bring up PN532 on a supported interface and document safe read/write experiments.
5. Add authorized Wi-Fi diagnostics as separate, resource-aware functions.
6. Explore an Android companion and explicit Retroid compute jobs if a useful workload emerges.
7. Design the enclosure, strain relief for the A7000, and portable power after measuring real load.
