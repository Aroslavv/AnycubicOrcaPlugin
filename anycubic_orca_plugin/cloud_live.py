"""Live reports of a Cloud printer over Anycubic's MQTT broker.

The REST API returns the Cloud's own copy of the printer state, which can be old (the ACE slots above all). The
printer itself reports to this broker. The connection listens; its only order starts the older (AWS) camera. Every other
command goes through the REST API.

The login formula and the order that makes a printer report its ACE were documented by the projects
mister-dhruv/anycubic-plugin (MIT), cathome1/OrcaCubic (MIT) and bloodf/kobracontrol (GPL-3.0).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import random
import re
import socket
import ssl
import sys
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Tuple

_VENDOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_vendor")
if _VENDOR_DIR not in sys.path:
    sys.path.insert(0, _VENDOR_DIR)

import paho.mqtt.client as mqtt  # noqa: E402

LIVE_HOST = "mqtt-universe.anycubic.com"
LIVE_PORT = 8883
LIVE_TOPIC = "anycubic/anycubicCloud/v1/+/public/{machine_type}/{key}/#"
VIDEO_TOPIC = "anycubic/anycubicCloud/v1/web/printer/{machine_type}/{key}/video"
# Client kinds the broker was seen to accept. All are tried once, then the live connection waits for a new sign-in.
LOGIN_KINDS = ("pcf", "slicer")

# "AC Root CA", which signs the broker's certificate. The password is encrypted with the key of the same certificate.
BROKER_CA = """-----BEGIN CERTIFICATE-----
MIIECDCCAvCgAwIBAgIBATANBgkqhkiG9w0BAQsFADCBmzELMAkGA1UEBhMCQ04x
EjAQBgNVBAgMCUd1YW5nZG9uZzERMA8GA1UEBwwIU2hlbnpoZW4xETAPBgNVBAoM
CEFueWN1YmljMREwDwYDVQQLDAhBbnljdWJpYzETMBEGA1UEAwwKQUMgUm9vdCBD
QTEqMCgGCSqGSIb3DQEJARYbYW55Y3ViaWNfY2xvdWRAYW55Y3ViaWMuY29tMCAX
DTIzMDcxMjA2NDgwNVoYDzIxMjMwNzEzMDY0ODA1WjCBmzELMAkGA1UEBhMCQ04x
EjAQBgNVBAgMCUd1YW5nZG9uZzERMA8GA1UEBwwIU2hlbnpoZW4xETAPBgNVBAoM
CEFueWN1YmljMREwDwYDVQQLDAhBbnljdWJpYzETMBEGA1UEAwwKQUMgUm9vdCBD
QTEqMCgGCSqGSIb3DQEJARYbYW55Y3ViaWNfY2xvdWRAYW55Y3ViaWMuY29tMIIB
IjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAn2Kpx1AzT2Df1kf1MImTdqCg
q5JDGdFTMw/Mx4TN6+oYUQyVUcSs8j+EPFlaCja7t9nXoNLrfS26PwdDzJEt+wVD
CdoWvNxuie+0w2Zk8lpRHn76z+waTONO3OLaneWe0xINNMtAqmuV0w2HSoNmvrLq
J7iO8moNeUO92fHUAnwkrNCtKeWpB80DLdVJBZRUeiL7KKH+7ud343KcfWLpC5cj
9RyZYVCEShwY9/tPN40Jg+jk43JiFbu5ruAMPuUWn5Iy/6ENnyBKk21uYxED3y/O
KNVJyl8+fZMgZriCzIP2YsU52O7nbr2iWytA1a1ZTIyiUPpGYQSYY8PSV7vwxwID
AQABo1MwUTAdBgNVHQ4EFgQUJZA6qRREX697ta0fYDWzSrYKxyIwHwYDVR0jBBgw
FoAUJZA6qRREX697ta0fYDWzSrYKxyIwDwYDVR0TAQH/BAUwAwEB/zANBgkqhkiG
9w0BAQsFAAOCAQEALPq1pVM6KjsJJx2Dk12JEN3AdYjj6oBKTBOYm1GvuuY+zN/a
ZTCuNADJQHg/UUypx5ZygJudIkDcLLmYPv99C+kNacbPIl6BqUQUEo4qNuxHqvCT
d48HMO6dngGY98pjBzHfHUH25LLAb0I/BqIx++XgZK/u7hea7xOkcBi11gpSplnj
Bzf3h7gl9iGr+FEAWmZAKVyNXZ9tMsf5AEJVgfaDG6UXyPKeMhO6zVC58quArL5r
LXVIJknBKbtnQ9n3qqExNyBWsvkQxgD+o07rZzdehnExZ5+LjeF6ktyP0e7BgFqW
mqBFWhzKUShFFw+6tjt9piDil2agec2b2JEEuA==
-----END CERTIFICATE-----
"""


def _broker_key() -> Tuple[int, int]:
    der = ssl.PEM_cert_to_DER_cert(BROKER_CA)
    head = bytes.fromhex("0382010f003082010a0282010100")  # BIT STRING, SEQUENCE, INTEGER of 2048 bits
    at = der.index(head) + len(head)
    n = int.from_bytes(der[at:at + 256], "big")
    size = der[at + 257]
    return n, int.from_bytes(der[at + 258:at + 258 + size], "big")


def _encrypt(message: bytes) -> bytes:
    """RSA with PKCS#1 v1.5 padding."""
    n, e = _broker_key()
    size = (n.bit_length() + 7) // 8
    pad = size - len(message) - 3
    if pad < 8:
        raise ValueError("The sign-in token is too long for the live connection.")
    filler = bytes(random.SystemRandom().randrange(1, 256) for _ in range(pad))
    block = b"\x00\x02" + filler + b"\x00" + message
    return pow(int.from_bytes(block, "big"), e, n).to_bytes(size, "big")


def broker_login(token: str, email: str, kind: str = LOGIN_KINDS[0]) -> Tuple[str, str, str]:
    """(client id, user name, password) for the broker, made from the Cloud sign-in."""
    client_id = f"{kind}_{hashlib.md5(token.encode()).hexdigest()}"
    password = base64.b64encode(_encrypt(token.encode())).decode("ascii")
    check = hashlib.md5(f"{client_id}{password}{client_id}".encode()).hexdigest()
    return client_id, f"user|{kind}|{email}|{check}", password


def broker_tls() -> ssl.SSLContext:
    """Only servers with a certificate from Anycubic's own CA are accepted. The certificate has no host names, and it
    is so old that OpenSSL 3 needs the lowest security level for it."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        ctx.set_ciphers("ALL:@SECLEVEL=0")
    except ssl.SSLError:  # LibreSSL (e.g. macOS system Python) has no @SECLEVEL
        ctx.set_ciphers("ALL")
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cadata=BROKER_CA)
    return ctx


class _Client(mqtt.Client):
    def _create_socket_connection(self) -> socket.socket:
        """Connect by host name: OrcaSlicer's permission is for the name, not for the addresses behind it."""
        error: Optional[OSError] = None
        for family in (socket.AF_INET, socket.AF_INET6):
            sock = socket.socket(family, socket.SOCK_STREAM)
            try:
                sock.settimeout(self._connect_timeout)
                sock.connect((self._host, self._port))
                return sock
            except PermissionError:
                sock.close()
                raise
            except OSError as exc:
                sock.close()
                error = error or exc
        raise error or OSError("no connection")


def _box_id(box: Dict[str, Any]) -> int:
    try:
        return int(box.get("id", 0))
    except (TypeError, ValueError):
        return 0


def merge_boxes(old: List[Dict[str, Any]], data: Any, action: str) -> List[Dict[str, Any]]:
    """The ACE units after a multiColorBox report. Only "getInfo" is complete; the others have just what changed."""
    data = data if isinstance(data, dict) else {}
    raw = data.get("multi_color_box")
    new = [b for b in (raw if isinstance(raw, list) else [raw]) if isinstance(b, dict)]
    if not new and data.get("id") is not None and "loaded_slot" in data:
        new = [{"id": data["id"], "loaded_slot": data["loaded_slot"]}]
    if action.lower() in ("", "getinfo") and (raw == [] or new and all("slots" in b for b in new)):
        return new
    merged = {_box_id(b): dict(b) for b in old}
    for box in new:
        target = merged.get(_box_id(box))
        if target is None:
            if box.get("slots"):
                merged[_box_id(box)] = dict(box)
            continue
        for key, value in box.items():
            if value is None:
                continue
            if key == "slots" and isinstance(value, list):
                slots = {s.get("index"): s for s in target.get("slots") or [] if isinstance(s, dict)}
                for slot in value:
                    if isinstance(slot, dict):
                        slots[slot.get("index")] = {**slots.get(slot.get("index"), {}), **slot}
                target["slots"] = list(slots.values())
            elif isinstance(value, dict) and isinstance(target.get(key), dict):
                target[key] = {**target[key], **value}
            else:
                target[key] = value
    return list(merged.values())


class CloudLiveLink:
    """Listens to the reports of one printer and reconnects by itself."""

    def __init__(
        self,
        token: str,
        get_email: Callable[[], str],
        machine_type: str,
        key: str,
        on_report: Callable[[str, Dict[str, Any]], None],
        on_change: Callable[[bool], None],
        log: Callable[[str], Any],
    ) -> None:
        self._token, self._get_email = token, get_email
        self._topic = LIVE_TOPIC.format(machine_type=machine_type, key=key)
        self._video_topic = VIDEO_TOPIC.format(machine_type=machine_type, key=key)
        self._client: Optional[mqtt.Client] = None
        self._on_report, self._on_change, self._log = on_report, on_change, log
        self._stop = threading.Event()
        self._refused = False
        self.connected = False

    def start(self) -> None:
        threading.Thread(target=self._run, name="anycubic-cloud-live", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def start_camera(self) -> bool:
        client = self._client
        if client is None or not self.connected:
            return False
        order = {"type": "video", "action": "startCapture", "timestamp": int(time.time() * 1000),
                 "msgid": str(uuid.uuid4()), "data": None}
        try:
            return client.publish(self._video_topic, json.dumps(order), qos=1).rc == mqtt.MQTT_ERR_SUCCESS
        except (OSError, ValueError):
            return False

    def _set_connected(self, connected: bool) -> None:
        if connected != self.connected:
            self.connected = connected
            if not self._stop.is_set():
                self._on_change(connected)

    def _on_connect(self, client: Any, _userdata: Any, _flags: Any, reason: Any, _properties: Any = None) -> None:
        if reason.is_failure:
            self._refused = True
            return
        client.subscribe(self._topic)
        self._set_connected(True)

    def _on_message(self, _client: Any, _userdata: Any, msg: Any) -> None:
        try:
            payload = json.loads(msg.payload.decode("utf-8", errors="replace"))
        except ValueError:
            return
        if self._stop.is_set() or not isinstance(payload, dict) or not payload.get("type"):
            return
        try:
            self._on_report(str(payload["type"]), payload)
        except Exception as exc:
            self._log(f"Live report {payload['type']} not used: {exc}")

    def _listen(self, email: str, kind: str) -> None:
        client_id, user, password = broker_login(self._token, email, kind)
        client = _Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        client.username_pw_set(user, password)
        client.tls_set_context(broker_tls())
        client.on_connect, client.on_message = self._on_connect, self._on_message
        try:
            client.connect(LIVE_HOST, LIVE_PORT, 45)
            self._client = client
            while not self._stop.is_set() and client.loop(1.0) == mqtt.MQTT_ERR_SUCCESS:
                pass
        finally:
            self._client = None
            self._set_connected(False)
            try:
                client.disconnect()
                client.loop(0.1)
            except Exception:
                pass

    def _run(self) -> None:
        kinds, delay, email = list(LOGIN_KINDS), 5.0, ""
        while not self._stop.is_set():
            self._refused = False
            began = time.monotonic()
            try:
                email = email or self._get_email()
                if not email:
                    self._log("Live status is off: the account has no e-mail address.")
                    return
                self._listen(email, kinds[0])
                problem = "connection closed"
            except PermissionError:
                self._log(f"Live status is off: OrcaSlicer blocked {LIVE_HOST}:{LIVE_PORT}. Approve the permission and restart.")
                return
            except Exception as exc:
                problem = str(exc) or type(exc).__name__
            if self._stop.is_set():
                return
            if self._refused:
                refused = kinds.pop(0)
                self._log(f"Live status: the broker refused the sign-in as {refused}")
                if not kinds:
                    self._log("Live status is off until the next sign-in. The status is still read every few seconds.")
                    return
                self._stop.wait(2.0)
                continue
            delay = 5.0 if time.monotonic() - began > 120 else min(300.0, delay * 2)
            self._log(f"Live status: {re.sub(r'[^ -~]', '?', problem)[:160]}; next try in {delay:.0f} s")
            self._stop.wait(delay * random.uniform(0.8, 1.2))
