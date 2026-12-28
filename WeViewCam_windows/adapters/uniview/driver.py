# -*- coding: utf-8 -*-
"""
Uniview NetDEVSDK native driver (ctypes).
Loads NetDEVSDK.dll from sdk/uniview/win64/ next to the app (same layout as
sdk/hikvision/win64, sdk/dahua/win64). When the DLL is missing, the platform
is not Windows, or UNIVIEW_SDK_MOCK=1, the driver runs in mock mode and every
call returns simulated success so UI/tests work without hardware.
"""

import ctypes
import os
import sys
import threading
from typing import List, Optional, Tuple

from core.base_adapter import ChannelInfo
from core.logger import get_logger
from adapters.uniview import structures as st

logger = get_logger("UniviewDriver")

# Uniview private-protocol default port (IPC/NVR SDK login).
DEFAULT_PORT = 80


def _sdk_dir_candidates() -> List[str]:
    here = os.path.dirname(os.path.abspath(__file__))
    roots = [
        os.path.dirname(os.path.dirname(here)),          # app root (dev tree)
        os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else "",
        os.getcwd(),
    ]
    out = []
    for root in roots:
        if root:
            out.append(os.path.join(root, "sdk", "uniview", "win64"))
    return out


class NetDEVSDKLibrary:
    """Singleton loader + NETDEV_Init/Cleanup lifecycle."""

    _instance = None
    _lock = threading.Lock()

    def __init__(self):
        self.lib = None
        self.is_loaded = False
        self.mock = os.environ.get("UNIVIEW_SDK_MOCK", "") == "1"
        self.dll_path = ""
        if self.mock:
            logger.info("[模拟模式] UNIVIEW_SDK_MOCK=1，宇视 SDK 不加载")
            return
        if sys.platform != "win32":
            logger.warning("宇视 NetDEVSDK 仅提供 Windows DLL，当前平台进入模拟模式")
            self.mock = True
            return
        for sdk_dir in _sdk_dir_candidates():
            dll = os.path.join(sdk_dir, "NetDEVSDK.dll")
            if not os.path.isfile(dll):
                continue
            try:
                if hasattr(os, "add_dll_directory"):
                    os.add_dll_directory(sdk_dir)
                self.lib = ctypes.WinDLL(dll)
                self.dll_path = dll
                break
            except OSError as exc:
                logger.error(f"加载宇视 NetDEVSDK.dll 失败 {dll}: {exc}")
        if self.lib is None:
            logger.error("未找到 sdk/uniview/win64/NetDEVSDK.dll，宇视适配器进入模拟模式")
            self.mock = True
            return
        self._bind()
        if not self.lib.NETDEV_Init():
            logger.error(f"NETDEV_Init 失败，错误码: {self.get_last_error()}")
            self.lib = None
            self.mock = True
            return
        self.is_loaded = True
        logger.info(f"宇视 NetDEVSDK 加载成功: {self.dll_path}")

    @classmethod
    def get_instance(cls) -> "NetDEVSDKLibrary":
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    def _bind(self):
        lib = self.lib
        vp, i32 = ctypes.c_void_p, ctypes.c_int32
        lib.NETDEV_Init.restype = i32
        lib.NETDEV_Cleanup.restype = i32
        lib.NETDEV_GetLastError.restype = i32
        lib.NETDEV_Login_V30.argtypes = [ctypes.POINTER(st.NETDEV_DEVICE_LOGIN_INFO_S),
                                         ctypes.POINTER(st.NETDEV_SELOG_INFO_S)]
        lib.NETDEV_Login_V30.restype = vp
        lib.NETDEV_Login.argtypes = [ctypes.c_char_p, ctypes.c_int16, ctypes.c_char_p,
                                     ctypes.c_char_p, ctypes.POINTER(st.NETDEV_DEVICE_INFO_S)]
        lib.NETDEV_Login.restype = vp
        lib.NETDEV_Logout.argtypes = [vp]
        lib.NETDEV_Logout.restype = i32
        lib.NETDEV_GetDeviceInfo.argtypes = [vp, ctypes.POINTER(st.NETDEV_DEVICE_INFO_S)]
        lib.NETDEV_GetDeviceInfo.restype = i32
        lib.NETDEV_QueryVideoChlDetailList.argtypes = [
            vp, ctypes.POINTER(i32), ctypes.POINTER(st.NETDEV_VIDEO_CHL_DETAIL_INFO_S)]
        lib.NETDEV_QueryVideoChlDetailList.restype = i32
        lib.NETDEV_RealPlay.argtypes = [vp, ctypes.POINTER(st.NETDEV_PREVIEWINFO_S), vp, vp]
        lib.NETDEV_RealPlay.restype = vp
        lib.NETDEV_StopRealPlay.argtypes = [vp]
        lib.NETDEV_StopRealPlay.restype = i32
        lib.NETDEV_PTZControl_Other.argtypes = [vp, i32, i32, i32]
        lib.NETDEV_PTZControl_Other.restype = i32
        lib.NETDEV_PTZControl.argtypes = [vp, i32, i32]
        lib.NETDEV_PTZControl.restype = i32
        lib.NETDEV_CapturePicture.argtypes = [vp, ctypes.c_char_p, i32]
        lib.NETDEV_CapturePicture.restype = i32
        lib.NETDEV_SaveRealData.argtypes = [vp, ctypes.c_char_p, i32]
        lib.NETDEV_SaveRealData.restype = i32
        lib.NETDEV_StopSaveRealData.argtypes = [vp]
        lib.NETDEV_StopSaveRealData.restype = i32
        lib.NETDEV_FindFile.argtypes = [vp, ctypes.POINTER(st.NETDEV_FILECOND_S)]
        lib.NETDEV_FindFile.restype = vp
        lib.NETDEV_FindNextFile.argtypes = [vp, ctypes.POINTER(st.NETDEV_FINDDATA_S)]
        lib.NETDEV_FindNextFile.restype = i32
        lib.NETDEV_FindClose.argtypes = [vp]
        lib.NETDEV_FindClose.restype = i32
        lib.NETDEV_PlayBackByTime.argtypes = [vp, ctypes.POINTER(st.NETDEV_PLAYBACKCOND_S)]
        lib.NETDEV_PlayBackByTime.restype = vp
        lib.NETDEV_PlayBackControl.argtypes = [vp, i32, vp]
        lib.NETDEV_PlayBackControl.restype = i32
        lib.NETDEV_StopPlayBack.argtypes = [vp]
        lib.NETDEV_StopPlayBack.restype = i32
        lib.NETDEV_GetFileByTime.argtypes = [vp, ctypes.POINTER(st.NETDEV_PLAYBACKCOND_S),
                                             ctypes.c_char_p, i32]
        lib.NETDEV_GetFileByTime.restype = vp
        lib.NETDEV_StopGetFile.argtypes = [vp]
        lib.NETDEV_StopGetFile.restype = i32

    @property
    def is_available(self) -> bool:
        return self.is_loaded and self.lib is not None

    def get_last_error(self) -> int:
        if self.lib is not None:
            try:
                return int(self.lib.NETDEV_GetLastError())
            except Exception:
                return -1
        return -1


class UniviewNativeDriver:
    """Thin wrapper: login / channels / preview / PTZ / playback / download."""

    def __init__(self):
        self.sdk = NetDEVSDKLibrary.get_instance()

    @property
    def is_available(self) -> bool:
        return self.sdk.is_available

    @property
    def is_mock(self) -> bool:
        return self.sdk.mock

    def login(self, ip: str, port: int, user: str, password: str) -> Tuple[Optional[int], Optional[st.NETDEV_DEVICE_INFO_S]]:
        """Return (native user handle as int, device info) or (None, None)."""
        if not self.is_available:
            logger.info(f"[模拟模式] 模拟登录宇视设备 {ip}:{port}")
            info = st.NETDEV_DEVICE_INFO_S()
            info.dwChannelNum = 4
            return 7001, info
        login_info = st.NETDEV_DEVICE_LOGIN_INFO_S()
        login_info.szIPAddr = ip.encode("utf-8")[:259]
        login_info.dwPort = int(port) or DEFAULT_PORT
        login_info.szUserName = user.encode("utf-8")[:131]
        login_info.szPassword = password.encode("utf-8")[:127]
        login_info.dwLoginProto = st.NETDEV_LOGIN_PROTO_PRIVATE
        login_info.dwDeviceType = 0
        se_log = st.NETDEV_SELOG_INFO_S()
        handle = self.sdk.lib.NETDEV_Login_V30(ctypes.byref(login_info), ctypes.byref(se_log))
        if not handle:
            # Fall back to the classic NETDEV_Login used by older firmware/demos.
            logger.warning(f"宇视 Login_V30 失败 {ip}:{port} 错误码 {self.sdk.get_last_error()}，回退 NETDEV_Login")
            dev_info = st.NETDEV_DEVICE_INFO_S()
            handle = self.sdk.lib.NETDEV_Login(
                ip.encode("utf-8"), ctypes.c_int16(int(port) or DEFAULT_PORT),
                user.encode("utf-8"), password.encode("utf-8"), ctypes.byref(dev_info))
            if not handle:
                logger.error(f"宇视设备登录失败 {ip}:{port}，错误码: {self.sdk.get_last_error()}")
                return None, None
            return int(handle), dev_info
        dev_info = st.NETDEV_DEVICE_INFO_S()
        if not self.sdk.lib.NETDEV_GetDeviceInfo(ctypes.c_void_p(handle), ctypes.byref(dev_info)):
            logger.warning(f"宇视 GetDeviceInfo 失败，错误码: {self.sdk.get_last_error()}")
        logger.info(f"宇视设备登录成功 {ip}:{port}，通道数: {dev_info.dwChannelNum}")
        return int(handle), dev_info

    def logout(self, user_handle: int) -> bool:
        if not self.is_available or not user_handle:
            return True
        return bool(self.sdk.lib.NETDEV_Logout(ctypes.c_void_p(user_handle)))

    def get_channels(self, user_handle: int, channel_hint: int = 0) -> List[ChannelInfo]:
        if not self.is_available:
            return [ChannelInfo(channel_no=i + 1, name=f"宇视通道{i + 1}", is_online=True, is_ptz=True)
                    for i in range(max(channel_hint, 4))]
        count = ctypes.c_int32(max(channel_hint, 256))
        buf = (st.NETDEV_VIDEO_CHL_DETAIL_INFO_S * count.value)()
        ok = self.sdk.lib.NETDEV_QueryVideoChlDetailList(
            ctypes.c_void_p(user_handle), ctypes.byref(count), buf)
        if not ok or count.value <= 0:
            logger.warning(f"宇视 QueryVideoChlDetailList 失败/为空，错误码: {self.sdk.get_last_error()}，按通道数兜底")
            n = channel_hint or 1
            return [ChannelInfo(channel_no=i + 1, name=f"通道{i + 1}", is_online=True)
                    for i in range(n)]
        channels = []
        for item in buf[:count.value]:
            name = item.szChnName.decode("utf-8", errors="replace").strip("\x00") \
                or f"通道{item.dwChannelID}"
            channels.append(ChannelInfo(
                channel_no=int(item.dwChannelID),
                name=name,
                is_online=item.enStatus == st.NETDEV_CHL_STATUS_ONLINE,
                is_ptz=bool(item.bPtzSupported),
                extra={"uniview_status": int(item.enStatus), "stream_num": int(item.dwStreamNum)},
            ))
        return channels

    def start_real_play(self, user_handle: int, channel_no: int, win_id: int,
                        stream_type: int = 0) -> Optional[int]:
        if not self.is_available:
            logger.info(f"[模拟模式] 宇视预览 通道{channel_no} win={win_id}")
            return 8000 + channel_no
        preview = st.NETDEV_PREVIEWINFO_S()
        preview.dwChannelID = int(channel_no)
        preview.dwStreamType = (st.NETDEV_LIVE_STREAM_INDEX_MAIN if stream_type == 0
                                else st.NETDEV_LIVE_STREAM_INDEX_AUX)
        preview.dwLinkMode = st.NETDEV_TRANSPROTOCAL_RTPTCP
        preview.hPlayWnd = win_id or None
        handle = self.sdk.lib.NETDEV_RealPlay(
            ctypes.c_void_p(user_handle), ctypes.byref(preview), None, None)
        if not handle:
            logger.error(f"宇视 RealPlay 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
            return None
        return int(handle)

    def stop_real_play(self, play_handle: int) -> bool:
        if not self.is_available or not play_handle:
            return True
        return bool(self.sdk.lib.NETDEV_StopRealPlay(ctypes.c_void_p(play_handle)))

    def ptz_control(self, user_handle: int, channel_no: int, ptz_code: int, speed: int = 4) -> bool:
        if not self.is_available:
            logger.info(f"[模拟模式] 宇视 PTZ 通道{channel_no} code=0x{ptz_code:04X} speed={speed}")
            return True
        # NETDEV_PTZControl_Other works without a preview handle.
        ok = self.sdk.lib.NETDEV_PTZControl_Other(
            ctypes.c_void_p(user_handle), int(channel_no), int(ptz_code), int(speed))
        if not ok:
            logger.error(f"宇视 PTZ 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
        return bool(ok)

    def capture_picture(self, play_handle: int, save_path: str) -> bool:
        if not self.is_available:
            return True
        mode = 1 if save_path.lower().endswith((".jpg", ".jpeg")) else 0
        return bool(self.sdk.lib.NETDEV_CapturePicture(
            ctypes.c_void_p(play_handle), save_path.encode("utf-8"), mode))

    def start_record(self, play_handle: int, save_path: str) -> bool:
        if not self.is_available:
            return True
        return bool(self.sdk.lib.NETDEV_SaveRealData(
            ctypes.c_void_p(play_handle), save_path.encode("utf-8"), st.NETDEV_MEDIA_FILE_MP4))

    def stop_record(self, play_handle: int) -> bool:
        if not self.is_available:
            return True
        return bool(self.sdk.lib.NETDEV_StopSaveRealData(ctypes.c_void_p(play_handle)))

    def find_files(self, user_handle: int, channel_no: int,
                   begin_epoch: int, end_epoch: int) -> List[st.NETDEV_FINDDATA_S]:
        if not self.is_available:
            return []
        cond = st.NETDEV_FILECOND_S()
        cond.dwChannelID = int(channel_no)
        cond.dwStreamType = st.NETDEV_LIVE_STREAM_INDEX_MAIN
        cond.dwFileType = st.NETDEV_STORE_TYPE_EVENT_ALL_TYPE
        cond.tBeginTime = int(begin_epoch)
        cond.tEndTime = int(end_epoch)
        find_handle = self.sdk.lib.NETDEV_FindFile(ctypes.c_void_p(user_handle), ctypes.byref(cond))
        if not find_handle:
            logger.warning(f"宇视 FindFile 失败，错误码: {self.sdk.get_last_error()}")
            return []
        results = []
        try:
            while True:
                data = st.NETDEV_FINDDATA_S()
                if not self.sdk.lib.NETDEV_FindNextFile(ctypes.c_void_p(find_handle), ctypes.byref(data)):
                    break
                results.append(data)
                if len(results) >= 10000:
                    break
        finally:
            self.sdk.lib.NETDEV_FindClose(ctypes.c_void_p(find_handle))
        return results

    def _playback_cond(self, channel_no: int, win_id: int,
                       begin_epoch: int, end_epoch: int) -> st.NETDEV_PLAYBACKCOND_S:
        cond = st.NETDEV_PLAYBACKCOND_S()
        cond.dwChannelID = int(channel_no)
        cond.tBeginTime = int(begin_epoch)
        cond.tEndTime = int(end_epoch)
        cond.dwLinkMode = st.NETDEV_TRANSPROTOCAL_RTPTCP
        cond.hPlayWnd = win_id or None
        cond.dwFileType = st.NETDEV_STORE_TYPE_EVENT_ALL_TYPE
        cond.dwStreamIndex = st.NETDEV_LIVE_STREAM_INDEX_MAIN
        return cond

    def start_playback(self, user_handle: int, channel_no: int, win_id: int,
                       begin_epoch: int, end_epoch: int) -> Optional[int]:
        if not self.is_available:
            return 9000 + channel_no
        cond = self._playback_cond(channel_no, win_id, begin_epoch, end_epoch)
        handle = self.sdk.lib.NETDEV_PlayBackByTime(ctypes.c_void_p(user_handle), ctypes.byref(cond))
        if not handle:
            logger.error(f"宇视 PlayBackByTime 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
            return None
        return int(handle)

    def playback_control(self, play_handle: int, ctrl_code: int, value: Optional[int] = None) -> Tuple[bool, Optional[int]]:
        if not self.is_available:
            return True, value
        buf = ctypes.c_int64(value or 0)
        ok = self.sdk.lib.NETDEV_PlayBackControl(
            ctypes.c_void_p(play_handle), int(ctrl_code), ctypes.byref(buf))
        return bool(ok), int(buf.value)

    def stop_playback(self, play_handle: int) -> bool:
        if not self.is_available or not play_handle:
            return True
        return bool(self.sdk.lib.NETDEV_StopPlayBack(ctypes.c_void_p(play_handle)))

    def start_download(self, user_handle: int, channel_no: int,
                       begin_epoch: int, end_epoch: int, save_path: str) -> Optional[int]:
        if not self.is_available:
            return 9500 + channel_no
        cond = self._playback_cond(channel_no, 0, begin_epoch, end_epoch)
        handle = self.sdk.lib.NETDEV_GetFileByTime(
            ctypes.c_void_p(user_handle), ctypes.byref(cond),
            save_path.encode("utf-8"), st.NETDEV_MEDIA_FILE_MP4)
        if not handle:
            logger.error(f"宇视 GetFileByTime 失败 通道{channel_no}，错误码: {self.sdk.get_last_error()}")
            return None
        return int(handle)

    def stop_download(self, download_handle: int) -> bool:
        if not self.is_available or not download_handle:
            return True
        return bool(self.sdk.lib.NETDEV_StopGetFile(ctypes.c_void_p(download_handle)))
