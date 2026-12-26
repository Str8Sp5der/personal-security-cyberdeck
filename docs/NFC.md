# NFC reader bring-up

## First milestone

Bring up the PN532 as a local reader for tags the owner controls. The first working version should report reader availability, tag technology, UID, and readable NDEF records. It should not retain scans by default. Add a small NFC panel to the local control center after the reader works reliably from a command-line probe. Keep the reader loop out of the network controller's request path so a slow or absent tag cannot stall Wi-Fi controls.

Writing should be a later, deliberate action limited to blank/rewriteable tags owned by the user, with a preview and explicit confirmation. Card emulation and secure access-card behavior depend on the PN532 board, protocol, tag/card type, and reader; do not assume arbitrary credentials can be copied or emulated. Never experiment against school, building, payment, or other third-party credential systems.

## Identified board and first interface

The photos show a blue `HW-230` board, PN532 chip, two `I0`/`I1` interface switches, and a labeled 8-pin header. This board supports I2C, SPI, and HSU/UART. Start with SPI: the Adafruit Raspberry Pi guide recommends SPI, and the pins needed for it are labeled on the module. Set `I0 = L` and `I1 = H` (the SPI combination used by HW-230 style boards). Follow the tiny `L`/`H` silkscreen by each switch; do not infer switch direction from how the board is rotated in a photo.

The HW-230 product information gives a 3.3–5.5 V supply range and 3.3 V operating voltage. For this direct Pi connection, use the Pi's 3.3 V pin for module VCC, so the PN532 logic and Pi GPIO use the same 3.3 V level. Do not connect the module to a Pi 5 V pin for this setup.

The board's 8-pin labeled header has male pins, so female-to-female jumpers should fit the Pi's male GPIO header and this module header. The pin labels visible on the back include `VCC`, `GND`, `RST`, `IRQ`, `MISO`, `MOSI`, `SCK`, and `SS`.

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

For this board's SPI setup, connect the module's `SS` to Pi physical pin 24 / GPIO 8 (CE0). Leave `RST` and `IRQ` unconnected for the initial Adafruit SPI probe; they are optional in this driver's SPI constructor. Do not use the separate row/header for I2C or UART at the same time.

| HW-230 label | Pi 400 physical pin | Pi signal |
| --- | ---: | --- |
| VCC | 1 | 3V3 |
| GND | 6 | Ground |
| MOSI | 19 | GPIO 10 / MOSI0 |
| MISO | 21 | GPIO 9 / MISO0 |
| SCK | 23 | GPIO 11 / SCLK0 |
| SS | 24 | GPIO 8 / CE0 |

## Software plan

1. Power off the Pi, set `I0=L`, `I1=H`, and attach the six SPI wires from the table above.
2. Enable the Pi's SPI interface. The live Pi inspection found SPI disabled; no config has been changed yet.
3. Check whether the Pi OS offers a supported driver/library package. Prefer distro-managed packages where available; avoid installing arbitrary `sudo pip` packages into the system Python.
4. Make a small command-line detection/read probe and verify it with a known, user-owned NFC tag. Keep secrets and full tag contents out of logs.
5. Add a bounded, read-only NFC service/status layer and an authenticated dashboard panel. The UI should show disconnected/ready/tag-present states and a short-lived result; it should not expose a generic shell or raw arbitrary hardware commands.
6. Consider safe NDEF writing to a blank tag only after reading is stable. Treat card emulation as a separate capability review based on the observed module and supported card type.

## References

- [HW-230 board specifications](https://www.szhwmake.com/prod_view.aspx?FId=t3%3A74%3A3&Id=170&TypeId=74) — manufacturer listing identifies the supply range, 3.3 V operating voltage, and current.
- [Adafruit PN532 Python/CircuitPython guide](https://learn.adafruit.com/adafruit-pn532-rfid-nfc/python-circuitpython) — interface-specific setup and Raspberry Pi guidance.
- [Adafruit PN532 library API](https://docs.circuitpython.org/projects/pn532/en/latest/api.html) — SPI driver interface and optional reset pin.

## Current status

The owner photos identify this as the HW-230 board. A read-only SSH check found the Pi running Debian-based Raspberry Pi OS 64-bit and found SPI disabled. SPI has now been enabled with Raspberry Pi's `raspi-config` setting; the Pi has not yet rebooted, so `/dev/spidev0.0` is not available until after restart. `python3-spidev` is already installed and Debian's `libnfc-bin` is available; the first driver path will be selected after the physical link is in place. No PN532 wires have been attached yet.
