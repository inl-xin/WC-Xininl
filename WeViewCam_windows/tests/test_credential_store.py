# -*- coding: utf-8 -*-
"""Credentials are stored in plaintext; legacy enc:v1:/enc:v2: values
from earlier versions must still decrypt on load and be written back
as plaintext on the next save. Log masking stays."""
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets

os.environ.setdefault("WC_CREDENTIAL_KEY", "test-machine-key")

from core import credential_store as cs
from core.device_manager import DeviceManager
from core.logger import SensitiveDataFilter


def _make_v2(plain: str) -> str:
    """Build a legacy enc:v2: value the way the old encrypt() did."""
    key = cs._master_key()
    nonce = secrets.token_bytes(16)
    raw = plain.encode("utf-8")
    cipher = bytes(a ^ b for a, b in zip(raw, cs._keystream(key, nonce, len(raw))))
    tag = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()
    return "enc:v2:" + base64.b64encode(nonce + cipher + tag).decode()


def _make_v1(plain: str) -> str:
    """Build a legacy enc:v1: value (per-value salt + PBKDF2)."""
    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", cs._machine_identity().encode(),
                              salt, 200_000, dklen=32)
    raw = plain.encode()
    ks, c = b"", 0
    while len(ks) < len(raw):
        ks += hmac.new(key, nonce + c.to_bytes(4, "big"), hashlib.sha256).digest()
        c += 1
    cipher = bytes(a ^ b for a, b in zip(raw, ks))
    tag = hmac.new(key, b"tag" + nonce + cipher, hashlib.sha256).digest()
    return "enc:v1:" + base64.b64encode(salt + nonce + cipher + tag).decode()


def test_no_encrypt_api_left():
    assert not hasattr(cs, "encrypt")
    assert not hasattr(cs, "encrypt_sensitive")


def test_legacy_v2_still_decrypts():
    assert cs.decrypt(_make_v2("P@ssw0rd!秘密")) == "P@ssw0rd!秘密"
    assert cs.decrypt("") == ""


def test_legacy_v1_still_decrypts():
    assert cs.decrypt(_make_v1("old-pw")) == "old-pw"


def test_plaintext_passthrough():
    assert cs.decrypt("plain123") == "plain123"
    assert not cs.is_encrypted("plain123")


def test_tamper_detected():
    enc = _make_v2("secret123")
    bad = enc[:-4] + ("AAAA" if not enc.endswith("AAAA") else "BBBB")
    try:
        cs.decrypt(bad)
        assert False, "tampered ciphertext must raise"
    except Exception:
        pass


def test_sensitive_extra_decrypt_migration():
    extra = {"gb_password": _make_v2("gb123"), "gb_device_id": "34020000001320000001",
             "nested": {"token": _make_v1("t1"), "keep": "v"}}
    out = cs.decrypt_sensitive(extra)
    assert out == {"gb_password": "gb123", "gb_device_id": "34020000001320000001",
                   "nested": {"token": "t1", "keep": "v"}}


def test_devices_json_plaintext_on_disk(tmp_path):
    cfg = str(tmp_path / "devices.json")
    legacy = [{"device_id": "d1", "name": "nvr", "ip": "192.0.2.1", "port": 8000,
               "username": "admin", "password": "legacy-pw", "protocol": "hikvision",
               "channels": [], "extra": {"gb_password": "gb-pw"}}]
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump(legacy, f)
    mgr = DeviceManager(config_path=cfg)
    dev = list(mgr._devices.values())[0]
    assert dev.password == "legacy-pw" and dev.extra["gb_password"] == "gb-pw"
    mgr.save_devices()
    on_disk = open(cfg, encoding="utf-8").read()
    assert "legacy-pw" in on_disk and "gb-pw" in on_disk and "enc:v" not in on_disk


def test_encrypted_config_loads_and_next_save_is_plaintext(tmp_path):
    cfg = str(tmp_path / "devices.json")
    data = [
        {"device_id": "d1", "name": "nvr-v2", "ip": "192.0.2.1", "port": 8000,
         "username": "admin", "password": _make_v2("v2-pw"), "protocol": "hikvision",
         "channels": [{"channel_no": 1, "name": "ch1",
                       "extra": {"token": _make_v2("ch-token")}}],
         "extra": {"gb_password": _make_v2("gb-pw")}},
        {"device_id": "d2", "name": "nvr-v1", "ip": "192.0.2.2", "port": 37777,
         "username": "admin", "password": _make_v1("v1-pw"), "protocol": "dahua",
         "channels": [], "extra": {}},
    ]
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump(data, f)
    mgr = DeviceManager(config_path=cfg)
    devs = {d.device_id: d for d in mgr._devices.values()}
    assert devs["d1"].password == "v2-pw" and devs["d1"].extra["gb_password"] == "gb-pw"
    assert devs["d1"].channels[0].extra["token"] == "ch-token"
    assert devs["d2"].password == "v1-pw"
    mgr.save_devices()
    on_disk = open(cfg, encoding="utf-8").read()
    assert "enc:v" not in on_disk
    assert "v2-pw" in on_disk and "v1-pw" in on_disk and "gb-pw" in on_disk
    # restart reads the plaintext file back
    mgr2 = DeviceManager(config_path=cfg)
    devs2 = {d.device_id: d for d in mgr2._devices.values()}
    assert devs2["d1"].password == "v2-pw" and devs2["d2"].password == "v1-pw"


def test_log_filter_masks_credentials():
    rec = logging.LogRecord("t", logging.INFO, __file__, 1,
                            'login password=hunter2 url rtsp://admin:hunter2@192.0.2.1:554/s {"password": "hunter2"}',
                            (), None)
    assert SensitiveDataFilter().filter(rec)
    assert "hunter2" not in rec.getMessage()
