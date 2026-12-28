# -*- coding: utf-8 -*-
"""Auto vendor identification: parsers + HTTP fingerprint against fake devices."""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import core.vendor_detect as vd


def test_parse_isapi_and_dahua():
    hik = vd.parse_isapi_device_info(
        "<DeviceInfo><model>DS-8632NX-I16</model><serialNumber>SN1</serialNumber>"
        "<firmwareVersion>V4.74</firmwareVersion></DeviceInfo>")
    assert hik == {"model": "DS-8632NX-I16", "serial_no": "SN1", "firmware": "V4.74"}
    dah = vd.parse_dahua_system_info("deviceType=DH-NVR5032-4KS2\nserialNumber=SN2\n")
    assert dah["model"] == "DH-NVR5032-4KS2" and dah["serial_no"] == "SN2"


def _serve(handler):
    srv = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def test_detect_hikvision_via_isapi(monkeypatch):
    class Hik(BaseHTTPRequestHandler):
        def do_GET(self):
            if "ISAPI" in self.path:
                body = (b"<DeviceInfo><model>DS-7816N-K2</model>"
                        b"<serialNumber>SNH</serialNumber></DeviceInfo>")
                self.send_response(200); self.end_headers(); self.wfile.write(body)
            else:
                self.send_response(404); self.end_headers()
        def log_message(self, *a):
            pass
    srv, port = _serve(Hik)
    monkeypatch.setattr(vd, "_probe_discovery", lambda ip, t: None)
    monkeypatch.setattr(vd, "_probe_ports", lambda ip, p: None)
    # point HTTP probe at the fake server port
    orig = vd._http_get
    monkeypatch.setattr(vd, "_http_get",
                        lambda url, u, p, t: orig(url.replace(":80/", f":{port}/").replace(":8080/", f":{port}/"), u, p, t))
    try:
        found = vd.detect_vendor("127.0.0.1", "admin", "pw")
    finally:
        srv.shutdown()
    assert found["protocol"] == "hikvision" and found["model"] == "DS-7816N-K2"
    assert found["serial_no"] == "SNH" and found["port"] == "8000"


def test_detect_dahua_via_cgi(monkeypatch):
    class Dahua(BaseHTTPRequestHandler):
        def do_GET(self):
            if "magicBox" in self.path:
                self.send_response(200); self.end_headers()
                self.wfile.write(b"deviceType=DH-NVR5032-4KS2\nserialNumber=SND\n")
            else:
                self.send_response(404); self.end_headers()
        def log_message(self, *a):
            pass
    srv, port = _serve(Dahua)
    monkeypatch.setattr(vd, "_probe_discovery", lambda ip, t: None)
    monkeypatch.setattr(vd, "_probe_ports", lambda ip, p: None)
    orig = vd._http_get
    monkeypatch.setattr(vd, "_http_get",
                        lambda url, u, p, t: orig(url.replace(":80/", f":{port}/").replace(":8080/", f":{port}/"), u, p, t))
    try:
        found = vd.detect_vendor("127.0.0.1", "admin", "pw")
    finally:
        srv.shutdown()
    assert found["protocol"] == "dahua" and found["model"] == "DH-NVR5032-4KS2"
    assert found["port"] == "37777"
