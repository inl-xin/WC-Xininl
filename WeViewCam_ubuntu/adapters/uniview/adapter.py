# -*- coding: utf-8 -*-
"""
Uniview (宇视) device adapter implementing BaseDeviceAdapter over NetDEVSDK.
Preview renders directly into the native window handle (HWND) via
NETDEV_RealPlay, same model as the Hikvision/Dahua adapters.
"""

from datetime import datetime
from typing import Dict, List

from core.base_adapter import (
    BaseDeviceAdapter, ChannelInfo, DeviceInfo, PlaybackCommand,
    PTZCommand, RecordSegment,
)
from core.logger import get_logger
from adapters.uniview import structures as st
from adapters.uniview.driver import DEFAULT_PORT, UniviewNativeDriver

logger = get_logger("UniviewAdapter")

# PTZCommand -> (start code, stop code). Direction stops share MOVE_STOP.
_PTZ_MAP = {
    PTZCommand.UP: (st.NETDEV_PTZ_TILTUP, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.DOWN: (st.NETDEV_PTZ_TILTDOWN, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.LEFT: (st.NETDEV_PTZ_PANLEFT, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.RIGHT: (st.NETDEV_PTZ_PANRIGHT, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.UP_LEFT: (st.NETDEV_PTZ_LEFTUP, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.UP_RIGHT: (st.NETDEV_PTZ_RIGHTUP, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.DOWN_LEFT: (st.NETDEV_PTZ_LEFTDOWN, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.DOWN_RIGHT: (st.NETDEV_PTZ_RIGHTDOWN, st.NETDEV_PTZ_MOVE_STOP),
    PTZCommand.ZOOM_IN: (st.NETDEV_PTZ_ZOOMTELE, st.NETDEV_PTZ_ZOOMTELE_STOP),
    PTZCommand.ZOOM_OUT: (st.NETDEV_PTZ_ZOOMWIDE, st.NETDEV_PTZ_ZOOMWIDE_STOP),
    PTZCommand.FOCUS_NEAR: (st.NETDEV_PTZ_FOCUSNEAR, st.NETDEV_PTZ_FOCUSNEAR_STOP),
    PTZCommand.FOCUS_FAR: (st.NETDEV_PTZ_FOCUSFAR, st.NETDEV_PTZ_FOCUSFAR_STOP),
    PTZCommand.IRIS_OPEN: (st.NETDEV_PTZ_IRISOPEN, st.NETDEV_PTZ_IRISOPEN_STOP),
    PTZCommand.IRIS_CLOSE: (st.NETDEV_PTZ_IRISCLOSE, st.NETDEV_PTZ_IRISCLOSE_STOP),
}


class UniviewAdapter(BaseDeviceAdapter):
    def __init__(self, device_info: DeviceInfo):
        super().__init__(device_info)
        self._driver = None  # lazy: SDK loads on first use
        self._user_handle = 0
        self._channel_hint = 0
        self._play_handles: Dict[int, int] = {}       # session id -> native handle
        self._playback_ranges: Dict[int, tuple] = {}  # session id -> (begin, end) epoch
        self._next_session = 1

    @property
    def driver(self):
        if self._driver is None:
            self._driver = UniviewNativeDriver()
        return self._driver

    @driver.setter
    def driver(self, value):
        self._driver = value

    def _new_session(self, native_handle: int) -> int:
        session = self._next_session
        self._next_session += 1
        self._play_handles[session] = native_handle
        return session

    def _native(self, session_id: int) -> int:
        return self._play_handles.get(session_id, 0)

    # -- session ---------------------------------------------------------
    def login(self) -> bool:
        port = self.device_info.port or DEFAULT_PORT
        handle, dev_info = self.driver.login(
            self.device_info.ip, port,
            self.device_info.username, self.device_info.password)
        if not handle:
            self._is_logged_in = False
            return False
        self._user_handle = handle
        self._channel_hint = int(getattr(dev_info, "dwChannelNum", 0) or 0)
        self._is_logged_in = True
        if not self.device_info.vendor:
            self.device_info.vendor = "宇视"
        return True

    def logout(self) -> bool:
        for session in list(self._play_handles):
            self.stop_real_play(session)
        ok = self.driver.logout(self._user_handle) if self._driver is not None else True
        self._user_handle = 0
        self._is_logged_in = False
        return ok

    def get_channels(self) -> List[ChannelInfo]:
        if not self._is_logged_in:
            return []
        channels = self.driver.get_channels(self._user_handle, self._channel_hint)
        for ch in channels:
            ch.device_id = self.device_info.device_id
        return channels

    # -- live ------------------------------------------------------------
    def start_real_play(self, channel_no: int, win_id: int, stream_type: int = 0) -> int:
        if not self._is_logged_in:
            return -1
        handle = self.driver.start_real_play(self._user_handle, channel_no, win_id, stream_type)
        return self._new_session(handle) if handle else -1

    def stop_real_play(self, play_handle: int) -> bool:
        native = self._play_handles.pop(play_handle, 0)
        return self.driver.stop_real_play(native) if native else True

    def capture_picture(self, play_handle: int, save_path: str) -> bool:
        native = self._native(play_handle)
        return self.driver.capture_picture(native, save_path) if native else False

    def start_record(self, play_handle: int, save_path: str) -> bool:
        native = self._native(play_handle)
        return self.driver.start_record(native, save_path) if native else False

    def stop_record(self, play_handle: int) -> bool:
        native = self._native(play_handle)
        return self.driver.stop_record(native) if native else False

    # -- PTZ -------------------------------------------------------------
    def ptz_control(self, channel_no: int, command: PTZCommand, stop: bool = False,
                    speed: int = 4, play_handle: int = -1) -> bool:
        if not self._is_logged_in:
            return False
        start_code, stop_code = _PTZ_MAP.get(command, (0, st.NETDEV_PTZ_ALLSTOP))
        code = stop_code if stop else start_code
        if not code:
            return False
        return self.driver.ptz_control(self._user_handle, channel_no, code, speed)

    # -- playback --------------------------------------------------------
    def find_records(self, channel_no: int, start_time: datetime,
                     end_time: datetime) -> List[RecordSegment]:
        if not self._is_logged_in:
            return []
        files = self.driver.find_files(
            self._user_handle, channel_no,
            int(start_time.timestamp()), int(end_time.timestamp()))
        segments = []
        for f in files:
            segments.append(RecordSegment(
                channel_no=channel_no,
                start_time=datetime.fromtimestamp(f.tBeginTime),
                end_time=datetime.fromtimestamp(f.tEndTime),
                file_name=f.szFileName.decode("utf-8", errors="replace").strip("\x00"),
                file_size=int(f.udwFileSize),
                record_type="schedule",
            ))
        return segments

    def start_playback_by_time(self, channel_no: int, win_id: int,
                               start_time: datetime, end_time: datetime) -> int:
        if not self._is_logged_in:
            return -1
        begin, end = int(start_time.timestamp()), int(end_time.timestamp())
        handle = self.driver.start_playback(self._user_handle, channel_no, win_id, begin, end)
        if not handle:
            return -1
        session = self._new_session(handle)
        self._playback_ranges[session] = (begin, end)
        return session

    def playback_control(self, playback_handle: int, command: PlaybackCommand,
                         param: int = 0) -> bool:
        native = self._native(playback_handle)
        if not native:
            return False
        if command == PlaybackCommand.PAUSE:
            return self.driver.playback_control(native, st.NETDEV_PLAY_CTRL_PAUSE)[0]
        if command in (PlaybackCommand.START, PlaybackCommand.RESTART, PlaybackCommand.NORMAL):
            ok, _ = self.driver.playback_control(native, st.NETDEV_PLAY_CTRL_RESUME)
            if command == PlaybackCommand.NORMAL:
                self.driver.playback_control(native, st.NETDEV_PLAY_CTRL_SETPLAYSPEED, 0)
            return ok
        if command in (PlaybackCommand.FAST, PlaybackCommand.SLOW):
            # Speed steps are SDK-defined; param carries the step when given.
            step = param or (1 if command == PlaybackCommand.FAST else -1)
            return self.driver.playback_control(
                native, st.NETDEV_PLAY_CTRL_SETPLAYSPEED, step)[0]
        if command == PlaybackCommand.STEP_FRAME:
            return self.driver.playback_control(
                native, st.NETDEV_PLAY_CTRL_SET_SINGLE_FRAME_SPEED)[0]
        if command == PlaybackCommand.SET_POS:
            begin, end = self._playback_ranges.get(playback_handle, (0, 0))
            if end <= begin:
                return False
            target = begin + (end - begin) * max(0, min(100, param)) // 100
            return self.driver.playback_control(
                native, st.NETDEV_PLAY_CTRL_SETPLAYTIME, target)[0]
        if command == PlaybackCommand.GET_POS:
            return self.get_playback_pos(playback_handle) >= 0
        return False

    def get_playback_pos(self, playback_handle: int) -> int:
        native = self._native(playback_handle)
        begin, end = self._playback_ranges.get(playback_handle, (0, 0))
        if not native or end <= begin:
            return 0
        ok, current = self.driver.playback_control(native, st.NETDEV_PLAY_CTRL_GETPLAYTIME)
        if not ok or current is None:
            return 0
        return max(0, min(100, (current - begin) * 100 // (end - begin)))

    def stop_playback(self, playback_handle: int) -> bool:
        native = self._play_handles.pop(playback_handle, 0)
        self._playback_ranges.pop(playback_handle, None)
        return self.driver.stop_playback(native) if native else True

    # -- download --------------------------------------------------------
    def download_record_by_time(self, channel_no: int, start_time: datetime,
                                end_time: datetime, save_path: str) -> int:
        if not self._is_logged_in:
            return -1
        handle = self.driver.start_download(
            self._user_handle, channel_no,
            int(start_time.timestamp()), int(end_time.timestamp()), save_path)
        return self._new_session(handle) if handle else -1

    def get_download_pos(self, download_handle: int) -> int:
        # NetDEVSDK V2.7 has no download-progress query for GetFileByTime;
        # report -1 (unknown) instead of fabricating a percentage.
        return -1 if self._native(download_handle) else 0

    def stop_download(self, download_handle: int) -> bool:
        native = self._play_handles.pop(download_handle, 0)
        return self.driver.stop_download(native) if native else True
