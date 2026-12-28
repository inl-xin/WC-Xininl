# -*- coding: utf-8 -*-
"""Tests for device ledger fields (vendor / model / serial_no / firmware)."""
import csv
import json
import os
import tempfile

from core.base_adapter import DeviceInfo, ProtocolType
from core.device_excel_helper import DeviceExcelHelper
from core.device_manager import DeviceManager


def _ledger_device():
    return DeviceInfo(
        device_id="nvr_01",
        name="Office NVR",
        ip="192.168.1.100",
        port=8000,
        username="admin",
        password="Abc12345",
        protocol=ProtocolType.HIKVISION,
        vendor="海康威视",
        model="DS-7816N-K2",
        serial_no="DS-7816N-K220240101AAWR000000001",
        firmware="V4.74.210",
    )


def test_ledger_fields_default_empty():
    dev = DeviceInfo(device_id="x", name="x", ip="127.0.0.1")
    assert dev.vendor == dev.model == dev.serial_no == dev.firmware == ""


def test_ledger_json_export_import_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        mgr = DeviceManager(config_path=os.path.join(td, "devices.json"))
        mgr.add_device(_ledger_device())
        bak = os.path.join(td, "backup.json")
        assert mgr.export_devices(bak) is True
        with open(bak, encoding="utf-8") as f:
            data = json.load(f)
        assert data[0]["vendor"] == "海康威视"
        assert data[0]["model"] == "DS-7816N-K2"
        assert data[0]["serial_no"].endswith("000000001")
        assert data[0]["firmware"] == "V4.74.210"

        mgr2 = DeviceManager(config_path=os.path.join(td, "devices2.json"))
        ok, _msg, count = mgr2.import_devices(bak)
        assert ok and count == 1
        dev = mgr2.get_device("nvr_01")
        assert (dev.vendor, dev.model, dev.firmware) == ("海康威视", "DS-7816N-K2", "V4.74.210")


def test_ledger_csv_roundtrip_and_old_file_keeps_values():
    with tempfile.TemporaryDirectory() as td:
        mgr = DeviceManager(config_path=os.path.join(td, "devices.json"))
        mgr.add_device(_ledger_device())
        csv_path = os.path.join(td, "devices.csv")
        assert mgr.export_devices(csv_path) is True
        with open(csv_path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        assert "设备型号(选填)" in rows[0] and "序列号(选填)" in rows[0]
        assert "DS-7816N-K2" in rows[1]

        mgr2 = DeviceManager(config_path=os.path.join(td, "devices2.json"))
        ok, _msg, count = mgr2.import_devices(csv_path)
        assert ok and count == 1
        assert mgr2.list_devices()[0].model == "DS-7816N-K2"

        # Old-format backup without ledger fields must not wipe existing values.
        old = [{"device_id": "nvr_01", "name": "Office NVR", "ip": "192.168.1.100",
                "port": 8000, "username": "admin", "password": "Abc12345",
                "protocol": "hikvision", "channels": []}]
        ok, _msg, _count = mgr.import_devices_from_list(old)
        assert ok
        assert mgr.get_device("nvr_01").model == "DS-7816N-K2"


def test_header_mapping_ledger_columns():
    mapping = DeviceExcelHelper._map_headers(
        ["设备名称*", "设备IP*", "品牌(选填)", "设备型号(选填)", "序列号(选填)", "固件版本(选填)", "协议类型"])
    assert mapping["vendor"] == 2
    assert mapping["model"] == 3
    assert mapping["serial_no"] == 4
    assert mapping["firmware"] == 5
    assert mapping["protocol"] == 6
