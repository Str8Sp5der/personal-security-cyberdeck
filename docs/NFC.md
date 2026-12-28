# NFC reader bring-up

## First milestone

Bring up the PN532 as a local reader for tags the owner controls. The first working version should report reader availability, tag technology, UID, and readable NDEF records. It should not retain scans by default. Add a small NFC panel to the local control center after the reader works reliably from a command-line probe. Keep the reader loop out of the network controller's request path so a slow or absent tag cannot stall Wi-Fi controls.

Writing should be a later, deliberate action limited to blank/rewriteable tags owned by the user, with a preview and explicit confirmation. Card emulation and secure access-card behavior depend on the PN532 board, protocol, tag/card type, and reader; do not assume arbitrary credentials can be copied or emulated. Never experiment against school, building, payment, or other third-party credential systems.

## Identified board and first interface

The photos and owner's pin reading identify the blue HW-230/ITEAD-style PN532 board. The small connector's labels, top to bottom when held in the orientation the owner described, are `SCK`, `MI`, `MO/SDA/TX`, `NSS/SCL/RX`, `IRQ` (the fifth marking was read as `RO`), `RST`, `GND`, and `5V`. The larger two-row GPIO connector is not used in the jumper-wire setup.

Use SPI. On the two selector switches, the SPI setting is `SET0=L`, `SET1=H`; use the printed labels on the module to identify which switch is which. The owner has set the left switch to L and right switch to H, matching the SPI position in the board's printed legend.

The module pin is explicitly labeled `5V`; connect it to the Pi's 5 V rail, not its 3V3 pin. The ITEAD-style module documentation identifies SPI signals as 3.3 V TTL, compatible with the Pi's 3.3 V GPIO. The row has male pins, so female-to-female jumpers fit. Do not use both the larger connector and the small breakout row at once.

Power the Pi down and disconnect its power before attaching or moving wires. Check each wire against pin numbers, not just board orientation. Connect ground first and check all connections before powering back up. Do not connect both interfaces at once.

## Raspberry Pi 400 header map

These are Raspberry Pi 40-pin header pins. The PN532 board's own printed labels decide which module pin to connect.

| Signal | Pi physical pin | BCM GPIO |
| --- | ---: | ---: |
| 3V3 | 1 | — |
| Ground | 6 (also 9, 14, 20, 25, 30, 34, 39) | — |
| I2C SDA | 3 | GPIO 2 / SDA1 |
| I2C SCL | 5 | GPIO 3 / SCL1 |
| SPI MOSI | 19 | GPIO 10 / MOSI0 |
| SPI MISO | 21 | GPIO 9 / MISO0 |
| SPI SCK | 23 | GPIO 11 / SCLK0 |
| SPI CE0 / CS | 24 | GPIO 8 / CE0 |

For this board's SPI setup, use the following pin labels from the small connector. `MI` means MISO; `MO` means MOSI; `NSS` is chip select (CE0) while in SPI mode. Leave IRQ and RST unconnected for the first probe.

| PN532 small-row label | Pi 400 physical pin | Pi signal |
| --- | ---: | --- |
| `SCK` | 23 | GPIO 11 / SCLK0 |
| `MI` | 21 | GPIO 9 / MISO0 |
| `MO/SDA/TX` | 19 | GPIO 10 / MOSI0 |
| `NSS/SCL/RX` | 24 | GPIO 8 / CE0 |
| `IRQ` (reported as `RO`) | Leave open | — |
| `RST` | Leave open | — |
| `GND` | 6 | Ground |
| `5V` | 2 or 4 | 5 V |

## Software plan

1. Power off the Pi, set `SET0=L`, `SET1=H`, and attach the six SPI wires from the table above.
2. Reboot the Pi so the already-enabled SPI interface becomes available.
3. Check whether the Pi OS offers a supported driver/library package. Prefer distro-managed packages where available; avoid installing arbitrary `sudo pip` packages into the system Python.
4. Make a small command-line detection/read probe and verify it with a known, user-owned NFC tag. Keep secrets and full tag contents out of logs.
5. Add a bounded, read-only NFC service/status layer and an authenticated dashboard panel. The UI should show disconnected/ready/tag-present states and a short-lived result; it should not expose a generic shell or raw arbitrary hardware commands.
6. Consider safe NDEF writing to a blank tag only after reading is stable. Treat card emulation as a separate capability review based on the observed module and supported card type.

## References

- [ITEAD-style PN532 module pin and selector legend](https://www.optimusdigital.ro/index.php?controller=attachment&id_attachment=561#page=2) — pin names and SPI selector combination matching the layout described by the owner.
- [Adafruit PN532 Python/CircuitPython guide](https://learn.adafruit.com/adafruit-pn532-rfid-nfc/python-circuitpython) — interface-specific setup and Raspberry Pi guidance.
- [Adafruit PN532 library API](https://docs.circuitpython.org/projects/pn532/en/latest/api.html) — SPI driver interface and optional reset pin.

## Current status

The owner wired the small header and powered the Pi. `nfc-scan-device -v` over SSH opened `pn532_spi:/dev/spidev0.0:500000` and identified `PN532 v1.6`; SPI device nodes are present and the boot kernel log showed no SPI/PN532 errors. Debian `libnfc-bin` is installed. While the owner held a Kirby Amiibo over the module, a direct `nfc-list -v` invocation under the service's `spi` group still reported zero passive targets. This libnfc version includes the technology name in its zero-target lines, so the dashboard parser initially treated the normal no-tag result as an error; the parser has been corrected and the service account now returns reader-ready/no-tag. The Amiibo's UID and tag contents were not read or stored. A separate terminal-only Type 4 NDEF emulation test presented the text `Cyberdeck NFC test`; the phone selected the NDEF application and read the test message. This confirms target emulation works on the connected PN532/antenna.

The control center now exposes the full NFC surface: scan, read (Type 2 dump or Type 4 NDEF file), write (one text record with an optional UID-prefix confirmation; NTAG21x/Type 2 only — libnfc 1.8.0 ships no Type 4 NDEF writer, so Type 4 targets are rejected with a 422), and Type 4 text-record emulation with a persistent listener process reconciled against `/var/lib/cyberdeck-control/nfc-emulation.json`. The dashboard NFC panel wires all six routes (`/api/nfc/reader`, `/read`, `/write`, `/emulate`, `/emulate/start`, `/emulate/stop`). A Pi-side live check against the deployed service verified: login, reader health, emulate state, emulate start (returned `running: true` with a PID), emulate stop (returned `running: false`), and a follow-up scan. One transient `nfc-scan-device` miss appeared immediately after stopping emulation (reader briefly reported disconnected, then recovered on the next call); it has not been reproduced. Remaining unverified: a real write/read round-trip (no owned plain tag yet — the only tag on hand is the Kirby Amiibo, which reports no targets) and exact Amiibo emulation (blocked by PN532 target mode exposing only a short UID, since NTAG215 uses a 7-byte UID).
