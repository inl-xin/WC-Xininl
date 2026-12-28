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
    try:
        text = data.decode("utf-8", errors="replace")
    except Exception:
        return None
    head, _, body = text.partition("\r\n\r\n")
    if not head:
        head, _, body = text.partition("\n\n")
    lines = [ln.rstrip("\r") for ln in head.split("\n") if ln.strip()]
    if not lines:
        return None
    msg = SipMessage(start_line=lines[0].strip(), body=body)
    parts = msg.start_line.split(" ", 2)
    if msg.start_line.upper().startswith("SIP/"):
        try:
            msg.status_code = int(parts[1])
        except (IndexError, ValueError):
            return None
    elif len(parts) >= 2:
        msg.method = parts[0].upper()
        msg.request_uri = parts[1]
    last_name = None
    for ln in lines[1:]:
        if ln[:1] in (" ", "\t") and last_name:  # folded header
            msg.headers[last_name] += " " + ln.strip()
            continue
        if ":" not in ln:
            continue
        name, value = ln.split(":", 1)
        last_name = name.strip().lower()
        # Compact forms
        last_name = {"f": "from", "t": "to", "i": "call-id", "v": "via",
                     "l": "content-length", "c": "content-type",
                     "m": "contact", "s": "subject"}.get(last_name, last_name)
        msg.headers[last_name] = value.strip()
    return msg


def sip_uri_user(uri: str) -> str:
    """Extract user part from sip:USER@host (angle brackets tolerated)."""
    m = re.search(r"sips?:([^@;>\s]+)@", uri or "")
    return m.group(1) if m else ""


def _tag_of(header_value: str) -> str:
    m = re.search(r"tag=([^;\s>]+)", header_value or "")
    return m.group(1) if m else ""


def md5_hex(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def verify_digest(auth_header: str, method: str, password: str) -> bool:
    """Verify a SIP Digest Authorization header against the password."""
    params = dict(re.findall(r'(\w+)="?([^",]+)"?', auth_header or ""))
    user = params.get("username", "")
    realm = params.get("realm", "")
    nonce = params.get("nonce", "")
    uri = params.get("uri", "")
    response = params.get("response", "")
    if not (user and nonce and uri and response):
        return False
    ha1 = md5_hex(f"{user}:{realm}:{password}")
    ha2 = md5_hex(f"{method}:{uri}")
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

def parse_catalog_xml(body: str) -> Tuple[str, List[Dict[str, str]]]:
    """Parse a Catalog response MESSAGE body -> (device_id, channel items)."""
    device_id = ""
    items: List[Dict[str, str]] = []
    try:
        root = ET.fromstring(body.strip())
    except ET.ParseError:
        return device_id, items
    device_id = (root.findtext("DeviceID") or "").strip()
    device_list = root.find("DeviceList")
    if device_list is None:
        return device_id, items
    for item in device_list.findall("Item"):
        entry = {}
        for child in item:
            entry[child.tag] = (child.text or "").strip()
        if entry.get("DeviceID"):
            items.append(entry)
    return device_id, items


def parse_manscdp_cmd(body: str) -> Tuple[str, str]:
    """Return (CmdType, DeviceID) from a MANSCDP XML body."""
    try:
        root = ET.fromstring(body.strip())
    except ET.ParseError:
        return "", ""
    return (root.findtext("CmdType") or "").strip(), (root.findtext("DeviceID") or "").strip()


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

    def __init__(self, recv_port: int, forward_port: int):
        self.recv_port = recv_port
        self.forward_port = forward_port
        self.bytes_received = 0
        self.packets_received = 0
        self._sock: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()

    def start(self) -> bool:
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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
        cc = packet[0] & 0x0F
        has_ext = bool(packet[0] & 0x10)
        offset = 12 + cc * 4
        if has_ext:
            if len(packet) < offset + 4:
                return b""
            ext_len = int.from_bytes(packet[offset + 2:offset + 4], "big")
            offset += 4 + ext_len * 4
        return packet[offset:] if offset < len(packet) else b""

    def _run(self):
        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while not self._stop.is_set():
            try:
                data, _ = self._sock.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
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
        self.server_id = server_id
        self.domain = domain or (server_id[:10] if len(server_id) >= 10 else DEFAULT_DOMAIN)
        self.sip_port = int(sip_port)
        self.password = password or ""
        self.heartbeat_timeout = float(heartbeat_timeout)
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
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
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
        to_header = req.header("to")
        if "tag=" not in to_header:
            to_header += f";tag={secrets.token_hex(4)}"
        lines = [f"SIP/2.0 {code} {reason}",
                 f"Via: {req.header('via')}",
                 f"From: {req.header('from')}",
                 f"To: {to_header}",
                 f"Call-ID: {req.header('call-id')}",
                 f"CSeq: {req.header('cseq')}"]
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
            msg = parse_sip_message(data)
            if msg is None:
                continue
            try:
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
        else:
            self._send(self._response(msg, 405, "Method Not Allowed"), addr)

    # -- REGISTER ------------------------------------------------------------
    def _handle_register(self, msg: SipMessage, addr: Tuple[str, int]):
        device_id = sip_uri_user(msg.header("from")) or sip_uri_user(msg.request_uri)
        if not device_id:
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

        if self.password and expires_val > 0:
            auth = msg.header("authorization")
            if not auth or not verify_digest(auth, "REGISTER", self.password):
                nonce = secrets.token_hex(16)
                challenge = (f'WWW-Authenticate: Digest realm="{self.domain}", '
                             f'nonce="{nonce}", algorithm=MD5')
                self._send(self._response(msg, 401, "Unauthorized", [challenge]), addr)
                logger.info(f"GB28181 设备 {device_id} 注册需鉴权, 已下发 401 挑战")
                return

        date_header = "Date: " + datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        self._send(self._response(msg, 200, "OK",
                                  [date_header, f"Expires: {expires_val}"]), addr)
        with self._lock:
            if expires_val == 0:
                dev = self.devices.get(device_id)
                if dev:
                    dev.online = False
                    logger.info(f"GB28181 设备 {device_id} 注销下线")
                    if self.on_device_offline:
                        self.on_device_offline(dev)
                return
            dev = self.devices.get(device_id)
            is_new = dev is None or not dev.online
            if dev is None:
                dev = GBDevice(device_id=device_id, addr=addr)
                self.devices[device_id] = dev
            dev.addr = addr
            dev.contact_uri = msg.header("contact")
            dev.registered_at = time.time()
            dev.last_seen = time.time()
            dev.online = True
        logger.info(f"GB28181 设备注册成功 {device_id} from {addr[0]}:{addr[1]}")
        if is_new and self.on_device_online:
            self.on_device_online(dev)

    # -- MESSAGE (Keepalive / Catalog response / alarms) ---------------------
    def _handle_message(self, msg: SipMessage, addr: Tuple[str, int]):
        cmd, device_id = parse_manscdp_cmd(msg.body)
        if not device_id:
            device_id = sip_uri_user(msg.header("from"))
        self._send(self._response(msg, 200, "OK"), addr)
        with self._lock:
            dev = self.devices.get(device_id)
            if dev is None and device_id:
                dev = GBDevice(device_id=device_id, addr=addr, online=True,
                               registered_at=time.time())
                self.devices[device_id] = dev
            if dev is not None:
                dev.addr = addr
                dev.last_seen = time.time()
                if not dev.online:
                    dev.online = True
                    logger.info(f"GB28181 设备 {device_id} 心跳恢复上线")
                    if self.on_device_online:
                        self.on_device_online(dev)
        if cmd == "Catalog":
            _, items = parse_catalog_xml(msg.body)
            with self._lock:
                if dev is not None:
                    # Merge: catalog may arrive in multiple MESSAGEs
                    known = {c["DeviceID"]: c for c in dev.channels}
                    for item in items:
                        known[item["DeviceID"]] = item
                    dev.channels = list(known.values())
                    dev.catalog_event.set()
            logger.info(f"GB28181 设备 {device_id} 目录更新: {len(items)} 个通道")
        elif cmd == "Keepalive":
            logger.debug(f"GB28181 心跳 {device_id}")
        elif cmd:
            logger.info(f"GB28181 MESSAGE CmdType={cmd} device={device_id}")

    # -- responses to our requests -------------------------------------------
    def _handle_response(self, msg: SipMessage, addr: Tuple[str, int]):
        call_id = msg.header("call-id")
        cseq_method = msg.header("cseq").split(" ")[-1].upper()
        session = self.sessions.get(call_id)
        if session is None:
            return
        if cseq_method == "INVITE":
            if msg.status_code == 200:
                session.remote_tag = _tag_of(msg.header("to"))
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
        self._send(self._response(msg, 200, "OK"), addr)
        session = self.sessions.pop(msg.header("call-id"), None)
        if session and session.forwarder:
            session.forwarder.stop()
        logger.info(f"GB28181 设备主动 BYE call-id={msg.header('call-id')}")

    # -- watchdog --------------------------------------------------------------
    def _watchdog_loop(self):
        while not self._stop.is_set():
            time.sleep(5)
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
        forwarder = RtpForwarder(rtp_port, forward_port)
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
