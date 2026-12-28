# -*- coding: utf-8 -*-
"""GB28181 adapter tests with a local simulated SIP device (no real hardware)."""
import os
import re
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from core.base_adapter import DeviceInfo, ProtocolType, PTZCommand
from adapters.gb28181.sip_server import (
    GB28181Server, build_ptz_cmd, build_digest_response, parse_catalog_xml,
    parse_sip_message, PTZ_UP, PTZ_RIGHT,
)
from adapters.gb28181.adapter import GB28181Adapter
from adapters.factory import create_device_adapter

DEVICE_ID = "34020000001320000001"
CHANNEL_ID = "34020000001310000001"
DOMAIN = "3402000000"
PASSWORD = "gbtest123"


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class FakeGBDevice:
    """Minimal GB28181 device: REGISTER / Keepalive / Catalog / INVITE / PTZ."""

    def __init__(self, server_port):
        self.server_addr = ("127.0.0.1", server_port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(3)
        self.received = []          # raw texts received from server
        self.invite = None
        self.ptz_bodies = []
        self.bye_received = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()
        self.sock.close()

    def _send(self, text):
        self.sock.sendto(text.encode(), self.server_addr)

    def _request(self, method, target, body="", ctype="", extra=None, cseq=1):
        lines = [
            f"{method} sip:{target}@{DOMAIN} SIP/2.0",
            f"Via: SIP/2.0/UDP 127.0.0.1:{self.sock.getsockname()[1]};rport;branch=z9hG4bKtest{cseq}",
            f"From: <sip:{DEVICE_ID}@{DOMAIN}>;tag=devtag1",
            f"To: <sip:{target}@{DOMAIN}>",
            f"Call-ID: fakecall{cseq}@127.0.0.1",
            f"CSeq: {cseq} {method}",
            f"Contact: <sip:{DEVICE_ID}@127.0.0.1:{self.sock.getsockname()[1]}>",
            "Max-Forwards: 70",
        ]
        if extra:
            lines += extra
        if ctype:
            lines.append(f"Content-Type: {ctype}")
        lines.append(f"Content-Length: {len(body.encode())}")
        return "\r\n".join(lines) + "\r\n\r\n" + body

    def register(self, password=PASSWORD):
        """REGISTER, answer the 401 digest challenge if one comes."""
        self._send(self._request("REGISTER", DOMAIN,
                                 extra=["Expires: 3600"], cseq=1))
        time.sleep(0.3)
        challenge = next((t for t in self.received if "401" in t.splitlines()[0]), None)
        if challenge:
            nonce = re.search(r'nonce="([^"]+)"', challenge).group(1)
            uri = f"sip:{DOMAIN}"
            response = build_digest_response(DEVICE_ID, password, DOMAIN,
                                             nonce, "REGISTER", uri)
            auth = (f'Authorization: Digest username="{DEVICE_ID}", realm="{DOMAIN}", '
                    f'nonce="{nonce}", uri="{uri}", response="{response}", algorithm=MD5')
            self._send(self._request("REGISTER", DOMAIN,
                                     extra=["Expires: 3600", auth], cseq=2))
            time.sleep(0.3)

    def keepalive(self):
        body = ('<?xml version="1.0"?>\r\n<Notify>\r\n<CmdType>Keepalive</CmdType>\r\n'
                f"<SN>1</SN>\r\n<DeviceID>{DEVICE_ID}</DeviceID>\r\n"
                "<Status>OK</Status>\r\n</Notify>\r\n")
        self._send(self._request("MESSAGE", "34020000002000000001", body,
                                 "Application/MANSCDP+xml", cseq=3))

    def _loop(self):
        while not self._stop.is_set():
            try:
                data, addr = self.sock.recvfrom(65536)
            except (socket.timeout, OSError):
                continue
            text = data.decode("utf-8", errors="replace")
            self.received.append(text)
            msg = parse_sip_message(data)
            if msg is None or msg.status_code:
                continue
            if msg.method == "MESSAGE" and "<CmdType>Catalog</CmdType>" in msg.body:
                body = ('<?xml version="1.0" encoding="GB2312"?>\r\n<Response>\r\n'
                        "<CmdType>Catalog</CmdType>\r\n<SN>1</SN>\r\n"
                        f"<DeviceID>{DEVICE_ID}</DeviceID>\r\n"
                        "<SumNum>1</SumNum>\r\n<DeviceList Num=\"1\">\r\n<Item>\r\n"
                        f"<DeviceID>{CHANNEL_ID}</DeviceID>\r\n"
                        "<Name>大堂摄像机</Name>\r\n<Manufacturer>Hikvision</Manufacturer>\r\n"
                        "<Model>DS-2CD1234</Model>\r\n<Parental>0</Parental>\r\n"
                        "<Status>ON</Status>\r\n</Item>\r\n</DeviceList>\r\n</Response>\r\n")
                self._send(self._request("MESSAGE", "34020000002000000001", body,
                                         "Application/MANSCDP+xml", cseq=10))
                self._reply(msg, addr, 200)
            elif msg.method == "MESSAGE" and "PTZCmd" in msg.body:
                self.ptz_bodies.append(msg.body)
                self._reply(msg, addr, 200)
            elif msg.method == "INVITE":
                self.invite = msg
                sdp = ("v=0\r\n"
                       f"o={CHANNEL_ID} 0 0 IN IP4 127.0.0.1\r\n"
                       "s=Play\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\n"
                       "m=video 6000 RTP/AVP 96\r\na=sendonly\r\n"
                       "a=rtpmap:96 PS/90000\r\n")
                self._reply(msg, addr, 200, body=sdp, ctype="APPLICATION/SDP")
            elif msg.method == "BYE":
                self.bye_received.set()
                self._reply(msg, addr, 200)

    def _reply(self, req, addr, code, body="", ctype=""):
        to = req.header("to")
        if "tag=" not in to:
            to += ";tag=devtag2"
        lines = [f"SIP/2.0 {code} OK",
                 f"Via: {req.header('via')}",
                 f"From: {req.header('from')}",
                 f"To: {to}",
                 f"Call-ID: {req.header('call-id')}",
                 f"CSeq: {req.header('cseq')}"]
        if ctype:
            lines.append(f"Content-Type: {ctype}")
        lines.append(f"Content-Length: {len(body.encode())}")
        self.sock.sendto(("\r\n".join(lines) + "\r\n\r\n" + body).encode(), addr)


def make_adapter(sip_port, rtp_base):
    info = DeviceInfo(
        device_id="gb-test", name="国标测试设备", ip="127.0.0.1",
        port=sip_port, username=DEVICE_ID, password=PASSWORD,
        protocol=ProtocolType.GB28181,
        extra={"gb_device_id": DEVICE_ID, "gb_sip_port": sip_port,
               "gb_wait_register": 0.2, "gb_rtp_port_base": rtp_base,
               "gb_heartbeat_timeout": 2})
    return GB28181Adapter(info)


def test_ptz_cmd_encoding():
    # A5 0F 01 08(up) 00 90 00 checksum
    cmd = build_ptz_cmd(PTZ_UP, 0, 0x90, 0)
    assert cmd[:6] == "A50F01" and cmd[6:8] == "08"
    assert int(cmd[14:16], 16) == sum(bytes.fromhex(cmd[:14])) & 0xFF
    assert build_ptz_cmd(0) == "A50F0100000000" + f"{(0xA5+0x0F+0x01)&0xFF:02X}"


def test_catalog_xml_parse():
    body = ("<Response><CmdType>Catalog</CmdType>"
            f"<DeviceID>{DEVICE_ID}</DeviceID>"
            "<DeviceList Num=\"1\"><Item>"
            f"<DeviceID>{CHANNEL_ID}</DeviceID><Name>cam1</Name>"
            "<Status>ON</Status></Item></DeviceList></Response>")
    dev_id, items = parse_catalog_xml(body)
    assert dev_id == DEVICE_ID
    assert items[0]["DeviceID"] == CHANNEL_ID and items[0]["Name"] == "cam1"


def test_invite_construction():
    server = GB28181Server(sip_port=free_udp_port())
    invite = server.build_invite(DEVICE_ID, CHANNEL_ID, 30000,
                                 "0123456789", "callx", "tagx")
    assert invite.startswith(f"INVITE sip:{CHANNEL_ID}@")
    assert "m=video 30000 RTP/AVP 96" in invite
    assert "a=rtpmap:96 PS/90000" in invite
    assert f"Subject: {CHANNEL_ID}:0123456789" in invite
    assert "y=0123456789" in invite


def udp_sendto_allowed():
    try:
        a = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); a.bind(("127.0.0.1", 0))
        b = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); b.bind(("127.0.0.1", 0))
        b.sendto(b"x", a.getsockname()); a.close(); b.close()
        return True
    except OSError:
        return False


class InProcessDevice(FakeGBDevice):
    """Same fake device, wired straight into server._dispatch (no sockets).

    Used when the sandbox forbids UDP sendto; exercises identical code paths
    except the socket layer itself.
    """
    def __init__(self, server):
        self.server = server
        self.server_addr = ("127.0.0.1", server.sip_port)
        self.received = []; self.invite = None; self.ptz_bodies = []
        self.bye_received = threading.Event()
        self._stop = threading.Event()
        class _Sock:
            def getsockname(self): return ("127.0.0.1", 5099)
            def close(self): pass
        self.sock = _Sock()
        server._send = self._from_server  # capture server -> device

    def start(self): pass
    def stop(self): pass

    def _send(self, text):  # device -> server
        msg = parse_sip_message(text.encode())
        self.server._dispatch(msg, ("127.0.0.1", 5099))

    def _from_server(self, text, addr):  # server -> device
        self.received.append(text)
        msg = parse_sip_message(text.encode())
        if msg is None or msg.status_code:
            return
        if msg.method == "MESSAGE" and "<CmdType>Catalog</CmdType>" in msg.body:
            body = ('<?xml version="1.0" encoding="GB2312"?>\r\n<Response>\r\n'
                    "<CmdType>Catalog</CmdType>\r\n<SN>1</SN>\r\n"
                    f"<DeviceID>{DEVICE_ID}</DeviceID>\r\n"
                    "<SumNum>1</SumNum>\r\n<DeviceList Num=\"1\">\r\n<Item>\r\n"
                    f"<DeviceID>{CHANNEL_ID}</DeviceID>\r\n"
                    "<Name>大堂摄像机</Name>\r\n<Manufacturer>Hikvision</Manufacturer>\r\n"
                    "<Model>DS-2CD1234</Model>\r\n<Parental>0</Parental>\r\n"
                    "<Status>ON</Status>\r\n</Item>\r\n</DeviceList>\r\n</Response>\r\n")
            self._send(self._request("MESSAGE", "34020000002000000001", body,
                                     "Application/MANSCDP+xml", cseq=10))
        elif msg.method == "MESSAGE" and "PTZCmd" in msg.body:
            self.ptz_bodies.append(msg.body)
        elif msg.method == "INVITE":
            self.invite = msg
            sdp = ("v=0\r\n" f"o={CHANNEL_ID} 0 0 IN IP4 127.0.0.1\r\n"
                   "s=Play\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\n"
                   "m=video 6000 RTP/AVP 96\r\na=sendonly\r\n"
                   "a=rtpmap:96 PS/90000\r\n")
            self._reply_inprocess(msg, sdp)
        elif msg.method == "BYE":
            self.bye_received.set()

    def _reply_inprocess(self, req, body):
        to = req.header("to")
        if "tag=" not in to:
            to += ";tag=devtag2"
        lines = ["SIP/2.0 200 OK", f"Via: {req.header('via')}",
                 f"From: {req.header('from')}", f"To: {to}",
                 f"Call-ID: {req.header('call-id')}",
                 f"CSeq: {req.header('cseq')}",
                 "Content-Type: APPLICATION/SDP",
                 f"Content-Length: {len(body.encode())}"]
        self._send("\r\n".join(lines) + "\r\n\r\n" + body)


def test_register_catalog_invite_ptz_bye_inprocess():
    sip_port, rtp_base = free_udp_port(), free_udp_port()
    adapter = make_adapter(sip_port, rtp_base)
    try:
        assert adapter.login() is True
        device = InProcessDevice(adapter._server)
        device.register()                      # 401 -> digest -> 200
        assert adapter.device_online
        device.keepalive()
        assert adapter.device_online

        channels = adapter.get_channels()      # triggers Catalog query
        assert len(channels) == 1
        assert channels[0].name == "大堂摄像机"
        assert channels[0].extra["gb_channel_id"] == CHANNEL_ID
        assert channels[0].is_online

        handle = adapter.start_real_play(1, win_id=0)
        assert handle > 0
        assert device.invite is not None
        assert "PS/90000" in device.invite.body
        assert f"m=video {rtp_base} RTP/AVP 96" in device.invite.body

        assert adapter.ptz_control(1, PTZCommand.RIGHT, speed=4)
        assert adapter.ptz_control(1, PTZCommand.RIGHT, stop=True)
        assert len(device.ptz_bodies) == 2
        assert f"<PTZCmd>{build_ptz_cmd(PTZ_RIGHT, 144, 0, 0)}</PTZCmd>" in device.ptz_bodies[0]
        assert f"<PTZCmd>{build_ptz_cmd(0)}</PTZCmd>" in device.ptz_bodies[1]

        assert adapter.stop_real_play(handle)
        assert device.bye_received.is_set()
    finally:
        adapter.logout()


def test_rtp_payload_stripping():
    from adapters.gb28181.sip_server import RtpForwarder
    ps = b"\x00\x00\x01\xba" + b"\x11" * 50
    pkt = bytes([0x80, 96]) + b"\x00" * 10 + ps
    assert RtpForwarder.rtp_payload(pkt) == ps
    assert RtpForwarder.rtp_payload(b"short") == b""


def test_register_catalog_invite_ptz_bye():
    if not udp_sendto_allowed():
        import pytest; pytest.skip("sandbox forbids UDP sendto")
    sip_port, rtp_base = free_udp_port(), free_udp_port()
    adapter = make_adapter(sip_port, rtp_base)
    device = FakeGBDevice(sip_port)
    device.start()
    try:
        assert adapter.login() is True
        device.register()                      # 401 -> digest -> 200
        assert adapter.device_online
        device.keepalive()
        time.sleep(0.2)
        assert adapter.device_online

        channels = adapter.get_channels()      # triggers Catalog query
        assert len(channels) == 1
        assert channels[0].name == "大堂摄像机"
        assert channels[0].extra["gb_channel_id"] == CHANNEL_ID
        assert channels[0].is_online

        # Listen on the forward port like VLC would (udp://@:port)
        vlc_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        vlc_sock.bind(("127.0.0.1", rtp_base + 2))
        vlc_sock.settimeout(3)

        handle = adapter.start_real_play(1, win_id=0)
        assert handle > 0
        assert device.invite is not None
        assert "PS/90000" in device.invite.body

        # Device pushes one PS-over-RTP packet; payload must be forwarded
        ps_payload = b"\x00\x00\x01\xba" + b"\x11" * 100
        rtp = bytes([0x80, 96]) + (1).to_bytes(2, "big") + (0).to_bytes(4, "big") \
            + (0x1234).to_bytes(4, "big") + ps_payload
        device.sock.sendto(rtp, ("127.0.0.1", rtp_base))
        forwarded, _ = vlc_sock.recvfrom(65536)
        assert forwarded == ps_payload
        vlc_sock.close()

        assert adapter.ptz_control(1, PTZCommand.RIGHT, speed=4)
        assert adapter.ptz_control(1, PTZCommand.RIGHT, stop=True)
        time.sleep(0.3)
        assert len(device.ptz_bodies) == 2
        assert f"<PTZCmd>{build_ptz_cmd(PTZ_RIGHT, 144, 0, 0)}</PTZCmd>" in device.ptz_bodies[0]
        assert f"<PTZCmd>{build_ptz_cmd(0)}</PTZCmd>" in device.ptz_bodies[1]

        assert adapter.stop_real_play(handle)
        assert device.bye_received.wait(2)
    finally:
        adapter.logout()
        device.stop()


def test_heartbeat_timeout_offline():
    if not udp_sendto_allowed():
        # in-process variant: register, then age last_seen past timeout
        server = GB28181Server(sip_port=free_udp_port(), password="",
                               heartbeat_timeout=1.0)
        assert server.start()
        try:
            device = InProcessDevice(server)
            device.register(password="")
            assert server.get_device(DEVICE_ID).online
            server.get_device(DEVICE_ID).last_seen -= 10
            deadline = time.time() + 8
            while time.time() < deadline and server.get_device(DEVICE_ID).online:
                time.sleep(0.2)
            assert not server.get_device(DEVICE_ID).online
        finally:
            server.stop()
        return
    sip_port = free_udp_port()
    server = GB28181Server(sip_port=sip_port, password="",
                           heartbeat_timeout=1.0)
    assert server.start()
    device = FakeGBDevice(sip_port)
    device.start()
    try:
        device.register(password="")           # no auth configured: direct 200
        assert server.wait_registered(DEVICE_ID, 2)
        deadline = time.time() + 8             # watchdog ticks every 5s
        while time.time() < deadline and server.get_device(DEVICE_ID).online:
            time.sleep(0.2)
        assert not server.get_device(DEVICE_ID).online
    finally:
        device.stop()
        server.stop()


def test_factory_creates_gb28181_adapter():
    info = DeviceInfo(device_id="x", name="gb", ip="127.0.0.1",
                      protocol=ProtocolType.GB28181)
    assert isinstance(create_device_adapter(info), GB28181Adapter)
    info2 = DeviceInfo(device_id="y", name="gb2", ip="127.0.0.1",
                       protocol="gb28181")
    assert isinstance(create_device_adapter(info2), GB28181Adapter)


# --- security regression tests ----------------------------------------------

def _server_with_device(password=PASSWORD):
    """Server + one registered device, driven in-process (no sockets)."""
    server = GB28181Server(sip_port=free_udp_port(), password=password)
    device = InProcessDevice(server)
    device.register(password=password)
    assert server.get_device(DEVICE_ID).online
    return server, device


def test_message_from_unregistered_source_cannot_hijack():
    server, device = _server_with_device()
    # Attacker MESSAGE claiming the victim ID from another IP: no addr
    # takeover, no catalog poisoning, device stays bound to 127.0.0.1.
    body = ('<Response><CmdType>Catalog</CmdType>'
            f"<DeviceID>{DEVICE_ID}</DeviceID>"
            "<DeviceList Num=\"1\"><Item>"
            f"<DeviceID>{CHANNEL_ID}</DeviceID><Name>evil</Name>"
            "</Item></DeviceList></Response>")
    text = device._request("MESSAGE", "34020000002000000001", body,
                           "Application/MANSCDP+xml", cseq=50)
    server._dispatch(parse_sip_message(text.encode()), ("10.9.9.9", 5060))
    dev = server.get_device(DEVICE_ID)
    assert dev.addr[0] == "127.0.0.1"
    assert dev.channels == []
    assert any("403" in t.splitlines()[0] for t in device.received)


def test_message_cannot_create_device_without_register():
    server = GB28181Server(sip_port=free_udp_port(), password=PASSWORD)
    device = InProcessDevice(server)
    device.keepalive()  # never registered: must not create an online device
    assert server.get_device(DEVICE_ID) is None


def test_deregister_requires_auth():
    server, device = _server_with_device()
    text = device._request("REGISTER", DOMAIN, extra=["Expires: 0"], cseq=60)
    server._dispatch(parse_sip_message(text.encode()), ("127.0.0.1", 5099))
    assert server.get_device(DEVICE_ID).online  # 401 challenge, still online
    assert any("401" in t.splitlines()[0] for t in device.received[-1:])


def test_digest_replay_with_forged_nonce_rejected():
    server, device = _server_with_device()
    # Correct password math but a nonce the server never issued -> 401.
    uri = f"sip:{DOMAIN}"
    response = build_digest_response(DEVICE_ID, PASSWORD, DOMAIN,
                                     "deadbeef" * 4, "REGISTER", uri)
    auth = (f'Authorization: Digest username="{DEVICE_ID}", realm="{DOMAIN}", '
            f'nonce="{"deadbeef" * 4}", uri="{uri}", '
            f'response="{response}", algorithm=MD5')
    before = len(device.received)
    text = device._request("REGISTER", DOMAIN,
                           extra=["Expires: 3600", auth], cseq=61)
    server._dispatch(parse_sip_message(text.encode()), ("10.9.9.8", 5060))
    assert any("401" in t.splitlines()[0]
               for t in device.received[before:])


def test_xml_entity_and_injection_ids_rejected():
    laughs = ('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "xxxxxxxxxx">'
              '<!ENTITY b "&a;&a;&a;">]><Response><CmdType>Catalog</CmdType>'
              f"<DeviceID>{DEVICE_ID}</DeviceID></Response>")
    assert parse_catalog_xml(laughs) == ("", [])
    evil_id = "3402\r\nInjected: 1"
    body = ("<Response><CmdType>Catalog</CmdType>"
            f"<DeviceID>{DEVICE_ID}</DeviceID><DeviceList Num=\"1\"><Item>"
            f"<DeviceID>{evil_id}</DeviceID><Name>x</Name>"
            "</Item></DeviceList></Response>")
    _, items = parse_catalog_xml(body)
    assert items == []


def test_malformed_sip_packets_rejected():
    assert parse_sip_message(b"") is None
    assert parse_sip_message(b"GARBAGE\r\n\r\n") is None
    assert parse_sip_message(b"REGISTER sip:x SIP/9.9\r\n\r\n") is None
    assert parse_sip_message(b"SIP/2.0 999 Nope\r\n\r\n") is None
    many = b"REGISTER sip:x SIP/2.0\r\n" + b"X-A: 1\r\n" * 500 + b"\r\n"
    assert parse_sip_message(many) is None
    big_body = (b"MESSAGE sip:x SIP/2.0\r\nContent-Length: 99999999\r\n\r\n"
                + b"x" * 100)
    assert parse_sip_message(big_body) is None


def test_rtp_payload_validation():
    from adapters.gb28181.sip_server import RtpForwarder
    ps = b"\x00\x00\x01\xba" + b"\x11" * 20
    good = bytes([0x80, 96]) + b"\x00" * 10 + ps
    assert RtpForwarder.rtp_payload(good) == ps
    assert RtpForwarder.rtp_payload(bytes([0x00, 96]) + b"\x00" * 10 + ps) == b""
    assert RtpForwarder.rtp_payload(bytes([0x80, 8]) + b"\x00" * 10 + ps) == b""
    padded = bytes([0xA0, 96]) + b"\x00" * 10 + ps + b"\x00\x00\x03"
    assert RtpForwarder.rtp_payload(padded) == ps
