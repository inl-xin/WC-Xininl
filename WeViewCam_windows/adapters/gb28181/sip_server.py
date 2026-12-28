# -*- coding: utf-8 -*-
"""
GB/T 28181 SIP server (pure standard library).

Implements the platform side of GB28181 for WC-Xininl:
  - Device REGISTER with optional Digest authentication
  - Keepalive MESSAGE + heartbeat timeout offline detection
  - Catalog query (MANSCDP XML) and channel directory parsing
  - INVITE live play: SDP offer (PS over RTP/UDP), ACK, BYE
  - RTP payload forwarding to a local UDP port so VLC can play udp://@:port
  - PTZ DeviceControl MESSAGE (PTZCmd encoding)

No third-party dependencies; UDP transport only (the common GB28181 mode).
"""

import hashlib
import re
import secrets
import socket
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, List, Optional, Tuple

from core.logger import get_logger

logger = get_logger("GB28181")

DEFAULT_SERVER_ID = "34020000002000000001"
DEFAULT_DOMAIN = "3402000000"
DEFAULT_SIP_PORT = 5060

# --- Hardening limits (untrusted UDP input) -------------------------------
MAX_PACKET_BYTES = 65536
MAX_HEADER_LINES = 100
MAX_HEADER_LINE = 2048
MAX_HEADER_VALUE = 1024
MAX_BODY_CHARS = 32768
MAX_CATALOG_ITEMS = 1024        # per Catalog MESSAGE
MAX_CHANNELS_PER_DEVICE = 4096
MAX_DEVICES = 1024
MAX_SESSIONS = 64
MAX_NONCES = 2048
NONCE_TTL_SECONDS = 300.0
RATE_LIMIT_PER_MINUTE = 30      # unauthenticated / unknown-source requests
_ID_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._-]{0,63}$")
_METHOD_RE = re.compile(r"^[A-Z][A-Z0-9_-]{1,19}$")
_TAG_RE = re.compile(r"^[0-9A-Za-z._-]{1,64}$")


def valid_gb_id(value: str) -> bool:
    """GB28181 device/channel IDs are digit strings; accept a conservative
    alphanumeric set and reject anything that could break out of a SIP
    header, SDP line or MANSCDP XML element (CRLF / markup injection)."""
    return bool(value) and bool(_ID_RE.match(value))


def _sanitize_header_value(value: str) -> str:
    """Strip CR/LF/control chars from a header value before reflecting it
    into a response (response-splitting via spoofed source address)."""
    cleaned = "".join(ch for ch in (value or "")
                      if ch == "\t" or 0x20 <= ord(ch) != 0x7F)
    return cleaned[:MAX_HEADER_VALUE].strip()


# --------------------------------------------------------------------------
# SIP message helpers
# --------------------------------------------------------------------------

@dataclass
class SipMessage:
    start_line: str
    headers: Dict[str, str] = field(default_factory=dict)  # lower-case name -> value
    body: str = ""
    method: str = ""          # request method, empty for responses
    status_code: int = 0      # response code, 0 for requests
    request_uri: str = ""

    def header(self, name: str, default: str = "") -> str:
        return self.headers.get(name.lower(), default)


def parse_sip_message(data: bytes) -> Optional[SipMessage]:
    """Parse one SIP message (request or response) from raw bytes."""
    if not data or len(data) > MAX_PACKET_BYTES:
        return None
    try:
        text = data.decode("utf-8", errors="replace")
    except Exception:
        return None
    head, _, body = text.partition("\r\n\r\n")
    if not head:
        head, _, body = text.partition("\n\n")
    lines = [ln.rstrip("\r") for ln in head.split("\n") if ln.strip()]
    if not lines or len(lines) > MAX_HEADER_LINES:
        return None
    if any(len(ln) > MAX_HEADER_LINE for ln in lines):
        return None
    if len(body) > MAX_BODY_CHARS:
        return None
    msg = SipMessage(start_line=lines[0].strip(), body=body)
    parts = msg.start_line.split(" ", 2)
    if msg.start_line.upper().startswith("SIP/"):
        try:
            msg.status_code = int(parts[1])
        except (IndexError, ValueError):
            return None
        if not 100 <= msg.status_code <= 699:
            return None
    elif len(parts) >= 2:
        msg.method = parts[0].upper()
        msg.request_uri = parts[1]
        if not _METHOD_RE.match(msg.method):
            return None
        if len(msg.request_uri) > 512 or any(ord(c) < 0x21 for c in msg.request_uri):
            return None
        if len(parts) >= 3 and parts[2].strip().upper() != "SIP/2.0":
            return None
    else:
        return None
    last_name = None
    for ln in lines[1:]:
        if ln[:1] in (" ", "\t") and last_name:  # folded header
            if last_name in _SINGLETON_HEADERS:
                continue  # never let folding rewrite a security header
            msg.headers[last_name] = _sanitize_header_value(
                msg.headers[last_name] + " " + ln.strip())
            continue
        if ":" not in ln:
            continue
        name, value = ln.split(":", 1)
        last_name = name.strip().lower()
        if not re.match(r"^[a-z0-9-]{1,64}$", last_name):
            last_name = None
            continue
        # Compact forms
        last_name = {"f": "from", "t": "to", "i": "call-id", "v": "via",
                     "l": "content-length", "c": "content-type",
                     "m": "contact", "s": "subject"}.get(last_name, last_name)
        if last_name in _SINGLETON_HEADERS and last_name in msg.headers:
            continue  # first occurrence wins; duplicates are a smuggling vector
        msg.headers[last_name] = _sanitize_header_value(value)
    # Reject absurd Content-Length claims outright.
    cl = msg.headers.get("content-length", "")
    if cl:
        try:
            if int(cl) < 0 or int(cl) > MAX_BODY_CHARS * 4:
                return None
        except ValueError:
            return None
    return msg


_SINGLETON_HEADERS = {"from", "to", "call-id", "cseq", "authorization",
                      "content-length", "expires", "contact"}


def sip_uri_user(uri: str) -> str:
    """Extract user part from sip:USER@host (angle brackets tolerated)."""
    m = re.search(r"sips?:([^@;>\s]+)@", uri or "")
    return m.group(1) if m else ""


def _tag_of(header_value: str) -> str:
    m = re.search(r"tag=([^;\s>]+)", header_value or "")
    return m.group(1) if m else ""


def md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def parse_digest_params(auth_header: str) -> Dict[str, str]:
    return dict(re.findall(r'(\w+)="?([^",]+)"?', auth_header or ""))


def verify_digest(auth_header: str, method: str, password: str,
                  expected_realm: str = "") -> bool:
    """Verify a SIP Digest Authorization header against the password.

    The caller is responsible for checking that ``nonce`` was actually
    issued by this server, is unexpired and is bound to this device/IP
    (otherwise a captured Authorization header replays forever).
    """
    params = parse_digest_params(auth_header)
    user = params.get("username", "")
    realm = params.get("realm", "")
    nonce = params.get("nonce", "")
    uri = params.get("uri", "")
    response = params.get("response", "")
    if not (user and nonce and uri and response):
        return False
    if expected_realm and realm != expected_realm:
        return False
    if not uri.lower().startswith(("sip:", "sips:")) or len(uri) > 512:
        return False
    if params.get("algorithm", "MD5").upper() != "MD5":
        return False
    ha1 = md5_hex(f"{user}:{realm}:{password}")
    ha2 = md5_hex(f"{method}:{uri}")
    qop = params.get("qop", "")
    if qop:
        if qop != "auth" or not params.get("cnonce") or not params.get("nc"):
            return False
        expected = md5_hex(
            f"{ha1}:{nonce}:{params['nc']}:{params['cnonce']}:{qop}:{ha2}")
    else:
        expected = md5_hex(f"{ha1}:{nonce}:{ha2}")
    return secrets.compare_digest(expected, response.lower())


def build_digest_response(username: str, password: str, realm: str,
                          nonce: str, method: str, uri: str) -> str:
    ha1 = md5_hex(f"{username}:{realm}:{password}")
    ha2 = md5_hex(f"{method}:{uri}")
    return md5_hex(f"{ha1}:{nonce}:{ha2}")


# --------------------------------------------------------------------------
# MANSCDP XML helpers
# --------------------------------------------------------------------------

def _safe_xml_root(body: str):
    """Parse MANSCDP XML, refusing DTDs/entities (billion-laughs / XXE).

    MANSCDP never needs a DOCTYPE; ElementTree does not fetch external
    entities but internal entity expansion is still a memory DoS vector.
    """
    if not body or len(body) > MAX_BODY_CHARS:
        return None
    lowered = body.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        logger.warning("GB28181 拒绝带 DOCTYPE/ENTITY 的 XML 报文")
        return None
    try:
        return ET.fromstring(body.strip())
    except ET.ParseError:
        return None


def parse_catalog_xml(body: str) -> Tuple[str, List[Dict[str, str]]]:
    """Parse a Catalog response MESSAGE body -> (device_id, channel items)."""
    device_id = ""
    items: List[Dict[str, str]] = []
    root = _safe_xml_root(body)
    if root is None:
        return device_id, items
    device_id = (root.findtext("DeviceID") or "").strip()[:64]
    device_list = root.find("DeviceList")
    if device_list is None:
        return device_id, items
    for item in device_list.findall("Item")[:MAX_CATALOG_ITEMS]:
        entry = {}
        for child in list(item)[:64]:
            if isinstance(child.tag, str):
                entry[child.tag[:64]] = (child.text or "").strip()[:256]
        # Channel IDs end up in SIP Request-URIs/SDP/XML: validate strictly.
        if valid_gb_id(entry.get("DeviceID", "")):
            items.append(entry)
    return device_id, items


def parse_manscdp_cmd(body: str) -> Tuple[str, str]:
    """Return (CmdType, DeviceID) from a MANSCDP XML body."""
    root = _safe_xml_root(body)
    if root is None:
        return "", ""
    return ((root.findtext("CmdType") or "").strip()[:64],
            (root.findtext("DeviceID") or "").strip()[:64])


# PTZ command bits (GB28181 PTZCmd byte 3)
PTZ_RIGHT, PTZ_LEFT, PTZ_DOWN, PTZ_UP = 0x01, 0x02, 0x04, 0x08
PTZ_ZOOM_IN, PTZ_ZOOM_OUT = 0x10, 0x20
PTZ_FOCUS_NEAR, PTZ_FOCUS_FAR = 0x40, 0x80


def build_ptz_cmd(cmd_bits: int, h_speed: int = 0, v_speed: int = 0,
                  zoom_speed: int = 0) -> str:
    """Encode an 8-byte PTZCmd as 16 hex chars (A5 0F 01 cmd hs vs zs sum)."""
    def clamp(v):
        return max(0, min(255, int(v)))
    data = [0xA5, 0x0F, 0x01, cmd_bits & 0xFF, clamp(h_speed),
            clamp(v_speed), clamp(zoom_speed)]
    data.append(sum(data) & 0xFF)
    return "".join(f"{b:02X}" for b in data)


# --------------------------------------------------------------------------
# Registry / session state
# --------------------------------------------------------------------------

@dataclass
class GBDevice:
    device_id: str
    addr: Tuple[str, int]
    contact_uri: str = ""
    registered_at: float = 0.0
    last_seen: float = 0.0
    online: bool = False
    channels: List[Dict[str, str]] = field(default_factory=list)
    catalog_event: threading.Event = field(default_factory=threading.Event)


@dataclass
class PlaySession:
    call_id: str
    device_id: str
    channel_id: str
    local_tag: str
    remote_tag: str = ""
    invite_cseq: int = 1
    rtp_port: int = 0
    forward_port: int = 0
    ssrc: str = ""
    established: threading.Event = field(default_factory=threading.Event)
    failed: bool = False
    forwarder: Optional["RtpForwarder"] = None
    device_addr: Tuple[str, int] = ("", 0)


class RtpForwarder:
    """Receive PS-over-RTP/UDP, strip RTP headers, forward PS payload locally."""

    def __init__(self, recv_port: int, forward_port: int,
                 expected_ip: str = ""):
        self.recv_port = recv_port
        self.forward_port = forward_port
        # Only the registered device may feed this forwarder; otherwise any
        # sender could inject arbitrary UDP payloads into the local VLC
        # port (or whatever else listens on forward_port).
        self.expected_ip = expected_ip or ""
        self.bytes_received = 0
        self.packets_received = 0
        self.packets_dropped = 0
        self._locked_source: Optional[Tuple[str, int]] = None
        self._locked_ssrc: Optional[bytes] = None
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def start(self) -> bool:
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # No SO_REUSEADDR: on Windows it lets another local process
            # steal/hijack the bound UDP port.
            self._sock.bind(("0.0.0.0", self.recv_port))
            self._sock.settimeout(0.5)
        except OSError as exc:
            logger.error(f"GB28181 RTP 接收端口 {self.recv_port} 绑定失败: {exc}")
            return False
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name=f"gb28181-rtp-{self.recv_port}")
        self._thread.start()
        return True

    @staticmethod
    def rtp_payload(packet: bytes) -> bytes:
        if len(packet) < 12:
            return b""
        if packet[0] >> 6 != 2:            # RTP version must be 2
            return b""
        if packet[1] & 0x7F != 96:         # PS/90000 payload type we offered
            return b""
        cc = packet[0] & 0x0F
        has_ext = bool(packet[0] & 0x10)
        offset = 12 + cc * 4
        if has_ext:
            if len(packet) < offset + 4:
                return b""
            ext_len = int.from_bytes(packet[offset + 2:offset + 4], "big")
            offset += 4 + ext_len * 4
        end = len(packet)
        if packet[0] & 0x20:               # padding bit: strip padding
            pad = packet[-1]
            if pad == 0 or pad > end - offset:
                return b""
            end -= pad
        return packet[offset:end] if offset < end else b""

    def _run(self):
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while not self._stop.is_set():
            try:
                data, src = self._sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if self.expected_ip and src[0] != self.expected_ip:
                self.packets_dropped += 1
                continue
            # TOFU-lock to the first valid stream (source addr + SSRC) so a
            # second sender on the same host/NAT cannot inject mid-stream.
            if self._locked_source is None:
                if len(data) >= 12 and self.rtp_payload(data):
                    self._locked_source = src
                    self._locked_ssrc = data[8:12]
            elif src != self._locked_source or data[8:12] != self._locked_ssrc:
                self.packets_dropped += 1
                continue
            payload = self.rtp_payload(data)
            if payload:
                self.bytes_received += len(payload)
                self.packets_received += 1
                try:
                    out.sendto(payload, ("127.0.0.1", self.forward_port))
                except OSError:
                    pass
        out.close()

    def stop(self):
        self._stop.set()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None


# --------------------------------------------------------------------------
# SIP server
# --------------------------------------------------------------------------

class GB28181Server:
    """Platform-side GB28181 SIP UDP server."""

    def __init__(self, server_id: str = DEFAULT_SERVER_ID,
                 domain: str = DEFAULT_DOMAIN,
                 sip_port: int = DEFAULT_SIP_PORT,
                 password: str = "",
                 heartbeat_timeout: float = 180.0,
                 on_device_online: Optional[Callable[[GBDevice], None]] = None,
                 on_device_offline: Optional[Callable[[GBDevice], None]] = None):
        self.server_id = server_id if valid_gb_id(server_id) else DEFAULT_SERVER_ID
        domain = domain or (server_id[:10] if len(server_id) >= 10 else DEFAULT_DOMAIN)
        self.domain = domain if valid_gb_id(domain) else DEFAULT_DOMAIN
        self.sip_port = int(sip_port)
        if not 1 <= self.sip_port <= 65535:
            raise ValueError(f"invalid SIP port: {sip_port!r}")
        self.password = password or ""
        self.heartbeat_timeout = max(0.5, min(3600.0, float(heartbeat_timeout)))
        self._nonces: Dict[str, Tuple[str, str, float]] = {}  # nonce->(dev,ip,exp)
        self._rate: Dict[str, List[float]] = {}
        self.on_device_online = on_device_online
        self.on_device_offline = on_device_offline
        self.devices: Dict[str, GBDevice] = {}
        self.sessions: Dict[str, PlaySession] = {}
        self._lock = threading.RLock()
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._watchdog: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._sn = 0
        self.local_ip = self._detect_local_ip()

    @staticmethod
    def _detect_local_ip() -> str:
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.connect(("8.8.8.8", 80))
            ip = probe.getsockname()[0]
            probe.close()
            return ip
        except OSError:
            return "127.0.0.1"

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> bool:
        if self._sock is not None:
            return True
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # No SO_REUSEADDR (Windows port-hijack semantics, see RTP note).
            self._sock.bind(("0.0.0.0", self.sip_port))
            self._sock.settimeout(0.5)
        except OSError as exc:
            logger.error(f"GB28181 SIP 端口 {self.sip_port} 绑定失败: {exc}")
            self._sock = None
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._recv_loop, daemon=True,
                                        name="gb28181-sip")
        self._thread.start()
        self._watchdog = threading.Thread(target=self._watchdog_loop, daemon=True,
                                          name="gb28181-watchdog")
        self._watchdog.start()
        logger.info(f"GB28181 SIP 服务器已启动 udp/{self.sip_port} "
                    f"server_id={self.server_id} domain={self.domain} "
                    f"鉴权={'开启' if self.password else '关闭(默认接受)'}")
        return True

    def stop(self):
        self._stop.set()
        for session in list(self.sessions.values()):
            if session.forwarder:
                session.forwarder.stop()
        self.sessions.clear()
        if self._sock:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None
        for thread in (self._thread, self._watchdog):
            if thread is not None and thread is not threading.current_thread():
                thread.join(timeout=1.0)
        self._thread = self._watchdog = None

    # -- abuse controls ------------------------------------------------------
    def _rate_limited(self, ip: str) -> bool:
        """Sliding-window cap for unauthenticated/unknown-source requests,
        so spoofed-source floods cannot turn us into a reflector or exhaust
        nonce/device state."""
        now = time.time()
        with self._lock:
            if len(self._rate) > 4096:
                self._rate = {k: v for k, v in self._rate.items()
                              if v and now - v[-1] < 60}
            hits = [t for t in self._rate.get(ip, []) if now - t < 60]
            hits.append(now)
            self._rate[ip] = hits
            return len(hits) > RATE_LIMIT_PER_MINUTE

    def _issue_nonce(self, device_id: str, ip: str) -> str:
        nonce = secrets.token_hex(16)
        now = time.time()
        with self._lock:
            if len(self._nonces) >= MAX_NONCES:
                self._nonces = {k: v for k, v in self._nonces.items()
                                if v[2] > now}
                while len(self._nonces) >= MAX_NONCES:
                    self._nonces.pop(next(iter(self._nonces)), None)
            self._nonces[nonce] = (device_id, ip, now + NONCE_TTL_SECONDS)
        return nonce

    def _nonce_valid(self, nonce: str, device_id: str, ip: str) -> bool:
        with self._lock:
            entry = self._nonces.get(nonce)
            if entry is None:
                return False
            dev, bound_ip, expiry = entry
            if expiry <= time.time():
                self._nonces.pop(nonce, None)
                return False
            return dev == device_id and bound_ip == ip

    # -- sending -----------------------------------------------------------
    def _send(self, text: str, addr: Tuple[str, int]):
        if self._sock is None:
            return
        try:
            self._sock.sendto(text.encode("utf-8"), addr)
        except OSError as exc:
            logger.warning(f"GB28181 SIP 发送失败 -> {addr}: {exc}")

    def _next_sn(self) -> int:
        with self._lock:
            self._sn += 1
            return self._sn

    def _response(self, req: SipMessage, code: int, reason: str,
                  extra_headers: Optional[List[str]] = None) -> str:
        to_header = _sanitize_header_value(req.header("to"))
        if "tag=" not in to_header:
            to_header += f";tag={secrets.token_hex(4)}"
        lines = [f"SIP/2.0 {code} {reason}",
                 f"Via: {_sanitize_header_value(req.header('via'))}",
                 f"From: {_sanitize_header_value(req.header('from'))}",
                 f"To: {to_header}",
                 f"Call-ID: {_sanitize_header_value(req.header('call-id'))}",
                 f"CSeq: {_sanitize_header_value(req.header('cseq'))}"]
        if extra_headers:
            lines.extend(extra_headers)
        lines.append("Content-Length: 0")
        return "\r\n".join(lines) + "\r\n\r\n"

    # -- receive loop --------------------------------------------------------
    def _recv_loop(self):
        while not self._stop.is_set():
            try:
                data, addr = self._sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                msg = parse_sip_message(data)
                if msg is None:
                    continue
                self._dispatch(msg, addr)
            except Exception as exc:  # never let one packet kill the server
                logger.exception(f"GB28181 处理 SIP 报文异常: {exc}")

    def _dispatch(self, msg: SipMessage, addr: Tuple[str, int]):
        if msg.status_code:  # response to our INVITE/BYE/MESSAGE
            self._handle_response(msg, addr)
            return
        handler = {
            "REGISTER": self._handle_register,
            "MESSAGE": self._handle_message,
            "BYE": self._handle_bye,
            "ACK": lambda m, a: None,
        }.get(msg.method)
        if handler:
            handler(msg, addr)
        elif not self._rate_limited(addr[0]):
            self._send(self._response(msg, 405, "Method Not Allowed"), addr)

    # -- REGISTER ------------------------------------------------------------
    def _handle_register(self, msg: SipMessage, addr: Tuple[str, int]):
        device_id = sip_uri_user(msg.header("from")) or sip_uri_user(msg.request_uri)
        if not valid_gb_id(device_id):
            if not self._rate_limited(addr[0]):
                self._send(self._response(msg, 400, "Bad Request"), addr)
            return
        expires = msg.header("expires")
        if not expires:
            m = re.search(r"expires=(\d+)", msg.header("contact"))
            expires = m.group(1) if m else "3600"
        try:
            expires_val = int(expires)
        except ValueError:
            expires_val = 3600
        expires_val = max(0, min(86400, expires_val))

        # Authenticate deregistration (expires=0) too: otherwise anyone who
        # knows a device ID can kick it offline with one spoofed packet.
        if self.password:
            auth = msg.header("authorization")
            nonce = parse_digest_params(auth).get("nonce", "") if auth else ""
            if (not auth or not self._nonce_valid(nonce, device_id, addr[0])
                    or not verify_digest(auth, "REGISTER", self.password,
                                         expected_realm=self.domain)):
                if self._rate_limited(addr[0]):
                    return
                challenge = (f'WWW-Authenticate: Digest realm="{self.domain}", '
                             f'nonce="{self._issue_nonce(device_id, addr[0])}", '
                             f'algorithm=MD5')
                self._send(self._response(msg, 401, "Unauthorized", [challenge]), addr)
                logger.info(f"GB28181 设备 {device_id} 注册需鉴权, 已下发 401 挑战")
                return

        date_header = "Date: " + datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        callback = None
        with self._lock:
            if expires_val == 0:
                dev = self.devices.get(device_id)
                if dev and dev.online:
                    dev.online = False
                    logger.info(f"GB28181 设备 {device_id} 注销下线")
                    callback = (self.on_device_offline, dev)
            else:
                dev = self.devices.get(device_id)
                is_new = dev is None or not dev.online
                if dev is None:
                    if len(self.devices) >= MAX_DEVICES:
                        offline = [d for d in self.devices.values()
                                   if not d.online]
                        if not offline:
                            self._send(self._response(
                                msg, 503, "Service Unavailable"), addr)
                            return
                        oldest = min(offline, key=lambda d: d.last_seen)
                        del self.devices[oldest.device_id]
                    dev = GBDevice(device_id=device_id, addr=addr)
                    self.devices[device_id] = dev
                dev.addr = addr
                dev.contact_uri = msg.header("contact")
                dev.registered_at = time.time()
                dev.last_seen = time.time()
                dev.online = True
                if is_new:
                    callback = (self.on_device_online, dev)
        self._send(self._response(msg, 200, "OK",
                                  [date_header, f"Expires: {expires_val}"]), addr)
        if expires_val > 0:
            logger.info(f"GB28181 设备注册成功 {device_id} from {addr[0]}:{addr[1]}")
        if callback and callback[0]:
            callback[0](callback[1])

    # -- MESSAGE (Keepalive / Catalog response / alarms) ---------------------
    def _handle_message(self, msg: SipMessage, addr: Tuple[str, int]):
        cmd, device_id = parse_manscdp_cmd(msg.body)
        from_id = sip_uri_user(msg.header("from"))
        if not device_id:
            device_id = from_id
        # MESSAGE carries no Digest auth in GB28181, so bind it to the
        # registration: only a registered device, from its registered IP,
        # may keep itself alive or publish a catalog.  Previously any
        # sender could create/hijack a device entry (addr + catalog) with
        # one unauthenticated MESSAGE, bypassing REGISTER auth entirely.
        with self._lock:
            dev = self.devices.get(device_id) if valid_gb_id(device_id) else None
        if (dev is None or not dev.online or dev.addr[0] != addr[0]
                or (from_id and from_id != device_id)):
            if not self._rate_limited(addr[0]):
                self._send(self._response(msg, 403, "Forbidden"), addr)
            logger.warning(f"GB28181 拒绝未注册/来源不符的 MESSAGE "
                           f"device={device_id!r} from {addr[0]}:{addr[1]}")
            return
        self._send(self._response(msg, 200, "OK"), addr)
        came_online = False
        with self._lock:
            dev.addr = (dev.addr[0], addr[1])  # port may roam, IP may not
            dev.last_seen = time.time()
            if not dev.online:
                dev.online = True
                came_online = True
        if came_online:
            logger.info(f"GB28181 设备 {device_id} 心跳恢复上线")
            if self.on_device_online:
                self.on_device_online(dev)
        if cmd == "Catalog":
            _, items = parse_catalog_xml(msg.body)
            with self._lock:
                known = {c["DeviceID"]: c for c in dev.channels}
                for item in items:
                    if len(known) >= MAX_CHANNELS_PER_DEVICE \
                            and item["DeviceID"] not in known:
                        break
                    known[item["DeviceID"]] = item
                dev.channels = list(known.values())
                dev.catalog_event.set()
            logger.info(f"GB28181 设备 {device_id} 目录更新: {len(items)} 个通道")
        elif cmd == "Keepalive":
            logger.debug(f"GB28181 心跳 {device_id}")
        elif cmd:
            logger.info(f"GB28181 MESSAGE CmdType={cmd[:32]!r} device={device_id}")

    # -- responses to our requests -------------------------------------------
    def _handle_response(self, msg: SipMessage, addr: Tuple[str, int]):
        call_id = msg.header("call-id")
        cseq_parts = msg.header("cseq").split(" ")
        cseq_method = cseq_parts[-1].upper()
        session = self.sessions.get(call_id)
        if session is None:
            return
        # Only the invited device may answer its INVITE/BYE.
        if session.device_addr and addr[0] != session.device_addr[0]:
            logger.warning(f"GB28181 忽略来源不符的 SIP 响应 call-id={call_id!r} "
                           f"from {addr[0]}")
            return
        try:
            cseq_num = int(cseq_parts[0])
        except (IndexError, ValueError):
            return
        expected_cseq = (session.invite_cseq if cseq_method == "INVITE"
                         else session.invite_cseq + 1)
        if cseq_num != expected_cseq:
            return
        if cseq_method == "INVITE":
            if msg.status_code == 200:
                tag = _tag_of(msg.header("to"))
                session.remote_tag = tag if _TAG_RE.match(tag) else ""
                self._send(self._build_ack(session), addr)
                session.established.set()
                logger.info(f"GB28181 点播建立 通道 {session.channel_id} "
                            f"RTP->{session.rtp_port} 转发->{session.forward_port}")
            elif msg.status_code >= 400:
                session.failed = True
                session.established.set()
                logger.warning(f"GB28181 INVITE 被拒绝 通道 {session.channel_id} "
                               f"code={msg.status_code}")
        elif cseq_method == "BYE":
            self.sessions.pop(call_id, None)

    def _handle_bye(self, msg: SipMessage, addr: Tuple[str, int]):
        session = self.sessions.get(msg.header("call-id"))
        if session is None or (session.device_addr
                               and addr[0] != session.device_addr[0]):
            if not self._rate_limited(addr[0]):
                self._send(self._response(msg, 481, "Call Leg Does Not Exist"),
                           addr)
            return
        self._send(self._response(msg, 200, "OK"), addr)
        self.sessions.pop(session.call_id, None)
        if session.forwarder:
            session.forwarder.stop()
        logger.info(f"GB28181 设备主动 BYE call-id={session.call_id}")

    # -- watchdog --------------------------------------------------------------
    def _watchdog_loop(self):
        while not self._stop.wait(5):
            now = time.time()
            with self._lock:
                stale = [d for d in self.devices.values()
                         if d.online and now - d.last_seen > self.heartbeat_timeout]
                for dev in stale:
                    dev.online = False
            for dev in stale:
                logger.warning(f"GB28181 设备 {dev.device_id} 心跳超时下线 "
                               f"({self.heartbeat_timeout:.0f}s 无心跳)")
                if self.on_device_offline:
                    self.on_device_offline(dev)

    # -- outbound requests -------------------------------------------------------
    def _request_headers(self, method: str, target_id: str,
                         call_id: str, cseq: int, tag: str) -> List[str]:
        branch = "z9hG4bK" + secrets.token_hex(6)
        return [
            f"{method} sip:{target_id}@{self.domain} SIP/2.0",
            f"Via: SIP/2.0/UDP {self.local_ip}:{self.sip_port};rport;branch={branch}",
            f"From: <sip:{self.server_id}@{self.domain}>;tag={tag}",
            f"To: <sip:{target_id}@{self.domain}>",
            f"Call-ID: {call_id}",
            f"CSeq: {cseq} {method}",
            f"Contact: <sip:{self.server_id}@{self.local_ip}:{self.sip_port}>",
            "Max-Forwards: 70",
        ]

    def query_catalog(self, device_id: str) -> bool:
        if not valid_gb_id(device_id):
            return False
        dev = self.devices.get(device_id)
        if dev is None or not dev.online:
            return False
        dev.catalog_event.clear()
        body = ('<?xml version="1.0" encoding="GB2312"?>\r\n'
                "<Query>\r\n<CmdType>Catalog</CmdType>\r\n"
                f"<SN>{self._next_sn()}</SN>\r\n"
                f"<DeviceID>{device_id}</DeviceID>\r\n</Query>\r\n")
        lines = self._request_headers("MESSAGE", device_id,
                                      secrets.token_hex(8), 1, secrets.token_hex(4))
        lines += ["Content-Type: Application/MANSCDP+xml",
                  f"Content-Length: {len(body.encode('utf-8'))}"]
        self._send("\r\n".join(lines) + "\r\n\r\n" + body, dev.addr)
        logger.info(f"GB28181 已下发 Catalog 查询 -> {device_id}")
        return True

    def build_invite(self, device_id: str, channel_id: str, rtp_port: int,
                     ssrc: str, call_id: str, tag: str) -> str:
        """Build the INVITE request text (exported for tests/inspection)."""
        if not (valid_gb_id(device_id) and valid_gb_id(channel_id)):
            raise ValueError("invalid GB28181 device/channel id")
        if not (1 <= int(rtp_port) <= 65535) or not re.match(r"^\d{1,20}$", ssrc):
            raise ValueError("invalid RTP port/SSRC")
        sdp = "\r\n".join([
            "v=0",
            f"o={channel_id} 0 0 IN IP4 {self.local_ip}",
            "s=Play",
            f"c=IN IP4 {self.local_ip}",
            "t=0 0",
            f"m=video {rtp_port} RTP/AVP 96",
            "a=recvonly",
            "a=rtpmap:96 PS/90000",
            f"y={ssrc}",
            "f=v/////a///",
        ]) + "\r\n"
        lines = self._request_headers("INVITE", channel_id, call_id, 1, tag)
        lines += [
            f"Subject: {channel_id}:{ssrc},{self.server_id}:0",
            "Content-Type: APPLICATION/SDP",
            f"Content-Length: {len(sdp.encode('utf-8'))}",
        ]
        return "\r\n".join(lines) + "\r\n\r\n" + sdp

    def invite_play(self, device_id: str, channel_id: str, rtp_port: int,
                    forward_port: int, timeout: float = 8.0) -> Optional[PlaySession]:
        if not (valid_gb_id(device_id) and valid_gb_id(channel_id)):
            logger.warning("GB28181 点播失败: 设备/通道 ID 不合法")
            return None
        if not (1024 <= int(rtp_port) <= 65535
                and 1024 <= int(forward_port) <= 65535
                and int(rtp_port) != int(forward_port)):
            logger.warning(f"GB28181 点播失败: RTP/转发端口不合法 "
                           f"{rtp_port}/{forward_port}")
            return None
        timeout = max(0.5, min(30.0, float(timeout)))
        with self._lock:
            if len(self.sessions) >= MAX_SESSIONS:
                logger.warning("GB28181 点播失败: 并发会话已达上限")
                return None
        dev = self.devices.get(device_id)
        if dev is None or not dev.online:
            logger.warning(f"GB28181 点播失败: 设备 {device_id} 未注册/离线")
            return None
        call_id = secrets.token_hex(8)
        tag = secrets.token_hex(4)
        ssrc = "0" + f"{secrets.randbelow(999999999):09d}"
        session = PlaySession(call_id=call_id, device_id=device_id,
                              channel_id=channel_id, local_tag=tag,
                              rtp_port=rtp_port, forward_port=forward_port,
                              ssrc=ssrc, device_addr=dev.addr)
        forwarder = RtpForwarder(rtp_port, forward_port, expected_ip=dev.addr[0])
        if not forwarder.start():
            return None
        session.forwarder = forwarder
        with self._lock:
            self.sessions[call_id] = session
        self._send(self.build_invite(device_id, channel_id, rtp_port, ssrc,
                                     call_id, tag), dev.addr)
        if not session.established.wait(timeout) or session.failed:
            logger.warning(f"GB28181 INVITE 超时/失败 通道 {channel_id}")
            forwarder.stop()
            with self._lock:
                self.sessions.pop(call_id, None)
            return None
        return session

    def _build_ack(self, session: PlaySession) -> str:
        lines = self._request_headers("ACK", session.channel_id,
                                      session.call_id, session.invite_cseq,
                                      session.local_tag)
        # ACK To must carry the remote tag
        lines[3] = (f"To: <sip:{session.channel_id}@{self.domain}>"
                    + (f";tag={session.remote_tag}" if session.remote_tag else ""))
        lines.append("Content-Length: 0")
        return "\r\n".join(lines) + "\r\n\r\n"

    def bye(self, session: PlaySession) -> bool:
        lines = self._request_headers("BYE", session.channel_id, session.call_id,
                                      session.invite_cseq + 1, session.local_tag)
        lines[3] = (f"To: <sip:{session.channel_id}@{self.domain}>"
                    + (f";tag={session.remote_tag}" if session.remote_tag else ""))
        lines.append("Content-Length: 0")
        self._send("\r\n".join(lines) + "\r\n\r\n", session.device_addr)
        if session.forwarder:
            session.forwarder.stop()
        with self._lock:
            self.sessions.pop(session.call_id, None)
        logger.info(f"GB28181 已发送 BYE 通道 {session.channel_id}")
        return True

    def ptz_control(self, device_id: str, channel_id: str, cmd_bits: int,
                    h_speed: int = 0, v_speed: int = 0,
                    zoom_speed: int = 0) -> bool:
        if not (valid_gb_id(device_id) and valid_gb_id(channel_id)):
            return False
        dev = self.devices.get(device_id)
        if dev is None or not dev.online:
            return False
        ptz_cmd = build_ptz_cmd(cmd_bits, h_speed, v_speed, zoom_speed)
        body = ('<?xml version="1.0" encoding="GB2312"?>\r\n'
                "<Control>\r\n<CmdType>DeviceControl</CmdType>\r\n"
                f"<SN>{self._next_sn()}</SN>\r\n"
                f"<DeviceID>{channel_id}</DeviceID>\r\n"
                f"<PTZCmd>{ptz_cmd}</PTZCmd>\r\n</Control>\r\n")
        lines = self._request_headers("MESSAGE", channel_id,
                                      secrets.token_hex(8), 1, secrets.token_hex(4))
        lines += ["Content-Type: Application/MANSCDP+xml",
                  f"Content-Length: {len(body.encode('utf-8'))}"]
        self._send("\r\n".join(lines) + "\r\n\r\n" + body, dev.addr)
        logger.info(f"GB28181 PTZ -> {channel_id} PTZCmd={ptz_cmd}")
        return True

    def get_device(self, device_id: str) -> Optional[GBDevice]:
        return self.devices.get(device_id)

    def wait_registered(self, device_id: str, timeout: float) -> bool:
        deadline = time.time() + timeout
        while time.time() < deadline:
            dev = self.devices.get(device_id)
            if dev is not None and dev.online:
                return True
            time.sleep(0.1)
        dev = self.devices.get(device_id)
        return bool(dev and dev.online)
