# -*- coding: utf-8 -*-
import json
import logging
import os

os.environ.setdefault("WC_CREDENTIAL_KEY", "test-machine-key")

from core import credential_store as cs
from core.base_adapter import DeviceInfo, ProtocolType
from core.device_manager import DeviceManager
from core.logger import SensitiveDataFilter


def test_encrypt_roundtrip_and_no_plaintext():
    enc = cs.encrypt("P@ssw0rd!秘密")
    assert enc.startswith("enc:v1:") and "P@ssw0rd" not in enc
    assert cs.decrypt(enc) == "P@ssw0rd!秘密"
    assert cs.encrypt("") == "" and cs.decrypt("") == ""


def test_legacy_plaintext_passthrough():
    assert cs.decrypt("plain123") == "plain123"


def test_tamper_detected():
    enc = cs.encrypt("secret123")
    bad = enc[:-4] + ("AAAA" if not enc.endswith("AAAA") else "BBBB")
    try:
        cs.decrypt(bad)
        assert False, "tampered ciphertext must raise"
    except Exception:
        pass


def test_sensitive_extra_roundtrip():
    extra = {"gb_password": "gb123", "gb_device_id": "34020000001320000001",
             "nested": {"token": "t1", "keep": "v"}}
    enc = cs.encrypt_sensitive(extra)
    assert "gb123" not in json.dumps(enc) and enc["gb_device_id"].startswith("3402")
    assert cs.decrypt_sensitive(enc) == extra


def test_devices_json_encrypted_and_legacy_migration(tmp_path):
    cfg = str(tmp_path / "devices.json")
    # legacy plaintext file
    legacy = [{"device_id": "d1", "name": "nvr", "ip": "192.0.2.1", "port": 8000,
               "username": "admin", "password": "legacy-pw", "protocol": "hikvision",
               "channels": [], "extra": {"gb_password": "gb-pw"}}]
    with open(cfg, "w", encoding="utf-8") as f:
        json.dump(legacy, f)
    mgr = DeviceManager(config_path=cfg)
    dev = mgr.get_device("d1") if hasattr(mgr, "get_device") else list(mgr._devices.values())[0]
    assert dev.password == "legacy-pw" and dev.extra["gb_password"] == "gb-pw"
    on_disk = open(cfg, encoding="utf-8").read()
    assert "legacy-pw" not in on_disk and "gb-pw" not in on_disk and "enc:v1:" in on_disk
    # restart: decrypts across instances
    mgr2 = DeviceManager(config_path=cfg)
    dev2 = list(mgr2._devices.values())[0]
    assert dev2.password == "legacy-pw" and dev2.extra["gb_password"] == "gb-pw"


def test_log_filter_masks_credentials():
    rec = logging.LogRecord("t", logging.INFO, __file__, 1,
                            'login password=hunter2 url rtsp://admin:hunter2@192.0.2.1:554/s {"password": "hunter2"}',
                            (), None)
    assert SensitiveDataFilter().filter(rec)
    assert "hunter2" not in rec.getMessage()
