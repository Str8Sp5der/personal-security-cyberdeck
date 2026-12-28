#!/usr/bin/python3
"""Small, local-only NetworkManager control service for the cyberdeck."""

from __future__ import annotations

import base64
import dbus
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import signal
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse


LOG = logging.getLogger("cyberdeck-control")
CONFIG_FILE = Path(os.environ.get("CYBERDECK_CONFIG", "/etc/cyberdeck-control/credentials.json"))
STATE_FILE = Path(os.environ.get("CYBERDECK_STATE", "/var/lib/cyberdeck-control/state.json"))
UI_DIR = Path(os.environ.get("CYBERDECK_UI", "/opt/cyberdeck-control/ui"))
DESKTOP_DIR = Path(os.environ.get("CYBERDECK_DESKTOP", "/opt/cyberdeck-control/desktop"))
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
WS_MAX_FRAME = 1 << 20  # RFB framebuffer frames can exceed the API body cap.
WS_PROXY_TIMEOUT = 300.0  # Close a proxied VNC stream with no traffic.
DESKTOP_UNIT = os.environ.get("CYBERDECK_DESKTOP_UNIT", "wayvnc.service")
DESKTOP_IDLE_SECONDS = float(os.environ.get("CYBERDECK_DESKTOP_IDLE_SECONDS", "60"))
DESKTOP_START_TIMEOUT = 30.0  # seconds to wait for wayvnc's listener to come up
BIND = os.environ.get("CYBERDECK_BIND", "10.42.0.1")
PORT = int(os.environ.get("CYBERDECK_PORT", "8080"))
SESSION_SECONDS = 12 * 60 * 60
MAX_BODY = 8192
NFC_MAX_BODY = 4096  # NFC write payloads cap each record at NFC_MAX_PAYLOAD.
WLAN_UPLINK = "wlan0"
WLAN_AP = "wlan1"
AP_PROFILE = "cyberdeck-ap"
COOKIE_NAME = "cyberdeck_session"
NFC_DEVICE_ENV = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
                  "LIBNFC_DEVICE": "pn532_spi:/dev/spidev0.0:500000"}
NFC_DATA_DIR = Path("/var/lib/cyberdeck-control/nfc")
NFC_EMULATION_STATE = Path("/var/lib/cyberdeck-control/nfc-emulation.json")
NFC_T4_TLV = b"\xE1\x10\x13"  # Type 4 tag: NDEF File Control (ro, 19 bytes) + NDEF file (271 max)
NFC_MAX_RECORDS = 4
NFC_MAX_PAYLOAD = 2048
NFC_READ_TIMEOUT = 15.0
NFC_WRITE_TIMEOUT = 20.0
# NTAG215 layout (libnfc 1.8.0 utils/nfc-mfultralight.c): a full MFD dump is
# 135 pages x 4 bytes = 540 bytes. Pages 0-1 are UID/BCC, page 2 is internal
# lock bytes, page 3 (bytes 12-15) is the capability container, pages 4..131
# (bytes 16..527) are the 504 user bytes that hold the Type 2 NDEF file
# (TLV + message + null terminator), and pages 132-134 (bytes 528..539) are
# the config/auth pages. nfc-mfultralight w skips pages 0-3 by default, so the
# dump can be written back without touching those regions.
NTAG215_MFD_SIZE = 540
NTAG215_DATA_START = 16   # page 4: NDEF file TLV begins here
NTAG215_DATA_SIZE = 504   # pages 4..131 user data
NTAG215_DATA_END = NTAG215_DATA_START + NTAG215_DATA_SIZE  # exclusive
NTAG215_SINGLE_LEN_MAX = 253  # 1-byte TLV length; beyond this needs an extended TLV

sessions: dict[str, float] = {}
login_failures: dict[str, tuple[int, float]] = {}
state_lock = threading.RLock()
nm_lock = threading.RLock()
nfc_lock = threading.RLock()  # Reentrant: nfc_read() holds it while calling nfc_scan().
nfc_emulate_lock = threading.RLock()  # Reentrant: start/stop call nfc_emulate_status().
nfc_emulate_proc: subprocess.Popen | None = None


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        self.message = message


def run(args: list[str], timeout: float = 10.0) -> str:
    """Run a fixed-argument local command. Never log command arguments."""
    try:
        result = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
            env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"},
        )
    except subprocess.TimeoutExpired as exc:
        raise ApiError(504, "The network manager took too long to respond.") from exc
    if result.returncode != 0:
        # nmcli errors may echo SSIDs or other submitted text. Do not expose them.
        raise ApiError(503, "NetworkManager could not complete that action.")
    return result.stdout.strip()


def _ndef_hex(value: str) -> bytes:
    """Parse a hex-payload field: spaces/underscores allowed, even length required."""
    cleaned = value.replace(" ", "").replace("_", "")
    if len(cleaned) % 2 or len(cleaned) > 4096:
        raise ValueError("bad length")
    try:
        return bytes.fromhex(cleaned)
    except ValueError as exc:
        raise ValueError("bad hex") from exc


def _ndef_type4_payload(file_hex: str) -> bytes:
    """Return the NDEF message from a Type 4 tag's NDEF-file hex dump.

    Kept for the documented Type 4 limitation note and offline tooling; the
    live read/write paths use the Type 2 MFD dump flow instead.
    """
    try:
        data = _ndef_hex(file_hex)
    except ValueError as exc:
        raise ApiError(400, "NDEF file data must be valid hex.") from exc
    if len(data) < 2 or data[0] & 0x3F != 0x03:
        raise ApiError(400, "NDEF file data must be a Type 4 NDEF file (03 length TLV).")
    length = data[1]
    if length != 0xFE:
        if 2 + length > len(data):
            raise ApiError(400, "NDEF file data is shorter than its declared length.")
        return data[2:2 + length]
    end = data.find(b"\xFE", 2)  # 0xFE also terminates the optional 0x04 TLV chain.
    if end < 0:
        raise ApiError(400, "NDEF file data is missing its terminating TLV.")
    return data[2:end]


def _ndef_from_dump(dump_hex: str) -> dict | None:
    """Parse a full 540-byte MFD dump into {"type","capacity_bytes","records"}.

    The NDEF file starts at page 4 (byte 16): TLV (0x03 <len>) + NDEF message.
    Raises ValueError for unrecognized dumps; ApiError when the NDEF message
    itself is malformed. Returns None when no NDEF data is present.
    """
    try:
        dump = _ndef_hex(dump_hex)
    except ValueError as exc:
        raise ApiError(400, "Tag dump must be valid hex.") from exc
    if len(dump) < NTAG215_DATA_START + 2:
        raise ValueError("dump too short to contain an NDEF file")
    ndef_start = NTAG215_DATA_START
    if dump[ndef_start] != 0x03:
        return None  # Page 4 does not start a Type 2 NDEF TLV.
    length = dump[ndef_start + 1]
    if length == 0xFF:
        # Extended TLV: two-byte little-endian length after the 0xFF marker.
        if len(dump) < ndef_start + 4:
            raise ValueError("truncated extended TLV")
        length = int.from_bytes(dump[ndef_start + 2:ndef_start + 4], "little")
        ndef_start += 4
    ndef_len = 2 if length == 0xFF else length + 2
    ndef_file = dump[ndef_start:ndef_start + ndef_len]
    if len(ndef_file) < ndef_len:
        raise ValueError("NDEF file TLV runs past the tag data")
    message = ndef_file[2:]
    capacity = NTAG215_DATA_SIZE
    records: list[dict] = []
    pos = 0
    while pos < len(message):
        if message[pos] == 0x00:  # Null terminator.
            break
        header = message[pos]
        if pos + 2 > len(message) or (header & 0x3F) != 1 or (header & 0x1F) != 0x10:
            raise ValueError("malformed NDEF record")
        short_ndef_message = bool(header & 0x10)
        type_length = message[pos + 1]
        payload_length = message[pos + 2] if short_ndef_message else int.from_bytes(message[pos + 2:pos + 4], "big")
        if payload_length > NFC_MAX_PAYLOAD:
            raise ApiError(413, "NDEF record payload is larger than the supported 2048-byte maximum.")
        start = pos + 3 if short_ndef_message else pos + 4
        if start + type_length + payload_length > len(message):
            raise ValueError("NDEF record runs past the tag data")
        rtype = message[start:start + type_length]
        payload = message[start + type_length:start + type_length + payload_length]
        record: dict = {
            "tnf": header & 0x07,
            "type": rtype.hex().upper() or "00",
            "payload_hex": payload.hex().upper(),
        }
        if rtype == b"T" and payload[:1] == b"\x00":
            try:
                record["payload_utf8"] = payload[1:].decode("utf-8")
            except UnicodeDecodeError:
                pass
        elif rtype == b"URI" and payload[:1] == b"\x00":
            prefix = (b"http://www.", b"https://www.", b"http://", b"https://",
                      b"tel:", b"mailto:", b"ftp://ftp.", b"ftp://", b"urn:nfc:")
            record["uri"] = prefix[min(payload[1], len(prefix) - 1)].decode("ascii") + payload[2:].decode("latin-1", "replace")
        records.append(record)
        pos = start + type_length + payload_length
    if len(records) > NFC_MAX_RECORDS:
        raise ApiError(413, "Tag holds more NDEF records than the supported maximum of 4.")
    ndef = {"type": "type2", "capacity_bytes": capacity, "records": records}
    return ndef if records else None


def _ndef_encode_record(rtype: bytes, tnf: int, payload: bytes, mb_me: bool) -> bytes:
    """Encode one NDEF message record with SR chosen by payload length."""
    if len(payload) < 256:
        flags = 0x10  # Short record: 1-byte payload length.
        payload_bytes = bytes([len(payload)])
    else:
        flags = 0x00
        payload_bytes = len(payload).to_bytes(2, "big")
    return bytes([0x80 if mb_me else 0x00, len(rtype), tnf | flags]) + rtype + payload_bytes + payload


def _ndef_encode_text(text: str) -> bytes:
    """Encode one English UTF-8 text record (status byte 0x00 + text)."""
    payload = text.encode("utf-8")
    if len(payload) > NFC_MAX_PAYLOAD:
        raise ApiError(413, f"Text payload exceeds the {NFC_MAX_PAYLOAD}-byte maximum.")
    return _ndef_encode_record(b"T", 0x01, b"\x00" + payload, mb_me=True)


def _ndef_from_records(records: list[dict]) -> bytes:
    """Build a Type 2/Type 4 NDEF message from {tnf,type,payload_hex} records."""
    if not isinstance(records, list) or not records:
        raise ApiError(400, "Provide one to 4 NDEF records with tnf, type, and payload_hex.")
    if len(records) > NFC_MAX_RECORDS:
        raise ApiError(400, f"At most {NFC_MAX_RECORDS} NDEF records are supported.")
    message = b""
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ApiError(400, "Each NDEF record must be an object.")
        tnf = record.get("tnf")
        rtype = record.get("type")
        payload_hex = record.get("payload_hex")
        if not isinstance(tnf, int) or isinstance(tnf, bool) or not 0 <= tnf <= 7:
            raise ApiError(400, "NDEF record tnf must be an integer from 0 to 7.")
        if not isinstance(rtype, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2})*", rtype):
            raise ApiError(400, "NDEF record type must be a hex string (empty for well-known records).")
        if not isinstance(payload_hex, str):
            raise ApiError(400, "NDEF record payload_hex must be a hex string.")
        try:
            payload = _ndef_hex(payload_hex)
        except ValueError as exc:
            raise ApiError(400, f"NDEF record {index + 1} has an invalid payload_hex.") from exc
        if len(payload) > NFC_MAX_PAYLOAD:
            raise ApiError(413, f"NDEF record {index + 1} exceeds the {NFC_MAX_PAYLOAD}-byte payload maximum.")
        try:
            rtype_bytes = bytes.fromhex(rtype)
        except ValueError as exc:
            raise ApiError(400, f"NDEF record {index + 1} has an invalid type.") from exc
        message += _ndef_encode_record(rtype_bytes, tnf, payload, mb_me=index == 0)
    return message


def _ndef_write_file(ndef: bytes) -> Path:
    """Stage a 0600 NDEF file under the NFC data directory; caller deletes it."""
    return _ndef_stage_file(ndef, "ndef", ".bin")


def _ndef_stage_mfd(memory: bytes) -> Path:
    """Stage a full 540-byte MFD image for nfc-mfultralight w; caller deletes it."""
    return _ndef_stage_file(memory, "mfd", ".mfd")


def _ndef_stage_file(data: bytes, prefix: str, suffix: str) -> Path:
    """Write data to a 0600 staging file under the NFC data directory."""
    try:
        NFC_DATA_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(NFC_DATA_DIR, 0o700)
    except OSError as exc:
        raise ApiError(500, "The NFC data directory could not be prepared.") from exc
    path = NFC_DATA_DIR / f"{prefix}-{secrets.token_hex(6)}{suffix}"
    path.write_bytes(data)
    os.chmod(path, 0o600)
    return path


def _nfc_tool(args: list[str], timeout: float, action: str) -> str:
    """Run one fixed-argument libnfc tool. Only the action name is logged."""
    LOG.info("nfc %s", action)
    try:
        result = subprocess.run(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, timeout=timeout, check=False,
            env=NFC_DEVICE_ENV,
        )
    except subprocess.TimeoutExpired as exc:
        raise ApiError(504, "The NFC reader took too long to respond. Try again with one tag close to the antenna.") from exc
    except OSError as exc:
        LOG.warning("NFC %s failed to launch (%s)", action, type(exc).__name__)
        raise ApiError(503, "The NFC tool could not be launched.") from exc
    if result.returncode != 0:
        LOG.warning("NFC %s exited with status %d", action, result.returncode)
        raise ApiError(
            503,
            "The NFC operation could not be completed. Keep one owned tag steady near the antenna and try again.",
        )
    return f"{result.stdout}\n{result.stderr}"


def _nfc_type2_tag_dump() -> str:
    """Read a Type 2 tag and return the full NTAG215 MFD memory dump as hex.

    Uses nfc-mfultralight r, which writes the complete 135-page MFD image
    (540 bytes) to a file; libnfc 1.8.0's nfc-list has no dump option. The
    password/pack bytes nfc-mfultralight copies into the dump are zeroed so a
    later write does not try to re-write the auth pages.
    """
    path = NFC_DATA_DIR / f"mfd-{secrets.token_hex(6)}.mfd"
    try:
        NFC_DATA_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(NFC_DATA_DIR, 0o700)
    except OSError as exc:
        raise ApiError(500, "The NFC data directory could not be prepared.") from exc
    try:
        _nfc_tool(["nfc-mfultralight", "r", str(path)], NFC_READ_TIMEOUT, "read tag dump")
        try:
            dump = path.read_bytes().hex()
        except OSError as exc:
            raise ApiError(503, "The reader did not return a complete Type 2 tag dump. Move a single NDEF tag close to the antenna and retry.") from exc
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
    if len(dump) < NTAG215_MFD_SIZE * 2:
        raise ApiError(
            503,
            "The reader did not return a complete Type 2 tag dump. Move a single NDEF tag close to the antenna and retry.",
        )
    return dump[: NTAG215_MFD_SIZE * 2]  # Truncate any trailing tool output bytes.


# _ndef_type4_payload() is kept above: Type 4 tags expose an NDEF file, but
# libnfc 1.8.0 ships no reader for it (nfc-read-forum-tag3 is Type 3/Felica
# only), so reading and writing Type 4 NDEF content is a documented
# limitation (see docs/NFC.md).


def nfc_scan() -> dict:
    """Perform one bounded, read-only scan with the locally attached PN532."""
    with nfc_lock:
        chip = _nfc_reader_chip()
        try:
            # nfc-list may re-scan for up to ~2.5 s before reporting its result.
            scan = subprocess.run(
                ["nfc-list", "-v"], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                timeout=5.0, check=False, env=NFC_DEVICE_ENV,
            )
        except subprocess.TimeoutExpired as exc:
            raise ApiError(504, "The NFC scan timed out. Try again with one tag close to the reader.") from exc
        scan_text = f"{scan.stdout}\n{scan.stderr}"
        target_counts = re.findall(
            r"^\s*(\d+)\s+.*?passive target\(s\) found\b",
            scan_text,
            re.IGNORECASE | re.MULTILINE,
        )
        no_targets = re.search(r"\b(?:0 target(?:s)? found|no target found)\b", scan_text, re.IGNORECASE)
        if scan.returncode == 0 and (no_targets or (target_counts and all(count == "0" for count in target_counts))):
            return {"reader": {"connected": True, "chip": chip}, "tag": None, "ndef": None}
        uid_match = re.search(
            r"UID(?:\s*\([^)]*\))?:\s*((?:[0-9a-fA-F]{2}[ :.-]*){4,10})",
            scan_text,
        )
        if scan.returncode != 0 or not uid_match:
            raise ApiError(503, "The NFC reader responded, but the tag scan could not be completed.")
        uid = " ".join(re.findall(r"[0-9a-fA-F]{2}", uid_match.group(1))).upper()
        technology = "ISO/IEC 14443A" if "14443A" in scan_text else "NFC tag"
        ndef = None
        if "14443A" in scan_text:
            try:
                ndef = _ndef_from_dump(_nfc_type2_tag_dump())
            except ApiError:
                ndef = None
            except Exception as exc:
                LOG.warning("NDEF scan parse failed (%s)", type(exc).__name__)
                ndef = None
        return {"reader": {"connected": True, "chip": chip}, "tag": {"technology": technology, "uid": uid}, "ndef": ndef}


def _nfc_reader_chip() -> str:
    """Return the PN532 chip model, or raise ApiError when the reader is absent."""
    try:
        reader = subprocess.run(
            ["nfc-scan-device", "-v"], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            timeout=5.0, check=False, env=NFC_DEVICE_ENV,
        )
    except subprocess.TimeoutExpired as exc:
        raise ApiError(504, "The NFC reader did not respond in time.") from exc
    reader_text = f"{reader.stdout}\n{reader.stderr}"
    chip_match = re.search(r"^chip:\s*(.+?)\s*$", reader_text, re.MULTILINE)
    if reader.returncode != 0 or not chip_match:
        raise ApiError(503, "The NFC reader is not responding. Check its power, SPI mode, and wiring.")
    return chip_match.group(1)


def nfc_reader_health() -> dict:
    """Reader health only: no tag polling, no tag data collected."""
    with nfc_lock:
        try:
            return {"connected": True, "chip": _nfc_reader_chip()}
        except ApiError:
            return {"connected": False, "chip": None}


def nfc_read() -> dict:
    """Bounded read of the tag in front of the reader; NDEF records plus raw dump.

    Type 2 (NTAG21x) tags are read via their full MFD dump. Type 4 tags
    expose an NDEF file too, but libnfc 1.8.0 ships no tool that reads one
    (nfc-read-forum-tag3 is Type 3/Felica only), so the dump is returned with
    ndef=None and the limitation is documented in docs/NFC.md.
    """
    with nfc_lock:
        nfc_scan()  # Raises ApiError when the reader is absent or the tag cannot be found.
        dump = None
        try:
            dump = _nfc_type2_tag_dump()
        except ApiError:
            pass  # Not a Type 2 tag; dump stays None for the Type 4 note below.
        try:
            if dump is not None:
                ndef = _ndef_from_dump(dump)
                return {"tag": {"readable": True, "target": "type2"},
                        "ndef": ndef, "dump_hex": dump}
            return {"tag": {"readable": True, "target": "type4"},
                    "ndef": None, "dump_hex": None,
                    "note": "Type 4 tag detected; reading Type 4 NDEF files is a "
                            "documented limitation (see docs/NFC.md)."}
        except ApiError as exc:
            if exc.status == 503:
                raise ApiError(503, "The tag could not be read. Keep one owned tag steady near the antenna and try again.") from exc
            raise
        except Exception as exc:
            LOG.warning("NFC read parse failed (%s)", type(exc).__name__)
            raise ApiError(503, "The tag was read but its contents could not be parsed.") from exc


def _ndef_type4_records(ndef_hex: str) -> list[dict]:
    """Parse a Type 4 NDEF file's message bytes into the same record shape as _ndef_from_dump.

    Type 4 read is currently a documented limitation: libnfc 1.8.0 ships no
    tool that dumps a Type 4 tag's NDEF file (nfc-read-forum-tag3 is
    Type 3/Felica only), so this is kept for offline tooling.
    """
    try:
        message = _ndef_type4_payload(ndef_hex)
    except ApiError as exc:
        raise ApiError(503, "The Type 4 NDEF file could not be read. Move the tag closer and try again.") from exc
    records: list[dict] = []
    pos = 0
    while pos < len(message):
        header = message[pos]
        if pos + 3 > len(message):
            raise ValueError("malformed NDEF message")
        type_length = message[pos + 1]
        payload_length = message[pos + 2] if header & 0x10 else int.from_bytes(message[pos + 2:pos + 4], "big")
        start = pos + 3 if header & 0x10 else pos + 4
        if start + type_length + payload_length > len(message):
            raise ValueError("NDEF record runs past the message")
        rtype = message[start:start + type_length]
        payload = message[start + type_length:start + type_length + payload_length]
        if payload_length > NFC_MAX_PAYLOAD:
            raise ApiError(413, "NDEF record payload is larger than the supported 2048-byte maximum.")
        record: dict = {
            "tnf": header & 0x07,
            "type": rtype.hex().upper() or "00",
            "payload_hex": payload.hex().upper(),
        }
        if rtype == b"T" and payload[:1] == b"\x00":
            try:
                record["payload_utf8"] = payload[1:].decode("utf-8")
            except UnicodeDecodeError:
                pass
        elif rtype == b"URI" and payload[:1] == b"\x00":
            prefix = (b"http://www.", b"https://www.", b"http://", b"https://",
                      b"tel:", b"mailto:", b"ftp://ftp.", b"ftp://", b"urn:nfc:")
            record["uri"] = prefix[min(payload[1], len(prefix) - 1)].decode("ascii") + payload[2:].decode("latin-1", "replace")
        records.append(record)
        pos = start + type_length + payload_length
    if len(records) > NFC_MAX_RECORDS:
        raise ApiError(413, "Tag holds more NDEF records than the supported maximum of 4.")
    return records


def _nfc_scan_uid() -> str:
    """Return the present tag's UID as uppercase space-separated hex pairs."""
    scan = _nfc_tool(["nfc-list", "-v"], 8.0, "scan uid")
    if not re.search(r"\b(?:1|2|[3-9])\d*\s.*?passive target\(s\) found\b", scan, re.IGNORECASE) and \
       not re.search(r"UID(?:\s*\([^)]*\))?:\s*(?:[0-9a-fA-F]{2}[ :.-]*){4,10}", scan):
        raise ApiError(503, "No tag was detected. Place an owned tag near the antenna and try again.")
    uid_match = re.search(r"UID(?:\s*\([^)]*\))?:\s*((?:[0-9a-fA-F]{2}[ :.-]*){4,10})", scan)
    if not uid_match:
        raise ApiError(503, "The tag was detected but its UID could not be read.")
    return " ".join(re.findall(r"[0-9a-fA-F]{2}", uid_match.group(1))).upper()


def _ndef_dump_uid(dump_hex: str) -> str:
    """UID as space-separated pairs from the first 7 bytes of a full tag dump."""
    try:
        dump = _ndef_hex(dump_hex)
    except ValueError:
        return ""
    return " ".join(f"{byte:02X}" for byte in dump[:7])


def nfc_write(payload: dict) -> dict:
    """Write one NDEF text record to the present tag.

    Target is NTAG21x/Type 2 (135-page MFD dump, memory lock) with an optional
    uid_prefix ownership guard. Type 4 targets are rejected: libnfc 1.8.0 has
    no Type 4 writer (nfc-list takes no -w option).
    """
    if payload.get("confirm") is not True:
        raise ApiError(400, "Confirm that the tag is owned by you and safe to overwrite.")
    text = payload.get("text")
    if not isinstance(text, str) or not text or len(text.encode("utf-8")) > NFC_MAX_PAYLOAD:
        raise ApiError(400, "Write text must be 1–2048 UTF-8 bytes.")
    try:
        message = _ndef_encode_text(text)
    except UnicodeEncodeError as exc:
        raise ApiError(400, "Write text must be valid UTF-8.") from exc
    with nfc_lock:
        uid = _nfc_scan_uid()
        prefix = payload.get("uid_prefix")
        wanted: list[int] = []
        if prefix is not None:
            if not isinstance(prefix, str) or not re.fullmatch(r"(?:[0-9a-fA-F]{2}[:\- ]?)+", prefix.strip()):
                raise ApiError(400, "UID prefix must be a hex byte string such as 04:A3.")
            wanted = [int(byte, 16) for byte in re.findall(r"[0-9a-fA-F]{2}", prefix)]
            present = [int(byte, 16) for byte in uid.split()]
            if len(wanted) > len(present) or present[:len(wanted)] != wanted:
                raise ApiError(409, "Presented tag UID does not start with the required prefix.")
        try:
            dump_hex = _nfc_type2_tag_dump()
        except ApiError:
            dump_hex = None
        path: Path | None = None
        try:
            if dump_hex is None:
                raise ApiError(503, "The tag does not look like a Type 2 (NTAG21x) tag; only "
                                     "Type 2 write is supported (see docs/NFC.md).")
            if prefix is not None:
                guard_uid = _ndef_dump_uid(dump_hex)
                if guard_uid and not guard_uid.startswith(" ".join(f"{byte:02X}" for byte in wanted)):
                    raise ApiError(409, "Tag UID does not match the required prefix.")
            ndef_len = len(message)
            if 2 + ndef_len > NTAG215_SINGLE_LEN_MAX:
                raise ApiError(413, "NDEF message is larger than the Type 2 tag's 253-byte single-length limit.")
            # NTAG21x layout: pages 0-1 UID/BCC, page 2 internal lock, page 3
            # (bytes 12-15) capability container, pages 4..131 (bytes 16..527)
            # user data holding the Type 2 NDEF file, pages 132-134 (bytes
            # 528-539) config/auth. Rebuild the NDEF file at byte 16 (TLV +
            # message, null-terminated), zero-fill the rest of the data area,
            # and zero the PWD/PACK bytes nfc-mfultralight copies into the
            # dump so the write does not re-write the auth pages.
            memory = bytearray(bytes.fromhex(dump_hex))
            memory[16:24] = bytes([0x03, 2 + ndef_len, 0x00, NTAG215_DATA_SIZE]) + b"\x00" * 4  # NDEF file header.
            memory[24:24 + ndef_len] = message
            memory[24 + ndef_len:NTAG215_DATA_END] = b"\x00" * (NTAG215_DATA_SIZE - ndef_len)  # Null-terminate the file.
            memory[532:NTAG215_MFD_SIZE] = b"\x00" * 8  # Zero PWD/PACK; no auth re-write.
            path = _ndef_stage_mfd(bytes(memory))
            _nfc_tool(["nfc-mfultralight", "w", str(path)], NFC_WRITE_TIMEOUT, "write tag")
            return {"tag": {"uid": uid, "target": "type2"}, "bytes_written": ndef_len}
        except ApiError:
            raise
        except Exception as exc:
            LOG.warning("NFC write failed (%s)", type(exc).__name__)
            raise ApiError(503, "The tag write could not be completed.") from exc
        finally:
            if path is not None:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass


def _nfc_emulate_state() -> dict | None:
    """Load the persisted emulation state; None when absent or unreadable."""
    try:
        state = json.loads(NFC_EMULATION_STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return state if isinstance(state, dict) and isinstance(state.get("pid"), int) else None


def _nfc_emulate_save(state: dict | None):
    """Persist (or clear) the emulation state file."""
    if state is None:
        try:
            NFC_EMULATION_STATE.unlink(missing_ok=True)
        except OSError:
            pass
        return
    try:
        NFC_EMULATION_STATE.parent.mkdir(parents=True, exist_ok=True)
        NFC_EMULATION_STATE.write_text(json.dumps(state), encoding="utf-8")
        os.chmod(NFC_EMULATION_STATE, 0o600)
    except OSError as exc:
        LOG.warning("NFC emulation state save failed (%s)", type(exc).__name__)


def _nfc_emulate_stopped(pid: int) -> bool:
    """True when the PID is not running or is no longer our emulation process."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False  # Alive but owned by another user.
    except OSError:
        return True
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().decode("utf-8", "replace")
    except OSError:
        return True
    return "nfc-emulate-forum-tag4" not in cmdline


def nfc_emulate_status() -> dict:
    """Current emulation state; reconciles the persisted PID with the live process."""
    with nfc_emulate_lock:
        state = _nfc_emulate_state()
        proc = nfc_emulate_proc
        running = bool(proc and proc.poll() is None)
        if state and not running and not _nfc_emulate_stopped(state["pid"]):
            running = True
        if not running and state is not None:
            _nfc_emulate_save(None)
            state = None
        if running:
            return {"running": True, "name": (state or {}).get("name"), "pid": (state or {}).get("pid"),
                    "started_at": (state or {}).get("started_at")}
        return {"running": False}


def nfc_emulate_start(payload: dict) -> dict:
    """Start a persistent Type 4 NDEF emulation of one text record."""
    name = payload.get("name")
    text = payload.get("text")
    if not isinstance(name, str) or not name.strip() or len(name) > 64:
        raise ApiError(400, "Emulation name must be 1–64 characters.")
    if not isinstance(text, str) or not text or len(text.encode("utf-8")) > NFC_MAX_PAYLOAD:
        raise ApiError(400, "Emulation text must be 1–2048 UTF-8 bytes.")
    try:
        message = _ndef_encode_text(text)
    except UnicodeEncodeError as exc:
        raise ApiError(400, "Emulation text must be valid UTF-8.") from exc
    with nfc_emulate_lock:
        current = nfc_emulate_status()
        if current["running"]:
            raise ApiError(409, "An emulation is already running. Stop it first.")
        ndef_file = NFC_T4_TLV + len(message).to_bytes(2, "big") + message
        path = _ndef_write_file(ndef_file)
        try:
            LOG.info("nfc emulate start")
            proc = subprocess.Popen(
                ["nfc-emulate-forum-tag4", str(path)],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=NFC_DEVICE_ENV,
            )
        except OSError as exc:
            path.unlink(missing_ok=True)
            LOG.warning("NFC emulate start failed (%s)", type(exc).__name__)
            raise ApiError(503, "The NFC emulation process could not be launched.") from exc
        global nfc_emulate_proc
        nfc_emulate_proc = proc
        state = {"pid": proc.pid, "name": name.strip(), "started_at": time.time(),
                 "infile": str(path)}
        _nfc_emulate_save(state)
        return {"running": True, "name": state["name"], "pid": proc.pid, "started_at": state["started_at"]}


def nfc_emulate_stop() -> dict:
    """Stop the running emulation: SIGINT, then SIGKILL after 2 s. Idempotent."""
    global nfc_emulate_proc
    with nfc_emulate_lock:
        state = _nfc_emulate_state()
        proc = nfc_emulate_proc
        target = None
        if proc is not None and proc.poll() is None:
            target = proc.pid
        elif state and not _nfc_emulate_stopped(state["pid"]):
            target = state["pid"]
        infile = (state or {}).get("infile")
        if target is None:
            # Nothing to signal; still clear any staged NDEF infile.
            if isinstance(infile, str):
                try:
                    Path(infile).unlink(missing_ok=True)
                except OSError:
                    pass
            nfc_emulate_proc = None
            _nfc_emulate_save(None)
            return {"running": False}
    # The emulate lock is released before the (potentially slow) signal/reap
    # sequence below: SIGINT + 2 s wait + SIGKILL + 1 s wait + wait(5) could
    # otherwise block a concurrent status/start for ~8 s.
    LOG.info("nfc emulate stop")
    try:
        os.kill(target, signal.SIGINT)
    except ProcessLookupError:
        pass
    except OSError as exc:
        LOG.warning("NFC emulate stop signal failed (%s)", type(exc).__name__)
    deadline = time.time() + 2.0
    while time.time() < deadline and not _nfc_emulate_stopped(target):
        time.sleep(0.05)
    if not _nfc_emulate_stopped(target):
        try:
            os.kill(target, signal.SIGKILL)
        except (ProcessLookupError, OSError):
            pass
        for _ in range(20):
            if _nfc_emulate_stopped(target):
                break
            time.sleep(0.05)
    if proc is not None:
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            pass
    with nfc_emulate_lock:
        nfc_emulate_proc = None
    # The emulated process has exited; remove the staged NDEF infile.
    if isinstance(infile, str):
        try:
            Path(infile).unlink(missing_ok=True)
        except OSError:
            pass
    _nfc_emulate_save(None)
    return {"running": False}


def nm_objects():
    bus = dbus.SystemBus()
    root = bus.get_object("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager")
    nm = dbus.Interface(root, "org.freedesktop.NetworkManager")
    settings_obj = bus.get_object("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager/Settings")
    settings = dbus.Interface(settings_obj, "org.freedesktop.NetworkManager.Settings")
    return bus, nm, settings


# --- Remote desktop (wayvnc reverse proxy) ---------------------------------
# The VNC server itself is wayvnc (native WebSocket mode, -w) running as the
# session owner on 127.0.0.1:5900. This service proxies the noVNC client page,
# its static assets, and the raw WebSocket stream through the control port so
# the whole desktop experience stays on one origin behind the same login.


def _desktop_stream() -> tuple[str, int]:
    """Return (host, port) of the local wayvnc WebSocket listener."""
    host = os.environ.get("CYBERDECK_DESKTOP_HOST", "127.0.0.1")
    port = int(os.environ.get("CYBERDECK_DESKTOP_PORT", "5900"))
    return host, port


# --- On-demand wayvnc lifecycle --------------------------------------------
# wayvnc is not always on: the control center starts it (via systemd D-Bus,
# authorized by the cyberdeck-control polkit rule) the first time the desktop
# page is requested or a client connects, and stops it again after a quiet
# period so the idle deck is not carrying a VNC server.

desktop_lock = threading.RLock()
desktop_refs = 0                 # live client streams bridged right now
desktop_last_use = 0.0           # monotonic timestamp of the last activity
desktop_watchdog: threading.Timer | None = None


def _desktop_unit_props() -> tuple[str, str]:
    """Return (LoadState, ActiveState) of the wayvnc unit via systemd D-Bus.

    Falls back to ("", "") when the bus cannot be reached (e.g. polkit or
    systemd unavailable), which callers treat as "unknown, not running".
    """
    try:
        bus = dbus.SystemBus()
        # systemd unit object paths escape "." as "_2e" (verified against
        # systemd's own ListUnits output: wayvnc.service ->
        # /org/freedesktop/systemd1/unit/wayvnc_2eservice).
        escaped = DESKTOP_UNIT.replace(".", "_2e")
        props = dbus.Interface(
            bus.get_object("org.freedesktop.systemd1", f"/org/freedesktop/systemd1/unit/{escaped}"),
            "org.freedesktop.DBus.Properties",
        )
        get = props.Get
        load = str(get("org.freedesktop.systemd1.Unit", "LoadState"))
        active = str(get("org.freedesktop.systemd1.Unit", "ActiveState"))
        return load, active
    except Exception:
        return "", ""


def _systemd_start_unit() -> None:
    bus = dbus.SystemBus()
    systemd = dbus.Interface(
        bus.get_object("org.freedesktop.systemd1", "/org/freedesktop/systemd1"),
        "org.freedesktop.systemd1.Manager",
    )
    systemd.StartUnit(DESKTOP_UNIT, "replace")


def _systemd_stop_unit() -> None:
    bus = dbus.SystemBus()
    systemd = dbus.Interface(
        bus.get_object("org.freedesktop.systemd1", "/org/freedesktop/systemd1"),
        "org.freedesktop.systemd1.Manager",
    )
    systemd.StopUnit(DESKTOP_UNIT, "replace")


def _desktop_listening(timeout: float = 0.5) -> bool:
    """True when wayvnc's TCP listener accepts a loopback connection."""
    host, port = _desktop_stream()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _desktop_warm(timeout: float = DESKTOP_START_TIMEOUT) -> None:
    """Block until wayvnc's listener answers or the wait budget runs out."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _desktop_listening():
            return
        time.sleep(0.2)


def desktop_start() -> bool:
    """Start wayvnc and wait for its listener. Returns True when ready.

    Fast path when the listener already answers (the service was started by
    something else, or is mid-start). Otherwise issues StartUnit over the
    system bus and waits for the listener. polkit must authorize the
    cyberdeck-control user for org.freedesktop.systemd1.manage-units on this
    unit, or the call raises AuthorizationFailed.
    """
    if _desktop_listening():
        return True
    try:
        _systemd_start_unit()
    except Exception as exc:  # dbus.exceptions.DBusException and friends
        LOG.warning("wayvnc StartUnit failed: %s", exc)
        return False
    _desktop_warm()
    ready = _desktop_listening()
    LOG.info("on-demand wayvnc start ready=%s", ready)
    # Arm the idle watchdog on the start attempt itself (not just on the
    # first stream frame): if the user never connects, wayvnc must still
    # stop after the idle grace. desktop_touch() is lock-free at entry, so
    # no deadlock with the tick, and a live stream's ref cancels/re-arms
    # the timer as usual.
    desktop_touch()
    return ready


def _desktop_stop() -> None:
    """Stop wayvnc when no client streams remain."""
    try:
        _systemd_stop_unit()
        LOG.info("on-demand wayvnc stopped after idle")
    except Exception as exc:
        LOG.warning("wayvnc StopUnit failed: %s", exc)


def _desktop_watchdog_tick() -> None:
    """Run on the watchdog timer: stop wayvnc when idle past the grace.

    Self-rearming: a tick that returns early (a live stream, or the idle
    grace not yet elapsed) schedules the next tick so the watchdog stays
    armed until a stop actually happens. threading.Timer is single-shot,
    so the old single-tick version died the moment its one fire landed
    during the grace window and wayvnc ran forever.
    """
    global desktop_watchdog
    with desktop_lock:
        desktop_watchdog = None
        if desktop_refs == 0 and time.monotonic() - desktop_last_use >= DESKTOP_IDLE_SECONDS:
            _desktop_stop()
            return
        # Not stoppable yet: keep watching. A stream frame or ref change
        # re-arms (or cancels) this timer through desktop_touch/desktop_ref.
        desktop_watchdog = threading.Timer(DESKTOP_IDLE_SECONDS, _desktop_watchdog_tick)
        desktop_watchdog.daemon = True
        desktop_watchdog.start()


def desktop_touch() -> None:
    """Record client activity and (re)arm the idle-stop watchdog."""
    global desktop_watchdog, desktop_last_use
    with desktop_lock:
        desktop_last_use = time.monotonic()
        if desktop_watchdog is None:
            desktop_watchdog = threading.Timer(DESKTOP_IDLE_SECONDS, _desktop_watchdog_tick)
            desktop_watchdog.daemon = True
            desktop_watchdog.start()


def desktop_ref() -> None:
    """Mark a client stream as live; cancels a pending idle stop."""
    global desktop_refs, desktop_watchdog
    with desktop_lock:
        desktop_refs += 1
        if desktop_watchdog is not None:
            desktop_watchdog.cancel()
            desktop_watchdog = None


def desktop_unref() -> None:
    """Mark a client stream as finished; (re)arm the idle-stop watchdog."""
    global desktop_refs
    with desktop_lock:
        desktop_refs = max(0, desktop_refs - 1)
    desktop_touch()


def desktop_force_stop() -> None:
    """Immediate stop: drop live-stream refs and cancel the watchdog first.

    Used by the manual /api/desktop/stop endpoint; a client that is still
    connected simply loses its stream and the next page load restarts wayvnc.
    """
    global desktop_refs, desktop_watchdog
    with desktop_lock:
        desktop_refs = 0
        if desktop_watchdog is not None:
            desktop_watchdog.cancel()
            desktop_watchdog = None
    _desktop_stop()


def _ws_accept(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + WS_GUID).encode("utf-8")).digest()).decode("ascii")


def _ws_frame(payload: bytes, opcode: int = 0x2, fin: bool = True) -> bytes:
    """Build one unmasked WebSocket frame (server-to-client direction)."""
    header = bytearray([(0x80 if fin else 0) | opcode])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length < (1 << 16):
        header.append(126)
        header += length.to_bytes(2, "big")
    else:
        header.append(127)
        header += length.to_bytes(8, "big")
    return bytes(header) + payload


def _read_exact(sock, size: int) -> bytes:
    chunks = []
    remaining = size
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise ApiError(502, "The desktop stream closed while reading.")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def _vnc_pump_downstream(websocket, upstream) -> None:
    """Re-emit wayvnc's upstream WebSocket frames for the browser.

    In --websocket mode wayvnc already writes unmasked WebSocket frames (its
    stream layer frames every send as a binary frame). The pump must preserve
    that framing: it parses each upstream frame header and rewrites the payload
    as a fresh unmasked frame for the browser, so RFB byte boundaries survive
    the hop. Raw re-framing would corrupt the stream whenever a frame header
    shares a TCP segment with its payload.
    """
    buf = bytearray()
    try:
        while True:
            while True:
                frame = _parse_upstream_frame(buf)
                if frame is None:
                    break
                header_len, opcode, payload = frame
                del buf[:header_len]
                if opcode in (0x1, 0x2) and payload:
                    websocket.sendall(_ws_frame(payload, opcode=0x2))
                elif opcode == 0x8:  # close
                    try:
                        websocket.sendall(_ws_frame(payload, opcode=0x8))
                    except OSError:
                        pass
                    return
            chunk = upstream.recv(65536)
            if not chunk:
                return
            buf += chunk
            if len(buf) > WS_MAX_FRAME:
                # A partial frame larger than the cap never completes; the
                # connection is wedged. Close it rather than growing the
                # buffer without bound (mirrors the client-side cap).
                LOG.warning("Upstream frame buffer exceeded %d bytes; closing", WS_MAX_FRAME)
                return
    except OSError:
        pass


def _parse_upstream_frame(buf) -> tuple[int, int, bytes] | None:
    """Pop one complete WebSocket frame off the head of a buffer.

    Returns (header_length, opcode, payload) or None when the buffer does not
    yet hold a full frame. Server frames are unmasked per RFC 6455.
    """
    if len(buf) < 2:
        return None
    opcode = buf[0] & 0x0F
    length = buf[1] & 0x7F
    offset = 2
    if length == 126:
        if len(buf) < offset + 2:
            return None
        length = int.from_bytes(buf[offset:offset + 2], "big")
        offset += 2
    elif length == 127:
        if len(buf) < offset + 8:
            return None
        length = int.from_bytes(buf[offset:offset + 8], "big")
        offset += 8
    if len(buf) < offset + length:
        return None
    return offset + length, opcode, bytes(buf[offset:offset + length])


def _vnc_handshake(websocket, upstream) -> None:
    """Perform wayvnc's WebSocket handshake on the client's behalf.

    In --websocket mode wayvnc expects the first request on the socket to be an
    HTTP upgrade (GET /), answers with 101, and only then starts the RFB
    greeting. noVNC performs that handshake itself when talking directly to
    wayvnc; here the browser already upgraded to the control server, so the
    bridge repeats it upstream. Any bytes that follow the 101 on the same
    segment are wayvnc's already-framed output and pass straight through.
    """
    key = base64.b64encode(os.urandom(16)).decode("ascii")
    request = (
        "GET / HTTP/1.1\r\n"
        "Host: 127.0.0.1\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        "\r\n"
    ).encode("ascii")
    upstream.sendall(request)
    # Read until the blank line that ends the 101 response headers.
    buf = bytearray()
    while b"\r\n\r\n" not in buf:
        chunk = upstream.recv(1024)
        if not chunk:
            raise ApiError(502, "The desktop stream closed during the handshake.")
        buf += chunk
    head, _, rest = bytes(buf).partition(b"\r\n\r\n")
    if b" 101" not in head.split(b"\r\n")[0]:
        raise ApiError(502, "The desktop stream rejected the WebSocket handshake.")
    if rest:
        # wayvnc's first framed bytes can arrive with the 101; pass them on.
        websocket.sendall(rest)


def _vnc_stream(websocket) -> None:
    """Bridge one WebSocket: read client frames, echo server frames back.

    Both directions speak RFC 6455. The browser's frames are already masked, so
    the bridge re-frames each client payload as one masked upstream frame for
    wayvnc's stream layer; wayvnc's unmasked frames are re-emitted by the
    downstream pump.
    """
    host, port = _desktop_stream()
    upstream = None
    # wayvnc may still be starting when the stream connects (the page request
    # just triggered StartUnit). Retry briefly before giving up.
    deadline = time.monotonic() + DESKTOP_START_TIMEOUT
    while upstream is None:
        try:
            upstream = socket.create_connection((host, port), timeout=5.0)
        except OSError:
            if time.monotonic() >= deadline:
                raise ApiError(502, "The Pi desktop stream is not running.")
            time.sleep(0.25)
    upstream.settimeout(WS_PROXY_TIMEOUT)
    websocket.settimeout(WS_PROXY_TIMEOUT)
    desktop_ref()
    try:
        _vnc_handshake(websocket, upstream)
        reader = threading.Thread(target=_vnc_pump_downstream, args=(websocket, upstream), daemon=True)
        reader.start()
        while True:
            head = _read_exact(websocket, 2)
            first, second = head[0], head[1]
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = int.from_bytes(_read_exact(websocket, 2), "big")
            elif length == 127:
                length = int.from_bytes(_read_exact(websocket, 8), "big")
            if length > WS_MAX_FRAME:
                raise ApiError(413, "The desktop frame was too large.")
            mask = _read_exact(websocket, 4) if masked else b""
            payload = _read_exact(websocket, length) if length else b""
            if masked:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:  # close
                try:
                    upstream.sendall(_ws_frame(payload, opcode=0x8))
                except OSError:
                    pass
                break
            if opcode == 0x9:  # ping -> pong
                websocket.sendall(_ws_frame(payload, opcode=0xA))
                continue
            if opcode == 0xA:  # pong
                continue
            if opcode in (0x0, 0x1, 0x2) and payload:
                # wayvnc's stream layer needs masked, framed input.
                upstream.sendall(_ws_frame(payload, opcode=0x2))
                desktop_touch()
    except (OSError, ApiError):
        pass
    finally:
        desktop_unref()
        try:
            upstream.close()
        except OSError:
            pass




def dbus_text(value) -> str:
    if isinstance(value, (bytes, bytearray, dbus.ByteArray)):
        return bytes(value).decode("utf-8", "replace")
    if isinstance(value, (dbus.Array, list, tuple)):
        try:
            return bytes(int(item) for item in value).decode("utf-8", "replace")
        except (TypeError, ValueError):
            pass
    return str(value)


def _active_uuids() -> set[str]:
    try:
        rows = run(["/usr/bin/nmcli", "-t", "-e", "no", "-f", "UUID,DEVICE", "connection", "show", "--active"]).splitlines()
    except ApiError:
        return set()
    result = set()
    for row in rows:
        parts = row.rsplit(":", 1)
        if len(parts) == 2 and parts[1] == WLAN_UPLINK:
            result.add(parts[0])
    return result


def _profile_records() -> list[dict]:
    bus, _nm, settings = nm_objects()
    active = _active_uuids()
    records = []
    for path in settings.ListConnections():
        obj = bus.get_object("org.freedesktop.NetworkManager", path)
        conn_iface = dbus.Interface(obj, "org.freedesktop.NetworkManager.Settings.Connection")
        try:
            cfg = conn_iface.GetSettings()
        except dbus.DBusException:
            continue
        connection = cfg.get("connection", {})
        wifi = cfg.get("802-11-wireless", {})
        if str(connection.get("type", "")) != "802-11-wireless":
            continue
        mode = str(wifi.get("mode", "infrastructure"))
        if mode not in ("infrastructure", ""):  # Exclude the local AP profile.
            continue
        iface_name = str(connection.get("interface-name", ""))
        if iface_name and iface_name != WLAN_UPLINK:
            continue
        ssid = dbus_text(wifi.get("ssid", b""))
        ident = str(connection.get("uuid", ""))
        if not ident or not ssid:
            continue
        records.append({
            "id": ident,
            "ssid": ssid,
            "priority": int(connection.get("autoconnect-priority", 0)),
            "autoconnect": bool(connection.get("autoconnect", True)),
            "active": ident in active,
            "path": str(path),
            "security": "psk" if "802-11-wireless-security" in cfg else "open",
        })
    return records


def _find_profile(profile_id: str) -> tuple[dbus.SystemBus, dbus.Interface, dict, str]:
    bus, _nm, settings = nm_objects()
    for path in settings.ListConnections():
        obj = bus.get_object("org.freedesktop.NetworkManager", path)
        iface = dbus.Interface(obj, "org.freedesktop.NetworkManager.Settings.Connection")
        cfg = iface.GetSettings()
        ident = str(cfg.get("connection", {}).get("uuid", ""))
        if ident == profile_id:
            return bus, iface, cfg, str(path)
    raise ApiError(404, "That saved network was not found.")


def _connect_profile(profile_id: str) -> None:
    bus, nm, _settings = nm_objects()
    _bus, _iface, _cfg, path = _find_profile(profile_id)
    device = nm.GetDeviceByIpIface(WLAN_UPLINK)
    nm.ActivateConnection(dbus.ObjectPath(path), device, dbus.ObjectPath("/"))


def _ssid_bytes(ssid: str) -> bytes:
    raw = ssid.encode("utf-8")
    if not raw or len(raw) > 32 or any(ord(ch) < 32 or ord(ch) == 127 for ch in ssid):
        raise ApiError(400, "Network name must be 1–32 UTF-8 bytes with no control characters.")
    return raw


def add_profile(ssid: str, password: str, priority: int, autoconnect: bool) -> str:
    raw_ssid = _ssid_bytes(ssid)
    if not -999 <= priority <= 999:
        raise ApiError(400, "Priority must be between -999 and 999.")
    if password:
        encoded = password.encode("utf-8")
        if not (8 <= len(encoded) <= 63 or (len(password) == 64 and re.fullmatch(r"[0-9a-fA-F]{64}", password))):
            raise ApiError(400, "A Wi-Fi password must be 8–63 characters, or a 64-character hexadecimal key.")

    with nm_lock:
        profiles = _profile_records()
        for profile in profiles:
            if profile["ssid"] == ssid:
                raise ApiError(409, "That SSID is already saved. Edit its priority or use Connect.")

        conn_id = str(uuid.uuid4())
        connection = dbus.Dictionary({
            "id": dbus.String("uplink-" + conn_id[:8]),
            "uuid": dbus.String(conn_id),
            "type": dbus.String("802-11-wireless"),
            "interface-name": dbus.String(WLAN_UPLINK),
            "autoconnect": dbus.Boolean(autoconnect),
            "autoconnect-priority": dbus.Int32(priority),
        }, signature="sv")
        wifi = dbus.Dictionary({
            "ssid": dbus.ByteArray(raw_ssid),
            "mode": dbus.String("infrastructure"),
        }, signature="sv")
        settings_map = {
            "connection": connection,
            "802-11-wireless": wifi,
            "ipv4": dbus.Dictionary({"method": dbus.String("auto")}, signature="sv"),
            "ipv6": dbus.Dictionary({"method": dbus.String("auto")}, signature="sv"),
        }
        if password:
            wifi["security"] = dbus.String("802-11-wireless-security")
            settings_map["802-11-wireless-security"] = dbus.Dictionary({
                "key-mgmt": dbus.String("wpa-psk"),
                "psk": dbus.String(password),
            }, signature="sv")
        settings_dict = dbus.Dictionary(settings_map, signature="sa{sv}")
        _bus, _nm, settings = nm_objects()
        path = settings.AddConnection(settings_dict)
        result_obj = _bus.get_object("org.freedesktop.NetworkManager", path)
        result_iface = dbus.Interface(result_obj, "org.freedesktop.NetworkManager.Settings.Connection")
        saved = result_iface.GetSettings()
        return str(saved["connection"]["uuid"])


def update_profile(profile_id: str, priority: int, autoconnect: bool) -> None:
    if not -999 <= priority <= 999:
        raise ApiError(400, "Priority must be between -999 and 999.")
    with nm_lock:
        _bus, iface, cfg, _path = _find_profile(profile_id)
        cfg["connection"]["autoconnect-priority"] = dbus.Int32(priority)
        cfg["connection"]["autoconnect"] = dbus.Boolean(autoconnect)
        iface.Update(cfg)


def delete_profile(profile_id: str) -> None:
    with nm_lock:
        _bus, iface, _cfg, _path = _find_profile(profile_id)
        iface.Delete()


def scan_networks() -> list[dict]:
    output = run([
        "/usr/bin/nmcli", "-t", "-e", "no", "-f", "SSID,SIGNAL,SECURITY",
        "device", "wifi", "list", "ifname", WLAN_UPLINK, "--rescan", "yes",
    ], timeout=15.0)
    networks: dict[str, dict] = {}
    own_ap_ssid = _ap_ssid()
    for row in output.splitlines():
        parts = row.rsplit(":", 2)
        if len(parts) != 3:
            continue
        ssid, signal_text, security = parts
        if not ssid or (own_ap_ssid and ssid == own_ap_ssid):
            continue
        try:
            signal = max(0, min(100, int(signal_text)))
        except ValueError:
            signal = 0
        record = {"ssid": ssid, "signal": signal, "security": security or "Open"}
        if ssid not in networks or signal > networks[ssid]["signal"]:
            networks[ssid] = record
    return sorted(networks.values(), key=lambda item: (-item["signal"], item["ssid"].casefold()))


def _iw_link(iface: str) -> tuple[bool, str, int | None]:
    try:
        output = run(["/usr/sbin/iw", "dev", iface, "link"], timeout=3.0)
    except ApiError:
        return False, "", None
    if "Not connected" in output:
        return False, "", None
    ssid = ""
    signal = None
    for line in output.splitlines():
        line = line.strip()
        if line.startswith("SSID:"):
            ssid = line.split(":", 1)[1].strip()
        elif line.startswith("signal:"):
            match = re.search(r"(-?\d+)", line)
            if match:
                dbm = int(match.group(1))
                signal = max(0, min(100, (dbm + 100) * 2))
    return bool(ssid), ssid, signal


def _ap_ssid() -> str:
    try:
        output = run(["/usr/sbin/iw", "dev", WLAN_AP, "info"], timeout=3.0)
    except ApiError:
        return ""
    for line in output.splitlines():
        if line.strip().startswith("ssid "):
            return line.strip()[5:]
    return ""


def _ap_clients() -> list[dict]:
    leases = Path("/var/lib/NetworkManager/dnsmasq-wlan1.leases")
    now = int(time.time())
    found: dict[str, dict] = {}
    try:
        for line in leases.read_text(encoding="utf-8", errors="replace").splitlines():
            fields = line.split()
            if len(fields) < 4:
                continue
            expiry, mac, ip, name = fields[:4]
            try:
                if int(expiry) != 0 and int(expiry) < now:
                    continue
            except ValueError:
                continue
            found[mac.lower()] = {"name": name if name != "*" else "Unnamed Wi-Fi device", "ip": ip, "mac": mac.lower()}
    except OSError:
        pass
    # NetworkManager stores the DHCP lease file in a root-only directory, so
    # this unprivileged service cannot always read it even though the file is
    # world-readable. /proc/net/arp is readable without broadening access to
    # NetworkManager's state directory; use it to enrich associated stations
    # with their IP address and MAC when no lease record was available.
    try:
        for line in Path("/proc/net/arp").read_text(encoding="ascii", errors="replace").splitlines()[1:]:
            fields = line.split()
            if len(fields) < 6 or fields[5] != WLAN_AP:
                continue
            ip, mac = fields[0], fields[3].lower()
            if re.fullmatch(r"[0-9a-f]{2}(?::[0-9a-f]{2}){5}", mac) and mac != "00:00:00:00:00:00":
                found.setdefault(mac, {"name": "Unnamed Wi-Fi device", "ip": ip, "mac": mac})
    except OSError:
        pass
    try:
        output = run(["/usr/sbin/iw", "dev", WLAN_AP, "station", "dump"], timeout=3.0)
        present = {m.lower() for m in re.findall(r"^Station\s+([0-9a-fA-F:]{17})", output, re.M)}
        if present:
            return [found.get(m, {"name": "Unnamed Wi-Fi device", "ip": "No IP yet", "mac": m}) for m in sorted(present)]
        return []
    except ApiError:
        # If station inspection fails, retain DHCP leases as a useful fallback.
        pass
    return list(found.values())


def _internet_status() -> bool | None:
    try:
        value = run(["/usr/bin/nmcli", "-g", "CONNECTIVITY", "general"], timeout=3.0).strip().lower()
        if value == "full":
            return True
        if value in ("limited", "portal", "none"):
            return False
    except ApiError:
        pass
    return None


def _get_mode() -> str:
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return "manual" if data.get("mode") == "manual" else "auto"
    except (OSError, ValueError, AttributeError):
        return "auto"


def _set_mode(mode: str) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps({"mode": mode}), encoding="utf-8")
    os.chmod(temp, 0o600)
    temp.replace(STATE_FILE)


def _desktop_available() -> bool:
    """Whether the desktop can serve right now: wayvnc's listener answers."""
    return _desktop_listening(timeout=0.4)


def desktop_status() -> dict:
    """Status payload for the desktop: availability plus unit lifecycle.

    `available` is the cheap listener probe; `running` reflects the unit's
    ActiveState so the UI can tell "stopped, will start" from "starting".
    """
    load, active = _desktop_unit_props()
    return {
        "available": _desktop_listening(timeout=0.4),
        "running": active == "active",
        "unit": DESKTOP_UNIT,
        "load_state": load,
        "active_state": active,
    }


def status_payload() -> dict:
    connected, ssid, signal = _iw_link(WLAN_UPLINK)
    try:
        ip_info = run(["/usr/bin/nmcli", "-g", "IP4.ADDRESS", "device", "show", WLAN_AP], timeout=3.0)
        ap_ip = ip_info.splitlines()[0].split("/", 1)[0] if ip_info else ""
    except ApiError:
        ap_ip = ""
    ap_ssid = _ap_ssid()
    return {
        "ap": {"ssid": ap_ssid, "ip": ap_ip, "clients": _ap_clients()},
        "uplink": {"connected": connected, "ssid": ssid, "signal": signal, "internet": _internet_status()},
        "mode": _get_mode(),
        "desktop": desktop_status(),
    }


def _profile_for_ssid(records: list[dict], ssid: str) -> dict | None:
    return next((profile for profile in records if profile["ssid"] == ssid), None)


class UplinkSelector(threading.Thread):
    """Small reconciler: use saved profiles only, honoring priority first."""

    daemon = True

    def __init__(self):
        super().__init__(name="uplink-selector")
        self.last_switch = 0.0
        self.candidate_seen: dict[str, int] = {}

    def run(self):
        while True:
            try:
                self.reconcile()
            except Exception as exc:  # Keep the web service alive; logs omit profile secrets.
                LOG.warning("uplink reconcile skipped (%s)", type(exc).__name__)
            time.sleep(35)

    def reconcile(self):
        if _get_mode() != "auto":
            self.candidate_seen.clear()
            return
        connected, current_ssid, current_signal = _iw_link(WLAN_UPLINK)
        profiles = [p for p in _profile_records() if p["autoconnect"]]
        if not profiles:
            return
        visible = {n["ssid"]: n["signal"] for n in scan_networks()}
        candidates = [p for p in profiles if p["ssid"] in visible and visible[p["ssid"]] >= 18]
        if not candidates:
            return
        candidates.sort(key=lambda p: (p["priority"], visible[p["ssid"]]), reverse=True)
        best = candidates[0]
        current = _profile_for_ssid(profiles, current_ssid) if connected else None
        should_switch = current is None
        if current is not None and best["id"] != current["id"]:
            best_signal = visible.get(best["ssid"], 0)
            current_signal = current_signal or visible.get(current_ssid, 0)
            should_switch = (best["priority"] > current["priority"] or
                             (best["priority"] == current["priority"] and best_signal >= current_signal + 22))
        if not should_switch or best.get("active") or time.monotonic() - self.last_switch < 60:
            return
        count = self.candidate_seen.get(best["id"], 0) + 1
        self.candidate_seen = {best["id"]: count}
        if count < 2:
            return
        with nm_lock:
            _connect_profile(best["id"])
        self.last_switch = time.monotonic()
        self.candidate_seen.clear()
        LOG.info("uplink changed to saved profile %s", best["id"][:8])


def _read_password_config() -> tuple[bytes, bytes]:
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        salt = bytes.fromhex(data["salt"])
        digest = bytes.fromhex(data["scrypt"])
        return salt, digest
    except Exception as exc:
        raise RuntimeError("Control password configuration is unavailable") from exc


PASSWORD_SALT, PASSWORD_HASH = _read_password_config()


def _password_matches(password: str) -> bool:
    digest = hashlib.scrypt(password.encode("utf-8"), salt=PASSWORD_SALT, n=2**14, r=8, p=1, dklen=len(PASSWORD_HASH))
    return hmac.compare_digest(digest, PASSWORD_HASH)


class Handler(BaseHTTPRequestHandler):
    server_version = "CyberdeckControl/0.1"
    sys_version = ""

    def log_message(self, fmt, *args):
        # Avoid logging URLs, request bodies, and credentials.
        LOG.info("%s %s", self.command, self.path.split("?", 1)[0])

    def _headers(self, content_type: str, length: int, status: int):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")

    def _json(self, status: int, payload: dict | list, extra_headers: list[tuple[str, str]] | None = None):
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self._headers("application/json; charset=utf-8", len(body), status)
        for name, value in extra_headers or []:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def _body(self, max_length: int | None = None) -> dict:
        limit = max_length or MAX_BODY
        length_text = self.headers.get("Content-Length", "0")
        try:
            length = int(length_text)
        except ValueError:
            raise ApiError(400, "Invalid request length.")
        if length <= 0 or length > limit:
            raise ApiError(400, "Request body is empty or too large.")
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(400, "Request body must be valid JSON.")
        if not isinstance(value, dict):
            raise ApiError(400, "Request body must be a JSON object.")
        return value

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if not origin:
            return False
        parsed = urlparse(origin)
        return parsed.scheme == "http" and parsed.netloc == host and host in (f"{BIND}:{PORT}", BIND)

    def _session_id(self) -> str | None:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
            return cookie[COOKIE_NAME].value if COOKIE_NAME in cookie else None
        except Exception:
            return None

    def _authenticated(self) -> bool:
        token = self._session_id()
        if not token:
            return False
        expires = sessions.get(token, 0.0)
        if expires < time.time():
            sessions.pop(token, None)
            return False
        sessions[token] = time.time() + SESSION_SECONDS
        return True

    def _api_guard(self, mutation: bool = False) -> bool:
        if mutation and not self._same_origin():
            self._json(HTTPStatus.FORBIDDEN, {"error": "Request origin was rejected."})
            return False
        if not self._authenticated():
            self._json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to the local controller."})
            return False
        return True

    def _serve_static(self, path: str):
        files = {"/": ("index.html", "text/html; charset=utf-8"),
                 "/ui/index.html": ("index.html", "text/html; charset=utf-8"),
                 "/ui/app.js": ("app.js", "text/javascript; charset=utf-8"),
                 "/ui/styles.css": ("styles.css", "text/css; charset=utf-8"),
                 "/ui/favicon.svg": ("favicon.svg", "image/svg+xml")}
        if path not in files:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        filename, content_type = files[path]
        try:
            body = (UI_DIR / filename).read_bytes()
        except OSError:
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "The control page is not installed."})
            return
        self._headers(content_type, len(body), HTTPStatus.OK)
        self.end_headers()
        self.wfile.write(body)

    def _desktop_headers(self, content_type: str, length: int, status: int):
        """Static/desktop response headers. noVNC's page loads inline styles
        and module scripts from the same origin, so it gets a wider CSP than
        the JSON API but stays same-origin and clickjacking-protected."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")

    def _serve_desktop_asset(self, rel: str):
        """Serve one noVNC client file from the desktop asset directory."""
        root = DESKTOP_DIR.resolve()
        candidate = (root / rel).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        if not candidate.is_file():
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        body = candidate.read_bytes()
        content_type = "application/octet-stream"
        if rel.endswith(".html"):
            content_type = "text/html; charset=utf-8"
        elif rel.endswith(".js") or rel.endswith(".mjs"):
            content_type = "text/javascript; charset=utf-8"
        elif rel.endswith(".css"):
            content_type = "text/css; charset=utf-8"
        elif rel.endswith(".svg"):
            content_type = "image/svg+xml"
        elif rel.endswith(".png"):
            content_type = "image/png"
        elif rel.endswith(".ico"):
            content_type = "image/x-icon"
        elif rel.endswith(".json"):
            content_type = "application/json; charset=utf-8"
        elif rel.endswith(".wav") or rel.endswith(".ogg") or rel.endswith(".mp3"):
            content_type = "audio/mpeg"
        self._desktop_headers(content_type, len(body), HTTPStatus.OK)
        self.end_headers()
        self.wfile.write(body)

    def _desktop_page(self):
        """The Pi Desktop card links here; the noVNC client connects to the
        same-origin /desktop/websockify stream."""
        try:
            body = (DESKTOP_DIR / "vnc.html").read_bytes()
        except OSError:
            self._desktop_headers("text/html; charset=utf-8", 0, HTTPStatus.SERVICE_UNAVAILABLE)
            self.end_headers()
            return
        self._desktop_headers("text/html; charset=utf-8", len(body), HTTPStatus.OK)
        self.end_headers()
        self.wfile.write(body)

    def _websocket_handshake(self) -> bool:
        """Upgrade an authenticated GET to a WebSocket for the VNC stream."""
        if self.headers.get("Upgrade", "").lower() != "websocket":
            return False
        if "upgrade" not in self.headers.get("Connection", "").lower():
            return False
        key = self.headers.get("Sec-WebSocket-Key")
        if not key:
            return False
        self.send_response(HTTPStatus.SWITCHING_PROTOCOLS)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", _ws_accept(key))
        self.end_headers()
        return True

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/ui/index.html", "/ui/app.js", "/ui/styles.css", "/ui/favicon.svg"):
            self._serve_static(path)
            return
        if path == "/desktop":
            if self._api_guard():
                # Redirect so noVNC's relative app/ and websockify URLs
                # resolve against the /desktop/ base.
                self.send_response(HTTPStatus.MOVED_PERMANENTLY)
                self.send_header("Location", "/desktop/")
                self.send_header("Content-Length", "0")
                self.end_headers()
            return
        if path == "/desktop/":
            if self._api_guard():
                # Kick the on-demand start, but never let a failure wedge the
                # page: the UI warms up via /api/desktop/start and the WS
                # bridge retries the connection on its own.
                try:
                    desktop_start()
                except Exception as exc:
                    LOG.warning("on-demand start from page load failed: %s", type(exc).__name__)
                self._desktop_page()
            return
        if path == "/desktop/websockify":
            if not self._api_guard():
                return
            if self._websocket_handshake():
                try:
                    # A client can race ahead of the page request (or open the
                    # stream directly); make sure wayvnc is up either way.
                    desktop_start()
                    _vnc_stream(self.connection)
                finally:
                    self.close_connection = True
            return
        if path.startswith("/desktop/"):
            if self._api_guard():
                # noVNC references its files as app/... relative to /desktop/,
                # so the remainder maps directly onto DESKTOP_DIR.
                self._serve_desktop_asset(path[len("/desktop/"):])
            return
        try:
            if path == "/api/status":
                if self._api_guard():
                    self._json(HTTPStatus.OK, status_payload())
                return
            if path == "/api/profiles":
                if self._api_guard():
                    records = [{k: p[k] for k in ("id", "ssid", "priority", "autoconnect", "active")} for p in _profile_records()]
                    self._json(HTTPStatus.OK, records)
                return
            if path == "/api/scan":
                if self._api_guard():
                    self._json(HTTPStatus.OK, scan_networks())
                return
            if path == "/api/nfc/reader":
                if self._api_guard():
                    self._json(HTTPStatus.OK, nfc_reader_health())
                return
            if path == "/api/nfc/emulate":
                if self._api_guard():
                    self._json(HTTPStatus.OK, nfc_emulate_status())
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
        except Exception as exc:
            LOG.warning("GET handler failed (%s)", type(exc).__name__)
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "The controller could not read network state."})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            if path == "/api/login":
                if not self._same_origin():
                    self._json(HTTPStatus.FORBIDDEN, {"error": "Request origin was rejected."})
                    return
                remote = self.client_address[0]
                count, until = login_failures.get(remote, (0, 0.0))
                if until > time.time():
                    self._json(HTTPStatus.TOO_MANY_REQUESTS, {"error": "Too many attempts. Wait a few minutes and try again."})
                    return
                payload = self._body()
                password = payload.get("password")
                if not isinstance(password, str) or len(password) > 256 or not _password_matches(password):
                    count += 1
                    login_failures[remote] = (0, time.time() + 300) if count >= 8 else (count, 0.0)
                    self._json(HTTPStatus.UNAUTHORIZED, {"error": "The control password did not match."})
                    return
                login_failures.pop(remote, None)
                token = secrets.token_urlsafe(32)
                sessions[token] = time.time() + SESSION_SECONDS
                self._json(HTTPStatus.OK, {"ok": True}, [("Set-Cookie", f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_SECONDS}")])
                return
            if path == "/api/logout":
                if not self._api_guard(mutation=True):
                    return
                sessions.pop(self._session_id() or "", None)
                self._json(HTTPStatus.OK, {"ok": True}, [("Set-Cookie", f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")])
                return
            if not self._api_guard(mutation=True):
                return
            if path == "/api/nfc/scan":
                self._json(HTTPStatus.OK, nfc_scan())
                return
            if path == "/api/nfc/read":
                self._json(HTTPStatus.OK, nfc_read())
                return
            if path == "/api/nfc/write":
                payload = self._body(NFC_MAX_BODY)
                self._json(HTTPStatus.OK, nfc_write(payload))
                return
            if path == "/api/nfc/emulate/start":
                payload = self._body(NFC_MAX_BODY)
                self._json(HTTPStatus.CREATED, nfc_emulate_start(payload))
                return
            if path == "/api/nfc/emulate/stop":
                self._json(HTTPStatus.OK, nfc_emulate_stop())
                return
            if path == "/api/desktop/start":
                ready = desktop_start()
                self._json(HTTPStatus.OK, {"started": ready, **desktop_status()})
                return
            if path == "/api/desktop/stop":
                desktop_force_stop()
                self._json(HTTPStatus.OK, {"stopped": True, **desktop_status()})
                return
            if path == "/api/profiles":
                payload = self._body()
                ssid = payload.get("ssid")
                password = payload.get("password", "")
                priority = payload.get("priority", 0)
                autoconnect = payload.get("autoconnect", True)
                if not isinstance(ssid, str) or not isinstance(password, str) or not isinstance(priority, int) or isinstance(priority, bool) or not isinstance(autoconnect, bool):
                    raise ApiError(400, "Invalid uplink profile fields.")
                profile_id = add_profile(ssid.strip(), password, priority, autoconnect)
                self._json(HTTPStatus.CREATED, {"id": profile_id, "message": "Saved uplink profile."})
                return
            if path == "/api/mode":
                payload = self._body()
                mode = payload.get("mode")
                if mode not in ("auto", "manual"):
                    raise ApiError(400, "Mode must be auto or manual.")
                _set_mode(mode)
                self._json(HTTPStatus.OK, {"mode": mode})
                return
            if path == "/api/ap":
                payload = self._body()
                if payload.get("confirm_disconnect") is not True:
                    raise ApiError(400, "Confirm that applying AP settings will disconnect connected clients.")
                ssid = payload.get("ssid")
                password = payload.get("password", "")
                if not isinstance(ssid, str) or not isinstance(password, str):
                    raise ApiError(400, "Invalid access point settings.")
                ssid = ssid.strip()
                raw_ssid = _ssid_bytes(ssid)
                if password:
                    encoded = password.encode("utf-8")
                    if not 8 <= len(encoded) <= 63:
                        raise ApiError(400, "AP password must be 8–63 UTF-8 bytes. Leave blank to keep the current password.")
                with nm_lock:
                    bus, iface, cfg, path_obj = _find_profile(str(_ap_profile_uuid()))
                    cfg["802-11-wireless"]["ssid"] = dbus.ByteArray(raw_ssid)
                    if password:
                        security = cfg.setdefault("802-11-wireless-security", dbus.Dictionary({}, signature="sv"))
                        security["psk"] = dbus.String(password)
                    iface.Update(cfg)
                threading.Thread(target=_restart_ap, args=(path_obj,), daemon=True).start()
                self._json(HTTPStatus.ACCEPTED, {"message": "AP settings saved; the access point is restarting."})
                return
            match = re.fullmatch(r"/api/profiles/([0-9a-fA-F-]{36})/connect", path)
            if match:
                with nm_lock:
                    _connect_profile(match.group(1))
                self._json(HTTPStatus.ACCEPTED, {"message": "Connecting to saved network."})
                return
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
        except Exception as exc:
            LOG.warning("POST handler failed (%s)", type(exc).__name__)
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "The controller could not complete that action."})

    def do_PATCH(self):
        path = urlparse(self.path).path
        if not self._api_guard(mutation=True):
            return
        match = re.fullmatch(r"/api/profiles/([0-9a-fA-F-]{36})", path)
        if not match:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        try:
            payload = self._body()
            priority = payload.get("priority")
            autoconnect = payload.get("autoconnect")
            if not isinstance(priority, int) or isinstance(priority, bool) or not isinstance(autoconnect, bool):
                raise ApiError(400, "Invalid profile settings.")
            update_profile(match.group(1), priority, autoconnect)
            self._json(HTTPStatus.OK, {"message": "Saved profile settings."})
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
        except Exception as exc:
            LOG.warning("PATCH handler failed (%s)", type(exc).__name__)
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "The profile could not be updated."})

    def do_DELETE(self):
        path = urlparse(self.path).path
        if not self._api_guard(mutation=True):
            return
        match = re.fullmatch(r"/api/profiles/([0-9a-fA-F-]{36})", path)
        if not match:
            self._json(HTTPStatus.NOT_FOUND, {"error": "Not found."})
            return
        try:
            delete_profile(match.group(1))
            self._json(HTTPStatus.OK, {"message": "Removed saved network."})
        except ApiError as exc:
            self._json(exc.status, {"error": exc.message})
        except Exception as exc:
            LOG.warning("DELETE handler failed (%s)", type(exc).__name__)
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "The saved network could not be removed."})

def _ap_profile_uuid() -> str:
    bus, _nm, settings = nm_objects()
    for path in settings.ListConnections():
        obj = bus.get_object("org.freedesktop.NetworkManager", path)
        iface = dbus.Interface(obj, "org.freedesktop.NetworkManager.Settings.Connection")
        cfg = iface.GetSettings()
        connection = cfg.get("connection", {})
        if str(connection.get("id", "")) == AP_PROFILE and str(connection.get("type", "")) == "802-11-wireless":
            return str(connection.get("uuid", ""))
    raise ApiError(404, "The private AP profile was not found.")


def _restart_ap(path: str):
    time.sleep(2)
    try:
        # nmcli's NetworkManager client handles AP activation policy more
        # reliably here than direct ActivateConnection on a just-updated profile.
        try:
            run(["/usr/bin/nmcli", "connection", "down", AP_PROFILE], timeout=10.0)
        except ApiError:
            pass  # It may already be down after an AP profile update.
        run(["/usr/bin/nmcli", "connection", "up", AP_PROFILE, "ifname", WLAN_AP], timeout=15.0)
        LOG.info("private AP restarted with updated settings")
    except Exception as exc:
        LOG.warning("AP restart failed (%s)", type(exc).__name__)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    selector = UplinkSelector()
    selector.start()
    server = ThreadingHTTPServer((BIND, PORT), Handler)
    server.daemon_threads = True
    LOG.info("control center listening on %s:%d", BIND, PORT)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
