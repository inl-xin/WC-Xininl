# -*- coding: utf-8 -*-
"""
GB/T 28181 device adapter.

Unlike Hikvision/Dahua/ONVIF (platform dials the device), GB28181 devices
register to us: login() starts (or reuses) the shared SIP server and waits
for the device to REGISTER; channels come from the Catalog directory;
preview sends INVITE and forwards the PS/RTP payload to a local UDP port
played by VLC as udp://@:port.

Configuration via DeviceInfo.extra (all optional):
  gb_device_id        20-digit national-standard device ID
                      (default: username if it looks like one, else serial_no)
  gb_server_id        platform SIP ID   (default 34020000002000000001)
  gb_domain           SIP domain        (default first 10 digits of server id)
  gb_sip_port         SIP UDP port      (default 5060, or device_info.port if >0
                                         and != 8000)
  gb_password         Digest password   (default: device_info.password;
                                         empty string disables auth)
  gb_heartbeat_timeout  seconds         (default 180)
  gb_wait_register    seconds to wait in login() (default 5)
  gb_rtp_port_base    first RTP receive port (default 30000)
"""

import itertools
import threading
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from core.base_adapter import (
    BaseDeviceAdapter, ChannelInfo, DeviceInfo, PlaybackCommand,
    PTZCommand, RecordSegment, StreamStatsTracker,
)
from core.logger import get_logger
from adapters.gb28181.sip_server import (
    DEFAULT_SERVER_ID, GB28181Server, PlaySession, valid_gb_id,
    PTZ_DOWN, PTZ_FOCUS_FAR, PTZ_FOCUS_NEAR, PTZ_LEFT, PTZ_RIGHT, PTZ_UP,
    PTZ_ZOOM_IN, PTZ_ZOOM_OUT,
)


def _extra_num(extra, key, default, lo, hi, cast=float):
    """Config values come from device JSON: never let a malformed/huge
    value crash login or pin a thread/port range."""
    try:
        value = cast(extra.get(key, default))
    except (TypeError, ValueError):
        return cast(default)
    return max(cast(lo), min(cast(hi), value))

logger = get_logger("GB28181Adapter")

_PTZ_BITS = {
    PTZCommand.UP: PTZ_UP,
    PTZCommand.DOWN: PTZ_DOWN,
    PTZCommand.LEFT: PTZ_LEFT,
    PTZCommand.RIGHT: PTZ_RIGHT,
    PTZCommand.UP_LEFT: PTZ_UP | PTZ_LEFT,
    PTZCommand.UP_RIGHT: PTZ_UP | PTZ_RIGHT,
    PTZCommand.DOWN_LEFT: PTZ_DOWN | PTZ_LEFT,
    PTZCommand.DOWN_RIGHT: PTZ_DOWN | PTZ_RIGHT,
    PTZCommand.ZOOM_IN: PTZ_ZOOM_IN,
    PTZCommand.ZOOM_OUT: PTZ_ZOOM_OUT,
    PTZCommand.FOCUS_NEAR: PTZ_FOCUS_NEAR,
    PTZCommand.FOCUS_FAR: PTZ_FOCUS_FAR,
}


class _SharedServers:
    """One SIP server per port, shared by all GB28181 device adapters."""

    _lock = threading.Lock()
    _servers: Dict[int, GB28181Server] = {}
    _refcounts: Dict[int, int] = {}

    @classmethod
    def acquire(cls, server: GB28181Server) -> GB28181Server:
        with cls._lock:
            existing = cls._servers.get(server.sip_port)
            if existing is not None:
                if (existing.password != server.password
                        or existing.server_id != server.server_id):
                    # One listener per port: the first config wins.  Say so
                    # loudly instead of silently weakening another device's
                    # auth expectations.
                    logger.warning(
                        f"GB28181 端口 {server.sip_port} 已有共享服务, "
                        f"新设备的服务器ID/密码配置被忽略 (以首个为准)")
                cls._refcounts[server.sip_port] += 1
                return existing
            if not server.start():
                raise OSError(f"GB28181 SIP 端口 {server.sip_port} 启动失败")
            cls._servers[server.sip_port] = server
            cls._refcounts[server.sip_port] = 1
            return server

    @classmethod
    def release(cls, port: int):
        with cls._lock:
            count = cls._refcounts.get(port, 0) - 1
            if count <= 0:
                server = cls._servers.pop(port, None)
                cls._refcounts.pop(port, None)
                if server is not None:
                    server.stop()
            else:
                cls._refcounts[port] = count


class GB28181Adapter(BaseDeviceAdapter):
    """Adapter for GB/T 28181 registered devices (any brand)."""

    _handle_counter = itertools.count(7000)

    def __init__(self, device_info: DeviceInfo):
        super().__init__(device_info)
        extra = device_info.extra or {}
        self.device_id = str(
            extra.get("gb_device_id")
            or (device_info.username if (device_info.username or "").isdigit()
                and len(device_info.username) >= 18 else "")
            or device_info.serial_no
            or ""
        )
        if self.device_id and not valid_gb_id(self.device_id):
            logger.warning(f"GB28181 国标设备 ID 不合法, 已忽略: "
                           f"{self.device_id[:32]!r}")
            self.device_id = ""
        sip_port = _extra_num(extra, "gb_sip_port", 0, 0, 65535, int)
        if not sip_port:
            sip_port = device_info.port if device_info.port not in (0, 8000) else 5060
        self.sip_port = sip_port if 1 <= sip_port <= 65535 else 5060
        self.server_id = str(extra.get("gb_server_id") or DEFAULT_SERVER_ID)
        if not valid_gb_id(self.server_id):
            self.server_id = DEFAULT_SERVER_ID
        self.domain = str(extra.get("gb_domain") or self.server_id[:10])
        if not valid_gb_id(self.domain):
            self.domain = self.server_id[:10]
        # gb_password explicitly set (even empty) wins over device password
        self.gb_password = str(extra["gb_password"]) if "gb_password" in extra \
            else (device_info.password or "")
        self.heartbeat_timeout = _extra_num(
            extra, "gb_heartbeat_timeout", 180, 1, 3600)
        self.wait_register = _extra_num(extra, "gb_wait_register", 5, 0, 30)
        self.rtp_port_base = _extra_num(
            extra, "gb_rtp_port_base", 30000, 1024, 63000, int)
        self._server: Optional[GB28181Server] = None
        self._sessions: Dict[int, PlaySession] = {}       # handle -> session
        self._player_handles: Dict[int, int] = {}         # handle -> VLC handle
        self._channel_ids: Dict[int, str] = {}            # channel_no -> gb id
        self._stats: Dict[int, StreamStatsTracker] = {}
        self._port_counter = itertools.count(0)

    # -- lifecycle -----------------------------------------------------------
    def login(self) -> bool:
        """Start the SIP server and wait for the device to register."""
        if self._server is None:
            server = GB28181Server(
                server_id=self.server_id, domain=self.domain,
                sip_port=self.sip_port, password=self.gb_password,
                heartbeat_timeout=self.heartbeat_timeout)
            try:
                self._server = _SharedServers.acquire(server)
            except OSError as exc:
                logger.error(f"GB28181 登录失败 [{self.device_info.name}]: {exc}")
                return False
        if not self.device_id:
            logger.info(f"GB28181 服务已启动 udp/{self.sip_port}, "
                        f"未配置国标设备 ID, 等待任意设备注册")
            self._is_logged_in = True
            return True
        registered = self._server.wait_registered(self.device_id,
                                                  self.wait_register)
        self._is_logged_in = True  # server is up; device may register later
        if registered:
            logger.info(f"GB28181 设备已注册 [{self.device_info.name}] {self.device_id}")
        else:
            logger.warning(f"GB28181 设备 {self.device_id} 尚未注册 "
                           f"(已等待 {self.wait_register:.0f}s), 服务保持监听, "
                           f"请核对设备国标服务器地址/ID/密码配置")
        return True

    def logout(self) -> bool:
        for handle in list(self._sessions):
            self.stop_real_play(handle)
        if self._server is not None:
            _SharedServers.release(self.sip_port)
            self._server = None
        self._is_logged_in = False
        logger.info(f"GB28181 设备已注销 [{self.device_info.name}]")
        return True

    @property
    def device_online(self) -> bool:
        if self._server is None or not self.device_id:
            return False
        dev = self._server.get_device(self.device_id)
        return bool(dev and dev.online)

    # -- channels --------------------------------------------------------------
    def get_channels(self) -> List[ChannelInfo]:
        if self._server is None:
            self.login()
        dev = self._server.get_device(self.device_id) if self.device_id else None
        if dev is None:
            # No fixed ID configured: adopt the first registered device
            online = [d for d in self._server.devices.values() if d.online]
            if online:
                dev = online[0]
                self.device_id = dev.device_id
                logger.warning(f"GB28181 未配置设备 ID, 已采用首个注册设备 "
                               f"{dev.device_id} (建议配置 gb_device_id 并设密码)")
        if dev is None or not dev.online:
            logger.warning(f"GB28181 设备 {self.device_id or '(未配置)'} 未注册, 无通道")
            return []
        if not dev.channels:
            if self._server.query_catalog(dev.device_id):
                dev.catalog_event.wait(3.0)
        channels: List[ChannelInfo] = []
        self._channel_ids.clear()
        # Prefer leaf channels (Parental=0); keep all if none marked leaf
        items = [c for c in dev.channels if c.get("Parental", "0") == "0"] \
            or list(dev.channels)
        for idx, item in enumerate(items, start=1):
            gb_id = item["DeviceID"]
            self._channel_ids[idx] = gb_id
            status = (item.get("Status") or "ON").upper()
            channels.append(ChannelInfo(
                channel_no=idx,
                name=item.get("Name") or f"通道{idx}",
                is_online=status in ("ON", "ONLINE", "1"),
                is_ptz=True,
                device_id=gb_id,
                extra={"gb_channel_id": gb_id,
                       "manufacturer": item.get("Manufacturer", ""),
                       "model": item.get("Model", "")},
            ))
        logger.info(f"GB28181 通道目录 [{self.device_info.name}]: {len(channels)} 个")
        return channels

    def _resolve_channel_id(self, channel_no: int) -> Optional[str]:
        if channel_no not in self._channel_ids:
            self.get_channels()
        return self._channel_ids.get(channel_no)

    # -- preview -----------------------------------------------------------------
    def start_real_play(self, channel_no: int, win_id: int,
                        stream_type: int = 0) -> int:
        if self._server is None:
            self.login()
        channel_id = self._resolve_channel_id(channel_no)
        if not channel_id:
            logger.error(f"GB28181 预览失败: 通道 {channel_no} 不在目录中")
            return -1
        # Wrap within a bounded port window instead of marching past 65535.
        offset = (next(self._port_counter) % 512) * 4
        rtp_port = self.rtp_port_base + offset
        forward_port = rtp_port + 2
        session = self._server.invite_play(self.device_id, channel_id,
                                           rtp_port, forward_port)
        if session is None:
            return -1
        handle = next(self._handle_counter)
        self._sessions[handle] = session
        self._stats[handle] = StreamStatsTracker()
        if win_id:
            try:
                from adapters.onvif.player import RtspPlayerManager
                url = f"udp://@:{forward_port}"
                player_handle = RtspPlayerManager.get_instance().start_play(
                    rtsp_url=url, win_id=win_id)
                self._player_handles[handle] = player_handle
                logger.info(f"GB28181 预览 通道 {channel_no} ({channel_id}) "
                            f"VLC {url} handle={handle}")
            except Exception as exc:
                logger.warning(f"GB28181 VLC 播放启动失败 (流仍在转发): {exc}")
        return handle

    def stop_real_play(self, play_handle: int) -> bool:
        session = self._sessions.pop(play_handle, None)
        self._stats.pop(play_handle, None)
        player_handle = self._player_handles.pop(play_handle, None)
        if player_handle is not None:
            try:
                from adapters.onvif.player import RtspPlayerManager
                RtspPlayerManager.get_instance().stop_play(player_handle)
            except Exception:
                pass
        if session is not None and self._server is not None:
            return self._server.bye(session)
        return True

    def capture_picture(self, play_handle: int, save_path: str) -> bool:
        player_handle = self._player_handles.get(play_handle)
        if player_handle is None:
            return False
        from adapters.onvif.player import RtspPlayerManager
        return RtspPlayerManager.get_instance().capture_picture(
            player_handle, save_path)

    def start_record(self, play_handle: int, save_path: str) -> bool:
        player_handle = self._player_handles.get(play_handle)
        if player_handle is None:
            return False
        from adapters.onvif.player import RtspPlayerManager
        return RtspPlayerManager.get_instance().start_record(
            player_handle, save_path)

    def stop_record(self, play_handle: int) -> bool:
        player_handle = self._player_handles.get(play_handle)
        if player_handle is None:
            return False
        from adapters.onvif.player import RtspPlayerManager
        return RtspPlayerManager.get_instance().stop_record(player_handle)

    def get_stream_stats(self, play_handle: int,
                         is_playback: bool = False) -> Tuple[Optional[float], Optional[float]]:
        session = self._sessions.get(play_handle)
        tracker = self._stats.get(play_handle)
        if session is None or session.forwarder is None or tracker is None:
            return (None, None)
        return (None, tracker.sample_bitrate_from_total_bytes(
            session.forwarder.bytes_received))

    # -- PTZ -----------------------------------------------------------------------
    def ptz_control(self, channel_no: int, command: PTZCommand,
                    stop: bool = False, speed: int = 4,
                    play_handle: int = -1) -> bool:
        if self._server is None:
            self.login()
        channel_id = self._resolve_channel_id(channel_no)
        if not channel_id:
            return False
        if stop:
            return self._server.ptz_control(self.device_id, channel_id, 0)
        bits = _PTZ_BITS.get(command, 0)
        if not bits:
            logger.debug(f"GB28181 不支持的云台指令 {command}")
            return False
        # speed 1..7 (UI scale) -> 0..255 PTZCmd speed bytes
        spd = max(1, min(255, int(speed) * 36))
        h = spd if bits & (PTZ_LEFT | PTZ_RIGHT) else 0
        v = spd if bits & (PTZ_UP | PTZ_DOWN) else 0
        z = spd if bits & (PTZ_ZOOM_IN | PTZ_ZOOM_OUT) else 0
        return self._server.ptz_control(self.device_id, channel_id, bits, h, v, z)

    # -- playback (not implemented yet: needs RecordInfo query + INVITE s=Playback) --
    def find_records(self, channel_no: int, start_time: datetime,
                     end_time: datetime) -> List[RecordSegment]:
        logger.info("GB28181 录像查询尚未实现 (RecordInfo)")
        return []

    def start_playback_by_time(self, channel_no: int, win_id: int,
                               start_time: datetime, end_time: datetime) -> int:
        logger.info("GB28181 回放尚未实现 (INVITE s=Playback)")
        return -1

    def playback_control(self, playback_handle: int, command: PlaybackCommand,
                         param: int = 0) -> bool:
        return False

    def get_playback_pos(self, playback_handle: int) -> int:
        return 0

    def stop_playback(self, playback_handle: int) -> bool:
        return True

    def download_record_by_time(self, channel_no: int, start_time: datetime,
                                end_time: datetime, save_path: str) -> int:
        return -1

    def get_download_pos(self, download_handle: int) -> int:
        return 0

    def stop_download(self, download_handle: int) -> bool:
        return True
