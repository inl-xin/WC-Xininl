# -*- coding: utf-8 -*-
"""Uniview NetDEVSDK adapter tests: struct layout, PTZ map, mock-mode flow.
No hardware and no DLL required (UNIVIEW_SDK_MOCK=1)."""

import ctypes
import os
from datetime import datetime, timedelta

import pytest

os.environ["UNIVIEW_SDK_MOCK"] = "1"

from adapters.uniview import structures as st
from adapters.uniview.adapter import UniviewAdapter, _PTZ_MAP
from adapters.uniview.driver import NetDEVSDKLibrary
from core.base_adapter import DeviceInfo, PlaybackCommand, ProtocolType, PTZCommand


@pytest.fixture(autouse=True)
def reset_sdk_singleton(monkeypatch):
    monkeypatch.setenv("UNIVIEW_SDK_MOCK", "1")
    NetDEVSDKLibrary._instance = None
    yield
    NetDEVSDKLibrary._instance = None


def make_adapter():
    return UniviewAdapter(DeviceInfo(
        device_id="unv-test", name="宇视NVR", ip="192.0.2.10", port=80,
        protocol=ProtocolType.UNIVIEW))


def test_struct_sizes_match_header():
    # Sizes derived field-by-field from NetDEVSDK.h (V2.7.0.1), x64 alignment.
    assert ctypes.sizeof(st.NETDEV_DEVICE_INFO_S) == 60
    assert ctypes.sizeof(st.NETDEV_DEVICE_LOGIN_INFO_S) == 788
    assert ctypes.sizeof(st.NETDEV_SELOG_INFO_S) == 72
    assert ctypes.sizeof(st.NETDEV_PREVIEWINFO_S) == 288
    assert ctypes.sizeof(st.NETDEV_VIDEO_CHL_DETAIL_INFO_S) == 84
    assert ctypes.sizeof(st.NETDEV_FILECOND_S) == 136
    assert ctypes.sizeof(st.NETDEV_FINDDATA_S) == 448
    assert ctypes.sizeof(st.NETDEV_PLAYBACKCOND_S) == 312


def test_struct_field_offsets():
    assert st.NETDEV_DEVICE_LOGIN_INFO_S.dwPort.offset == 260
    assert st.NETDEV_DEVICE_LOGIN_INFO_S.dwLoginProto.offset == 524
    assert st.NETDEV_PREVIEWINFO_S.hPlayWnd.offset == 16
    assert st.NETDEV_VIDEO_CHL_DETAIL_INFO_S.szChnName.offset == 16
    assert st.NETDEV_PLAYBACKCOND_S.hPlayWnd.offset == 32


def test_login_info_fill():
    info = st.NETDEV_DEVICE_LOGIN_INFO_S()
    info.szIPAddr = b"192.0.2.10"
    info.dwPort = 80
    info.dwLoginProto = st.NETDEV_LOGIN_PROTO_PRIVATE
    assert info.szIPAddr == b"192.0.2.10"
    assert info.dwLoginProto == 1


def test_ptz_map_covers_all_commands():
    for cmd in PTZCommand:
        assert cmd in _PTZ_MAP
        start, stop = _PTZ_MAP[cmd]
        assert start and stop and start != stop
    assert _PTZ_MAP[PTZCommand.UP][0] == 0x0402
    assert _PTZ_MAP[PTZCommand.ZOOM_IN][0] == 0x0302


def test_mock_login_channels_preview_ptz():
    adapter = make_adapter()
    assert adapter.driver.is_mock
    assert adapter.login() is True
    assert adapter.device_info.vendor == "宇视"
    channels = adapter.get_channels()
    assert len(channels) == 4
    assert channels[0].channel_no == 1 and channels[0].device_id == "unv-test"
    handle = adapter.start_real_play(1, 0)
    assert handle > 0
    assert adapter.ptz_control(1, PTZCommand.LEFT) is True
    assert adapter.ptz_control(1, PTZCommand.LEFT, stop=True) is True
    assert adapter.capture_picture(handle, "x.jpg") is True
    assert adapter.start_record(handle, "x.mp4") is True
    assert adapter.stop_record(handle) is True
    assert adapter.stop_real_play(handle) is True
    assert adapter.logout() is True


def test_mock_playback_and_download():
    adapter = make_adapter()
    assert adapter.login() is True
    end = datetime.now()
    begin = end - timedelta(hours=1)
    assert adapter.find_records(1, begin, end) == []
    handle = adapter.start_playback_by_time(1, 0, begin, end)
    assert handle > 0
    assert adapter.playback_control(handle, PlaybackCommand.PAUSE) is True
    assert adapter.playback_control(handle, PlaybackCommand.SET_POS, 50) is True
    assert 0 <= adapter.get_playback_pos(handle) <= 100
    assert adapter.stop_playback(handle) is True
    dl = adapter.download_record_by_time(1, begin, end, "x.mp4")
    assert dl > 0
    assert adapter.get_download_pos(dl) == -1  # unknown, not fabricated
    assert adapter.stop_download(dl) is True
    adapter.logout()


def test_factory_routes_uniview():
    from adapters.factory import create_device_adapter
    adapter = create_device_adapter(DeviceInfo(
        device_id="t", name="unv", ip="192.0.2.1", protocol="uniview"))
    assert isinstance(adapter, UniviewAdapter)


def test_sdk_dll_present_in_tree():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    dll = os.path.join(root, "sdk", "uniview", "win64", "NetDEVSDK.dll")
    if os.path.isdir(os.path.join(root, "sdk", "uniview")):
        assert os.path.isfile(dll)
