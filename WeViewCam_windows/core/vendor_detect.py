# -*- coding: utf-8 -*-
"""
Automatic vendor identification for a manually added device.

Given only an IP (plus optional credentials), decide whether the device is
Hikvision or Dahua so the user never has to pick the protocol by hand:

1. HTTP fingerprint with credentials (works across subnets):
   - Hikvision ISAPI  GET /ISAPI/System/deviceInfo
   - Dahua CGI        GET /cgi-bin/magicBox.cgi?action=getSystemInfo
   Also uses unauthenticated 401 realm / Server headers as a fingerprint.
2. LAN discovery match (Hikvision SADP + Dahua NetSDK search) by IP.
3. TCP port fingerprint: 37777-series open -> Dahua, 8000 open -> Hikvision.

Returns a dict {protocol, vendor, model, serial_no, firmware, port, via}
or None when nothing could be identified.
"""

import re
import socket
import urllib.error
import urllib.request
from typing import Dict, Optional

from core.logger import get_logger

logger = get_logger("VendorDetect")

HIK_PORT = 8000
DAHUA_PORT = 37777



# Brand normalization: (keywords in vendor/manufacturer/model, display name, protocol)
BRAND_TABLE = [
    (("海康", "hikvision", "hik", "萤石", "ezviz"), "海康威视", "hikvision"),
    (("大华", "dahua", "乐橙", "imou"), "大华", "dahua"),
    (("宇视", "uniview", "unv"), "宇视", "uniview"),
    (("天地伟业", "tiandy"), "天地伟业", "tiandy"),
    (("华为", "huawei"), "华为", "onvif"),
    (("中兴", "zte"), "中兴", "onvif"),
    (("科达", "kedacom"), "科达", "onvif"),
    (("高新兴", "gosuncn"), "高新兴", "onvif"),
    (("安讯士", "axis"), "安讯士 Axis", "onvif"),
    (("博世", "bosch"), "博世 Bosch", "onvif"),
    (("韩华", "hanwha", "三星", "samsung"), "韩华 Hanwha", "onvif"),
    (("tp-link", "tplink", "普联", "vigi"), "TP-Link", "onvif"),
    (("锐捷", "ruijie"), "锐捷", "onvif"),
    (("新华三", "h3c"), "新华三 H3C", "onvif"),
    (("onvif",), "ONVIF", "onvif"),
]
MODEL_PREFIX_TABLE = [
    (("DS-", "DS_", "CS-"), "海康威视", "hikvision"),
    (("DH-", "DH_", "IPC-H", "NVR5", "NVR4"), "大华", "dahua"),
    (("IPC-B", "IPC-T", "IPC-D", "NVR-B", "NVR-E"), "宇视", "uniview"),
    (("TC-",), "天地伟业", "tiandy"),
]


def normalize_brand(text: str):
    """Map free-text manufacturer/vendor to (display_name, protocol) or None."""
    t = (text or "").strip().lower()
    if not t:
        return None
    for keywords, name, proto in BRAND_TABLE:
        if any(k in t for k in keywords):
            return name, proto
    return None


def brand_from_model(model: str):
    m = (model or "").strip().upper()
    for prefixes, name, proto in MODEL_PREFIX_TABLE:
        if m.startswith(prefixes):
            return name, proto
    return None

def _xml_tag(xml: str, tag: str) -> str:
    m = re.search(rf"<(?:\w+:)?{tag}[^>]*>([^<]*)</(?:\w+:)?{tag}>", xml or "", re.IGNORECASE)
    return m.group(1).strip() if m else ""


def parse_isapi_device_info(xml: str) -> Dict[str, str]:
    """Parse Hikvision ISAPI /System/deviceInfo XML into ledger fields."""
    return {
        "model": _xml_tag(xml, "model"),
        "serial_no": _xml_tag(xml, "serialNumber"),
        "firmware": _xml_tag(xml, "firmwareVersion"),
    }


def parse_dahua_system_info(text: str) -> Dict[str, str]:
    """Parse Dahua magicBox getSystemInfo key=value text into ledger fields."""
    kv = {}
    for line in (text or "").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip().lower()] = v.strip()
    return {
        "model": kv.get("devicetype", "") or kv.get("type", ""),
        "serial_no": kv.get("serialnumber", "") or kv.get("sn", ""),
        "firmware": kv.get("softwareversion", "") or kv.get("version", ""),
    }


def _http_get(url: str, username: str, password: str, timeout: float):
    """GET with digest+basic auth. Returns (status, headers_dict, body_text)."""
    handlers = []
    if username:
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, url, username, password or "")
        handlers.append(urllib.request.HTTPDigestAuthHandler(mgr))
        handlers.append(urllib.request.HTTPBasicAuthHandler(mgr))
    opener = urllib.request.build_opener(*handlers)
    req = urllib.request.Request(url, headers={"User-Agent": "WeViewCam"})
    try:
        with opener.open(req, timeout=timeout) as resp:
            body = resp.read(65536).decode("utf-8", errors="replace")
            return resp.status, dict(resp.headers), body
    except urllib.error.HTTPError as e:
        try:
            body = e.read(65536).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        return e.code, dict(e.headers or {}), body
    except Exception:
        return None, {}, ""


def _fingerprint_headers(headers: Dict[str, str]) -> str:
    blob = " ".join(f"{k}:{v}" for k, v in (headers or {}).items()).lower()
    if "hikvision" in blob or "hik" in blob:
        return "hikvision"
    if "dahua" in blob or "imou" in blob:
        return "dahua"
    return ""


def _probe_http(ip: str, username: str, password: str, timeout: float) -> Optional[Dict[str, str]]:
    for http_port in (80, 8080):
        base = f"http://{ip}:{http_port}"
        # Hikvision ISAPI
        status, headers, body = _http_get(f"{base}/ISAPI/System/deviceInfo", username, password, timeout)
        if status == 200 and "<DeviceInfo" in body:
            info = parse_isapi_device_info(body)
            return {"protocol": "hikvision", "vendor": "海康威视", "port": str(HIK_PORT),
                    "via": "ISAPI", **info}
        fp = _fingerprint_headers(headers)
        if fp == "hikvision":
            return {"protocol": "hikvision", "vendor": "海康威视", "port": str(HIK_PORT),
                    "via": "HTTP", "model": "", "serial_no": "", "firmware": ""}
        # Dahua CGI
        status, headers, body = _http_get(
            f"{base}/cgi-bin/magicBox.cgi?action=getSystemInfo", username, password, timeout)
        if status == 200 and ("deviceType" in body or "serialNumber" in body):
            info = parse_dahua_system_info(body)
            return {"protocol": "dahua", "vendor": "大华", "port": str(DAHUA_PORT),
                    "via": "Dahua CGI", **info}
        fp = _fingerprint_headers(headers)
        if fp == "dahua":
            return {"protocol": "dahua", "vendor": "大华", "port": str(DAHUA_PORT),
                    "via": "HTTP", "model": "", "serial_no": "", "firmware": ""}
        if status is None:
            continue  # nothing listening on this HTTP port, try next
    return None


def _probe_discovery(ip: str, timeout: float) -> Optional[Dict[str, str]]:
    try:
        from core.device_discovery import discover_dahua, discover_hikvision_sadp
    except Exception as exc:
        logger.debug(f"discovery unavailable: {exc}")
        return None
    for finder in (discover_hikvision_sadp, discover_dahua):
        try:
            for dev in finder(timeout=timeout):
                if dev.ip == ip and dev.protocol in ("hikvision", "dahua"):
                    return {
                        "protocol": dev.protocol,
                        "vendor": dev.vendor or ("海康威视" if dev.protocol == "hikvision" else "大华"),
                        "model": dev.model or "",
                        "serial_no": dev.serial_no or "",
                        "firmware": dev.firmware or "",
                        "port": str(dev.port or (HIK_PORT if dev.protocol == "hikvision" else DAHUA_PORT)),
                        "via": "LAN scan",
                    }
        except Exception as exc:
            logger.debug(f"discovery probe failed: {exc}")
    return None


def _tcp_open(ip: str, port: int, timeout: float = 1.2) -> bool:
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except Exception:
        return False


def _probe_ports(ip: str, port_hint: int) -> Optional[Dict[str, str]]:
    if port_hint and 37777 <= port_hint <= 37800 and _tcp_open(ip, port_hint):
        return {"protocol": "dahua", "vendor": "大华", "port": str(port_hint),
                "via": "port", "model": "", "serial_no": "", "firmware": ""}
    dahua_open = _tcp_open(ip, DAHUA_PORT)
    hik_open = _tcp_open(ip, HIK_PORT)
    if dahua_open and not hik_open:
        return {"protocol": "dahua", "vendor": "大华", "port": str(DAHUA_PORT),
                "via": "port", "model": "", "serial_no": "", "firmware": ""}
    if hik_open and not dahua_open:
        return {"protocol": "hikvision", "vendor": "海康威视", "port": str(HIK_PORT),
                "via": "port", "model": "", "serial_no": "", "firmware": ""}
    return None



def _probe_onvif(ip: str, username: str, password: str, timeout: float) -> Optional[Dict[str, str]]:
    """ONVIF GetDeviceInformation: manufacturer/model/serial for any brand."""
    import base64, datetime, hashlib, os as _os
    nonce = _os.urandom(16)
    created = datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    digest = base64.b64encode(
        hashlib.sha1(nonce + created.encode() + (password or "").encode()).digest()).decode()
    soap = f"""<?xml version="1.0" encoding="UTF-8"?>
<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"
 xmlns:wsse="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
 xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
 xmlns:tds="http://www.onvif.org/ver10/device/wsdl">
<s:Header><wsse:Security><wsse:UsernameToken>
<wsse:Username>{username or ""}</wsse:Username>
<wsse:Password Type="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest">{digest}</wsse:Password>
<wsse:Nonce>{base64.b64encode(nonce).decode()}</wsse:Nonce>
<wsu:Created>{created}</wsu:Created>
</wsse:UsernameToken></wsse:Security></s:Header>
<s:Body><tds:GetDeviceInformation/></s:Body></s:Envelope>""".encode()
    for http_port in (80, 8080, 8000):
        for path in ("/onvif/device_service", "/onvif/device_service/"):
            req = urllib.request.Request(
                f"http://{ip}:{http_port}{path}", data=soap,
                headers={"Content-Type": "application/soap+xml; charset=utf-8"})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    body = resp.read(65536).decode("utf-8", errors="replace")
            except Exception:
                continue
            manufacturer = _xml_tag(body, "Manufacturer")
            model = _xml_tag(body, "Model")
            if not manufacturer and not model:
                continue
            brand = normalize_brand(manufacturer) or brand_from_model(model)
            name, proto = brand if brand else (manufacturer or "ONVIF", "onvif")
            return {"protocol": proto, "vendor": name, "model": model,
                    "serial_no": _xml_tag(body, "SerialNumber"),
                    "firmware": _xml_tag(body, "FirmwareVersion"),
                    "port": str(HIK_PORT if proto == "hikvision" else
                                DAHUA_PORT if proto == "dahua" else http_port),
                    "via": "ONVIF"}
    return None

def detect_vendor(ip: str, username: str = "", password: str = "",
                  port_hint: int = 0, timeout: float = 2.5) -> Optional[Dict[str, str]]:
    """Identify Hikvision vs Dahua for one IP. None when unidentifiable."""
    ip = (ip or "").strip()
    if not ip:
        return None
    result = _probe_http(ip, username, password, timeout)
    if result:
        logger.info(f"vendor detect {ip}: {result['protocol']} via {result['via']}")
        return result
    result = _probe_onvif(ip, username, password, timeout)
    if result:
        logger.info(f"vendor detect {ip}: {result['protocol']} via {result['via']}")
        return result
    result = _probe_discovery(ip, timeout)
    if result:
        logger.info(f"vendor detect {ip}: {result['protocol']} via {result['via']}")
        return result
    result = _probe_ports(ip, port_hint)
    if result:
        logger.info(f"vendor detect {ip}: {result['protocol']} via {result['via']}")
        return result
    logger.info(f"vendor detect {ip}: unidentified")
    return None
