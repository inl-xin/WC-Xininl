# -*- coding: utf-8 -*-
import ctypes, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["TIANDY_SDK_MOCK"] = "1"

from adapters.tiandy import structures as st
from core.base_adapter import DeviceInfo, ProtocolType, PTZCommand, PlaybackCommand
from adapters.factory import create_device_adapter
from adapters.tiandy.adapter import TiandyAdapter, _PTZ_MAP


def test_struct_sizes():
    assert ctypes.sizeof(st.CLIENTINFO) == 320
    assert ctypes.sizeof(st.NVS_FILE_TIME) == 12
    assert st.PlayerParam.iSize.offset == 0
    assert ctypes.sizeof(st.PlayerParam) > 500


def test_ptz_map_complete():
    assert set(_PTZ_MAP) == set(PTZCommand)
    assert _PTZ_MAP[PTZCommand.UP] == (1, 2)
    assert _PTZ_MAP[PTZCommand.ZOOM_IN] == (31, 32)


def test_mock_flow():
    dev = DeviceInfo(device_id="t1", name="tiandy", ip="192.0.2.1", port=3000,
                     protocol=ProtocolType.TIANDY)
    ad = create_device_adapter(dev)
    assert isinstance(ad, TiandyAdapter)
    assert ad.login()
    chans = ad.get_channels()
    assert len(chans) == 4 and chans[0].channel_no == 1
    h = ad.start_real_play(1, 0)
    assert h > 0
    assert ad.ptz_control(1, PTZCommand.LEFT)
    assert ad.ptz_control(1, PTZCommand.LEFT, stop=True)
    assert ad.capture_picture(h, "x.jpg")
    assert ad.stop_real_play(h)
    from datetime import datetime, timedelta
    pb = ad.start_playback_by_time(1, 0, datetime.now() - timedelta(hours=1), datetime.now())
    assert pb > 0
    assert ad.playback_control(pb, PlaybackCommand.PAUSE)
    assert ad.stop_playback(pb)
    assert ad.logout()


def test_vendor_detect_tiandy():
    from core.vendor_detect import normalize_brand, brand_from_model
    assert normalize_brand("天地伟业") == ("天地伟业", "tiandy")
    assert brand_from_model("TC-R3440") == ("天地伟业", "tiandy")
