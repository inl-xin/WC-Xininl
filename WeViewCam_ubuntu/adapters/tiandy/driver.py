# -*- coding: utf-8 -*-
"""
Tiandy (天地伟业) NetSDK native driver (ctypes).
Loads NVSSDK.dll from sdk/tiandy/win64/ (EN-NetSDK Windows64 V5.5.0.0).
All NetClient_* exports are __stdcall (NetSdkClient.h); most return 0 on
success / negative on failure, NetClient_Logon returns logon ID >= 0.
Default device SDK port is 3000. Mock mode when DLL missing, non-Windows,
or TIANDY_SDK_MOCK=1.
"""
import ctypes
import os
import sys
import threading
from datetime import datetime
from typing import List, Optional

from core.base_adapter import ChannelInfo
from core.logger import get_logger
from adapters.tiandy import structures as st

logger = get_logger("TiandyDriver")
DEFAULT_PORT = 3000


def _sdk_dir_candidates() -> List[str]:
    here = os.path.dirname(os.path.abspath(__file__))
    roots = [os.path.dirname(os.path.dirname(here)),
             os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else "",
             os.getcwd()]
    return [os.path.join(r, "sdk", "tiandy", "win64") for r in roots if r]


class NVSSDKLibrary:
    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self.lib = None
        self.is_loaded = False
        self.mock = os.environ.get("TIANDY_SDK_MOCK", "") == "1"
        self.dll_path = ""
        if self.mock:
            logger.info("[模拟模式] TIANDY_SDK_MOCK=1，天地伟业 SDK 不加载")
            return
        if sys.platform != "win32":
            logger.warning("天地伟业 NetSDK 仅提供 Windows DLL，当前平台进入模拟模式")
            self.mock = True
            return
        for sdk_dir in _sdk_dir_candidates():
            dll = os.path.join(sdk_dir, "NVSSDK.dll")
            if not os.path.isfile(dll):
                continue
            try:
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(sdk_dir)
                self.lib = ctypes.WinDLL(dll)  # __stdcall exports
                self.dll_path = dll
                break
            except OSError as exc:
                logger.error(f"加载天地伟业 NVSSDK.dll 失败 {dll}: {exc}")
        if self.lib is None:
            logger.error("未找到 sdk/tiandy/win64/NVSSDK.dll，天地伟业适配器进入模拟模式")
            self.mock = True
            return
        self._bind()
        if self.lib.NetClient_Startup() < 0:
            logger.error(f"NetClient_Startup 失败，错误码: {self.get_last_error()}")
            self.lib = None
            self.mock = True
            return
        self.is_loaded = True
        logger.info(f"天地伟业 NetSDK 加载成功: {self.dll_path}")

    @classmethod
    def get_instance(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def _bind(self):
        lib, i32, u32, vp = self.lib, ctypes.c_int32, ctypes.c_uint32, ctypes.c_void_p
        for name in ("NetClient_Startup", "NetClient_Cleanup", "NetClient_GetLastError"):
            getattr(lib, name).restype = i32
        lib.NetClient_Logon.argtypes = [ctypes.c_char_p] * 5 + [i32]
        lib.NetClient_Logon.restype = i32
        lib.NetClient_Logoff.argtypes = [i32]; lib.NetClient_Logoff.restype = i32
        lib.NetClient_GetChannelNum.argtypes = [i32, ctypes.POINTER(i32)]
        lib.NetClient_GetChannelNum.restype = i32
        lib.NetClient_StartRecv.argtypes = [ctypes.POINTER(u32), ctypes.POINTER(st.CLIENTINFO), vp]
        lib.NetClient_StartRecv.restype = i32
        lib.NetClient_StopRecv.argtypes = [u32]; lib.NetClient_StopRecv.restype = i32
        lib.NetClient_StartCaptureData.argtypes = [ctypes.c_ulong]
        lib.NetClient_StartCaptureData.restype = i32
        lib.NetClient_StartPlay.argtypes = [u32, vp, st.RECT, u32]
        lib.NetClient_StartPlay.restype = i32
        lib.NetClient_StopPlay.argtypes = [u32]; lib.NetClient_StopPlay.restype = i32
        lib.NetClient_DeviceCtrl.argtypes = [i32, i32, i32, i32, i32]
        lib.NetClient_DeviceCtrl.restype = i32
        lib.NetClient_CapturePicture.argtypes = [u32, i32, ctypes.c_char_p]
        lib.NetClient_CapturePicture.restype = i32
        lib.NetClient_StartCaptureFile.argtypes = [u32, ctypes.c_char_p, i32]
        lib.NetClient_StartCaptureFile.restype = i32
        lib.NetClient_StopCaptureFile.argtypes = [u32]
        lib.NetClient_StopCaptureFile.restype = i32
        lib.NetClient_PlayBack.argtypes = [ctypes.POINTER(u32), i32, ctypes.POINTER(st.PlayerParam), vp]
        lib.NetClient_PlayBack.restype = i32
        lib.NetClient_PlayBackControl.argtypes = [ctypes.c_ulong, i32, vp, i32, vp, ctypes.POINTER(i32)]
        lib.NetClient_PlayBackControl.restype = i32
        lib.NetClient_StopPlayBack.argtypes = [ctypes.c_ulong]
        lib.NetClient_StopPlayBack.restype = i32
        lib.NetClient_GetDownloadPos.argtypes = [ctypes.c_ulong, ctypes.POINTER(i32)]
        lib.NetClient_GetDownloadPos.restype = i32
        lib.NetClient_StopDownload.argtypes = [ctypes.c_ulong]
        lib.NetClient_StopDownload.restype = i32

    @property
    def is_available(self):
        return self.is_loaded and self.lib is not None

    def get_last_error(self):
        if self.lib is not None:
            try:
                return int(self.lib.NetClient_GetLastError())
            except Exception:
                return -1
        return -1


def _file_time(dt: datetime) -> st.NVS_FILE_TIME:
    t = st.NVS_FILE_TIME()
    t.iYear, t.iMonth, t.iDay = dt.year, dt.month, dt.day
    t.iHour, t.iMinute, t.iSecond = dt.hour, dt.minute, dt.second
    return t


class TiandyNativeDriver:
    """Channels are 1-based outside, 0-based in the SDK."""

    def __init__(self):
        self.sdk = NVSSDKLibrary.get_instance()

    @property
    def is_available(self):
        return self.sdk.is_available

    @property
    def is_mock(self):
        return self.sdk.mock

    def login(self, ip, port, user, password):
        if not self.is_available:
            logger.info(f"[模拟模式] 模拟登录天地伟业设备 {ip}:{port}")
            return 6001, 4
        logon_id = self.sdk.lib.NetClient_Logon(
            b"", ip.encode("utf-8"), user.encode("utf-8"),
            password.encode("utf-8"), b"", int(port) or DEFAULT_PORT)
        if logon_id < 0:
            logger.error(f"天地伟业登录失败 {ip}:{port}，错误码: {self.sdk.get_last_error()}")
            return None, 0
        chan_num = ctypes.c_int32(0)
        self.sdk.lib.NetClient_GetChannelNum(logon_id, ctypes.byref(chan_num))
        logger.info(f"天地伟业登录成功 {ip}:{port} logon={logon_id} 通道数={chan_num.value}")
        return int(logon_id), int(chan_num.value)

    def logout(self, logon_id):
        if not self.is_available or logon_id is None or logon_id < 0:
            return True
        return self.sdk.lib.NetClient_Logoff(int(logon_id)) >= 0

    def get_channels(self, logon_id, channel_hint=0):
        n = channel_hint or 4
        return [ChannelInfo(channel_no=i + 1, name=f"天地伟业通道{i + 1}",
                            is_online=True, is_ptz=True) for i in range(n)]

    def start_real_play(self, logon_id, channel_no, win_id, stream_type=0, ip=""):
        if not self.is_available:
            logger.info(f"[模拟模式] 天地伟业预览 通道{channel_no} win={win_id}")
            return 10000 + channel_no
        info = st.CLIENTINFO()
        info.m_iServerID = int(logon_id)
        info.m_iChannelNo = int(channel_no) - 1
        info.m_cRemoteIP = ip.encode("utf-8")[:15]
        info.m_iNetMode = 1  # TCP
        info.m_iStreamNO = int(stream_type)
        info.m_iPosition = -1
        con_id = ctypes.c_uint32(0)
        if self.sdk.lib.NetClient_StartRecv(ctypes.byref(con_id), ctypes.byref(info), None) < 0:
            logger.error(f"天地伟业 StartRecv 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
            return None
        self.sdk.lib.NetClient_StartCaptureData(con_id.value)
        if win_id:
            rect = st.RECT(0, 0, 0, 0)
            if self.sdk.lib.NetClient_StartPlay(con_id.value, ctypes.c_void_p(win_id), rect, 0) < 0:
                logger.error(f"天地伟业 StartPlay 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
                self.sdk.lib.NetClient_StopRecv(con_id.value)
                return None
        return int(con_id.value)

    def stop_real_play(self, con_id):
        if not self.is_available or not con_id:
            return True
        self.sdk.lib.NetClient_StopPlay(int(con_id))
        return self.sdk.lib.NetClient_StopRecv(int(con_id)) >= 0

    def ptz_control(self, logon_id, channel_no, action_code, speed=4):
        if not self.is_available:
            logger.info(f"[模拟模式] 天地伟业 PTZ 通道{channel_no} action={action_code} speed={speed}")
            return True
        ok = self.sdk.lib.NetClient_DeviceCtrl(
            int(logon_id), int(channel_no) - 1, int(action_code), int(speed), 0)
        if ok < 0:
            logger.error(f"天地伟业 PTZ 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
        return ok >= 0

    def capture_picture(self, con_id, save_path):
        if not self.is_available:
            return True
        pic_type = 1 if save_path.lower().endswith((".jpg", ".jpeg")) else 0
        return self.sdk.lib.NetClient_CapturePicture(
            int(con_id), pic_type, save_path.encode("utf-8")) >= 0

    def start_record(self, con_id, save_path):
        if not self.is_available:
            return True
        return self.sdk.lib.NetClient_StartCaptureFile(
            int(con_id), save_path.encode("utf-8"), 0) >= 0

    def stop_record(self, con_id):
        if not self.is_available:
            return True
        return self.sdk.lib.NetClient_StopCaptureFile(int(con_id)) >= 0

    def _player_param(self, logon_id, channel_no, begin, end, local_file=""):
        p = st.PlayerParam()
        p.iSize = ctypes.sizeof(st.PlayerParam)
        p.iLogonID = int(logon_id)
        p.iChannNo = int(channel_no) - 1
        p.tBeginTime = _file_time(begin)
        p.tEndTime = _file_time(end)
        p.iPlayerType = st.PLAYBACK_TYPE_TIME
        p.cLocalFilename = local_file.encode("utf-8")[:255]
        p.iSpeed = 1
        return p

    def start_playback(self, logon_id, channel_no, win_id, begin, end):
        if not self.is_available:
            return 11000 + channel_no
        param = self._player_param(logon_id, channel_no, begin, end)
        con_id = ctypes.c_uint32(0)
        ret = self.sdk.lib.NetClient_PlayBack(
            ctypes.byref(con_id), st.DOWNLOAD_CMD_TIMESPAN,
            ctypes.byref(param), ctypes.c_void_p(win_id) if win_id else None)
        if ret < 0:
            logger.error(f"天地伟业 PlayBack 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
            return None
        return int(con_id.value)

    def playback_control(self, con_id, ctrl_code, value=None):
        if not self.is_available:
            return True, value
        buf = ctypes.c_int32(value or 0)
        out_len = ctypes.c_int32(0)
        in_buf = ctypes.byref(buf) if value is not None else None
        ok = self.sdk.lib.NetClient_PlayBackControl(
            int(con_id), int(ctrl_code), in_buf, 0, None, ctypes.byref(out_len))
        return ok >= 0, int(buf.value)

    def stop_playback(self, con_id):
        if not self.is_available or not con_id:
            return True
        return self.sdk.lib.NetClient_StopPlayBack(int(con_id)) >= 0

    def start_download(self, logon_id, channel_no, begin, end, save_path):
        # Timespan playback with a local filename doubles as download in this SDK.
        if not self.is_available:
            return 12000 + channel_no
        param = self._player_param(logon_id, channel_no, begin, end, save_path)
        con_id = ctypes.c_uint32(0)
        ret = self.sdk.lib.NetClient_PlayBack(
            ctypes.byref(con_id), st.DOWNLOAD_CMD_TIMESPAN, ctypes.byref(param), None)
        if ret < 0:
            logger.error(f"天地伟业下载失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
            return None
        return int(con_id.value)

    def get_download_pos(self, con_id):
        if not self.is_available:
            return -1
        pos = ctypes.c_int32(-1)
        if self.sdk.lib.NetClient_GetDownloadPos(int(con_id), ctypes.byref(pos)) < 0:
            return -1
        return int(pos.value)

    def stop_download(self, con_id):
        if not self.is_available or not con_id:
            return True
        if self.sdk.lib.NetClient_StopDownload(int(con_id)) >= 0:
            return True
        return self.stop_playback(con_id)
