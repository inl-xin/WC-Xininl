# -*- coding: utf-8 -*-
"""Tiandy (天地伟业) adapter over NetSDK NVSSDK.dll; preview renders into HWND."""
from datetime import datetime
from typing import Dict, List

from core.base_adapter import (
    BaseDeviceAdapter, ChannelInfo, DeviceInfo, PlaybackCommand,
    PTZCommand, RecordSegment,
)
from core.logger import get_logger
from adapters.tiandy import structures as st
from adapters.tiandy.driver import DEFAULT_PORT, TiandyNativeDriver

logger = get_logger("TiandyAdapter")

_PTZ_MAP = {
    PTZCommand.UP: (st.MOVE_UP, st.MOVE_UP_STOP),
    PTZCommand.DOWN: (st.MOVE_DOWN, st.MOVE_DOWN_STOP),
    PTZCommand.LEFT: (st.MOVE_LEFT, st.MOVE_LEFT_STOP),
    PTZCommand.RIGHT: (st.MOVE_RIGHT, st.MOVE_RIGHT_STOP),
    PTZCommand.UP_LEFT: (st.MOVE_UP_LEFT, st.MOVE_UP_LEFT_STOP),
    PTZCommand.UP_RIGHT: (st.MOVE_UP_RIGHT, st.MOVE_UP_RIGHT_STOP),
    PTZCommand.DOWN_LEFT: (st.MOVE_DOWN_LEFT, st.MOVE_DOWN_LEFT_STOP),
    PTZCommand.DOWN_RIGHT: (st.MOVE_DOWN_RIGHT, st.MOVE_DOWN_RIGHT_STOP),
    PTZCommand.ZOOM_IN: (st.ZOOM_BIG, st.ZOOM_BIG_STOP),
    PTZCommand.ZOOM_OUT: (st.ZOOM_SMALL, st.ZOOM_SMALL_STOP),
    PTZCommand.FOCUS_NEAR: (st.FOCUS_NEAR, st.FOCUS_NEAR_STOP),
    PTZCommand.FOCUS_FAR: (st.FOCUS_FAR, st.FOCUS_FAR_STOP),
    PTZCommand.IRIS_OPEN: (st.IRIS_OPEN, st.IRIS_OPEN_STOP),
    PTZCommand.IRIS_CLOSE: (st.IRIS_CLOSE, st.IRIS_CLOSE_STOP),
}


class TiandyAdapter(BaseDeviceAdapter):
    def __init__(self, device_info: DeviceInfo):
        super().__init__(device_info)
        self._driver = None  # lazy: SDK loads on first use
        self._logon_id = -1
        self._channel_hint = 0
        self._handles: Dict[int, int] = {}
        self._next_session = 1

    @property
    def driver(self):
        if self._driver is None:
            self._driver = TiandyNativeDriver()
        return self._driver

    @driver.setter
    def driver(self, value):
        self._driver = value

    def _new_session(self, native):
        s = self._next_session; self._next_session += 1
        self._handles[s] = native
        return s

    def _native(self, session_id):
        return self._handles.get(session_id, 0)

    def login(self):
        port = self.device_info.port or DEFAULT_PORT
        logon_id, chan_num = self.driver.login(
            self.device_info.ip, port,
            self.device_info.username, self.device_info.password)
        if logon_id is None:
            self._is_logged_in = False
            return False
        self._logon_id = logon_id
        self._channel_hint = chan_num
        self._is_logged_in = True
        if not self.device_info.vendor:
            self.device_info.vendor = "天地伟业"
        return True

    def logout(self):
        for s in list(self._handles):
            self.stop_real_play(s)
        ok = self.driver.logout(self._logon_id) if self._driver is not None else True
        self._logon_id = -1
        self._is_logged_in = False
        return ok

    def get_channels(self):
        if not self._is_logged_in:
            return []
        channels = self.driver.get_channels(self._logon_id, self._channel_hint)
        for ch in channels:
            ch.device_id = self.device_info.device_id
        return channels

    def start_real_play(self, channel_no, win_id, stream_type=0):
        if not self._is_logged_in:
            return -1
        handle = self.driver.start_real_play(
            self._logon_id, channel_no, win_id, stream_type, self.device_info.ip)
        return self._new_session(handle) if handle else -1

    def stop_real_play(self, play_handle):
        native = self._handles.pop(play_handle, 0)
        return self.driver.stop_real_play(native) if native else True

    def capture_picture(self, play_handle, save_path):
        native = self._native(play_handle)
        return self.driver.capture_picture(native, save_path) if native else False

    def start_record(self, play_handle, save_path):
        native = self._native(play_handle)
        return self.driver.start_record(native, save_path) if native else False

    def stop_record(self, play_handle):
        native = self._native(play_handle)
        return self.driver.stop_record(native) if native else False

    def ptz_control(self, channel_no, command, stop=False, speed=4, play_handle=-1):
        if not self._is_logged_in:
            return False
        start_code, stop_code = _PTZ_MAP.get(command, (0, 0))
        code = stop_code if stop else start_code
        return self.driver.ptz_control(self._logon_id, channel_no, code, speed) if code else False

    def find_records(self, channel_no, start_time, end_time):
        # Record query goes through Query_V4/GetQueryResult_V4 with vendor
        # command structs not yet verified on hardware; return empty rather
        # than fabricating segments. Playback by time works without it.
        logger.info("天地伟业录像查询未实现（Query_V4 待真机验证），返回空")
        return []

    def start_playback_by_time(self, channel_no, win_id, start_time, end_time):
        if not self._is_logged_in:
            return -1
        handle = self.driver.start_playback(
            self._logon_id, channel_no, win_id, start_time, end_time)
        return self._new_session(handle) if handle else -1

    def playback_control(self, playback_handle, command, param=0):
        native = self._native(playback_handle)
        if not native:
            return False
        codes = {
            PlaybackCommand.PAUSE: st.PLAY_CONTROL_PAUSE,
            PlaybackCommand.START: st.PLAY_CONTROL_PLAY,
            PlaybackCommand.RESTART: st.PLAY_CONTROL_PLAY,
            PlaybackCommand.NORMAL: st.PLAY_CONTROL_PLAY,
            PlaybackCommand.FAST: st.PLAY_CONTROL_FAST_FORWARD,
            PlaybackCommand.SLOW: st.PLAY_CONTROL_SLOW_FORWARD,
            PlaybackCommand.STEP_FRAME: st.PLAY_CONTROL_STEPFORWARD,
        }
        if command == PlaybackCommand.SET_POS:
            return self.driver.playback_control(
                native, st.PLAY_CONTROL_SEEK, max(0, min(100, param)))[0]
        if command == PlaybackCommand.GET_POS:
            return self.get_playback_pos(playback_handle) >= 0
        code = codes.get(command)
        return self.driver.playback_control(native, code)[0] if code else False

    def get_playback_pos(self, playback_handle):
        native = self._native(playback_handle)
        if not native:
            return 0
        ok, pos = self.driver.playback_control(native, st.PLAY_CONTROL_GET_PROCESS, 0)
        return max(0, min(100, pos or 0)) if ok else 0

    def stop_playback(self, playback_handle):
        native = self._handles.pop(playback_handle, 0)
        return self.driver.stop_playback(native) if native else True

    def download_record_by_time(self, channel_no, start_time, end_time, save_path):
        if not self._is_logged_in:
            return -1
        handle = self.driver.start_download(
            self._logon_id, channel_no, start_time, end_time, save_path)
        return self._new_session(handle) if handle else -1

    def get_download_pos(self, download_handle):
        native = self._native(download_handle)
        return self.driver.get_download_pos(native) if native else 0

    def stop_download(self, download_handle):
        native = self._handles.pop(download_handle, 0)
        return self.driver.stop_download(native) if native else True
