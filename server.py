#!/usr/bin/python3
"""Small, local-only NetworkManager control service for the cyberdeck."""

from __future__ import annotations

import dbus
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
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
from urllib.parse import unquote, urlparse


LOG = logging.getLogger("cyberdeck-control")
CONFIG_FILE = Path(os.environ.get("CYBERDECK_CONFIG", "/etc/cyberdeck-control/credentials.json"))
STATE_FILE = Path(os.environ.get("CYBERDECK_STATE", "/var/lib/cyberdeck-control/state.json"))
UI_DIR = Path(os.environ.get("CYBERDECK_UI", "/opt/cyberdeck-control/ui"))
BIND = os.environ.get("CYBERDECK_BIND", "10.42.0.1")
PORT = int(os.environ.get("CYBERDECK_PORT", "8080"))
SESSION_SECONDS = 12 * 60 * 60
MAX_BODY = 8192
WLAN_UPLINK = "wlan0"
WLAN_AP = "wlan1"
AP_PROFILE = "cyberdeck-ap"
COOKIE_NAME = "cyberdeck_session"

sessions: dict[str, float] = {}
login_failures: dict[str, tuple[int, float]] = {}
state_lock = threading.RLock()
nm_lock = threading.RLock()
nfc_lock = threading.Lock()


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


def nfc_scan() -> dict:
    """Perform one bounded, read-only scan with the locally attached PN532."""
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8",
           "LIBNFC_DEVICE": "pn532_spi:/dev/spidev0.0:500000"}
    with nfc_lock:
        try:
            reader = subprocess.run(
                ["nfc-scan-device", "-v"], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                timeout=5.0, check=False, env=env,
            )
        except subprocess.TimeoutExpired as exc:
            raise ApiError(504, "The NFC reader did not respond in time.") from exc
        reader_text = f"{reader.stdout}\n{reader.stderr}"
        chip_match = re.search(r"^chip:\s*(.+?)\s*$", reader_text, re.MULTILINE)
        if reader.returncode != 0 or not chip_match:
            raise ApiError(503, "The NFC reader is not responding. Check its power, SPI mode, and wiring.")

        try:
            scan = subprocess.run(
                ["nfc-list", "-v"], stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                timeout=5.0, check=False, env=env,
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
            return {"reader": {"connected": True, "chip": chip_match.group(1)}, "tag": None}
        uid_match = re.search(
            r"UID(?:\s*\([^)]*\))?:\s*((?:[0-9a-fA-F]{2}[ :.-]*){4,10})",
            scan_text,
        )
        if scan.returncode != 0 or not uid_match:
            raise ApiError(503, "The NFC reader responded, but the tag scan could not be completed.")
        uid = " ".join(re.findall(r"[0-9a-fA-F]{2}", uid_match.group(1))).upper()
        technology = "ISO/IEC 14443A" if "14443A" in scan_text else "NFC tag"
        return {"reader": {"connected": True, "chip": chip_match.group(1)},
                "tag": {"technology": technology, "uid": uid}}


def nm_objects():
    bus = dbus.SystemBus()
    root = bus.get_object("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager")
    nm = dbus.Interface(root, "org.freedesktop.NetworkManager")
    settings_obj = bus.get_object("org.freedesktop.NetworkManager", "/org/freedesktop/NetworkManager/Settings")
    settings = dbus.Interface(settings_obj, "org.freedesktop.NetworkManager.Settings")
    return bus, nm, settings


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

    def _body(self) -> dict:
        length_text = self.headers.get("Content-Length", "0")
        try:
            length = int(length_text)
        except ValueError:
            raise ApiError(400, "Invalid request length.")
        if length <= 0 or length > MAX_BODY:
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

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/ui/index.html", "/ui/app.js", "/ui/styles.css", "/ui/favicon.svg"):
            self._serve_static(path)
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
