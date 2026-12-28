# -*- coding: utf-8 -*-
"""
WC-Xininl 32-bit legacy SDK bridge process.

Runs under a 32-bit Python interpreter so it can load the old 32-bit vendor
SDKs (Dahua NetSDK V3.45 / Hikvision HCNetSDK V5.1.1.3) that the 64-bit main
application cannot load directly.  The main process talks to this bridge over
stdin/stdout using one JSON object per line:

    request : {"id": 1, "cmd": "login", "params": {...}}
    success : {"id": 1, "ok": true,  "result": {...}}
    failure : {"id": 1, "ok": false, "error": {"code": "...", "message": "..."}}

Commands: ping, init, login, logout, channels, preview, stop_preview, ptz,
shutdown.  Preview renders into a window handle (hwnd) owned by the 64-bit
main process; window handles are system-wide on Windows, so a 32-bit SDK can
draw into a 64-bit process's window.

DLL layout (next to this script):
    sdk32/dahua/dhnetsdk.dll        (+ its dependency DLLs)
    sdk32/hikvision/HCNetSDK.dll    (+ HCNetSDKCom/ and dependency DLLs)

Standard library only.  Nothing except protocol JSON may be written to
stdout; diagnostics go to stderr.
"""

import ctypes
import json
import os
import struct
import sys
import traceback

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SDK_DIRS = {
    "dahua": os.path.join(BASE_DIR, "sdk32", "dahua"),
    "hikvision": os.path.join(BASE_DIR, "sdk32", "hikvision"),
}
SDK_DLLS = {
    "dahua": "dhnetsdk.dll",
    "hikvision": "HCNetSDK.dll",
}

# Error codes returned to the main process.
ERR_DLL_MISSING = "dll_missing"
ERR_DLL_LOAD = "dll_load_failed"
ERR_NOT_32BIT = "not_32bit_python"
ERR_BAD_REQUEST = "bad_request"
ERR_UNKNOWN_CMD = "unknown_command"
ERR_NO_SESSION = "no_such_session"
ERR_LOGIN_FAILED = "login_failed"
ERR_PREVIEW_FAILED = "preview_failed"
ERR_PTZ_FAILED = "ptz_failed"
ERR_SDK = "sdk_error"

# --- Hardening limits (stdin is a pipe, but never trust it blindly) -------
MAX_LINE_BYTES = 65536
MAX_SESSIONS = 64
MAX_PLAYS = 256
MAX_CHANNELS = 1024
_COMMANDS = {"ping", "init", "login", "logout", "channels", "preview",
             "stop_preview", "ptz"}


def _req_int(params, key, lo, hi, default=None):
    value = params.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        # JSON numbers that are integral floats are tolerated, nothing else.
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        else:
            raise BridgeError(ERR_BAD_REQUEST, "%s must be an integer" % key)
    if not lo <= value <= hi:
        raise BridgeError(ERR_BAD_REQUEST,
                          "%s out of range %d..%d" % (key, lo, hi))
    return value


def _req_str(params, key, max_len, default=""):
    value = params.get(key, default)
    if not isinstance(value, str) or len(value) > max_len or "\x00" in value:
        raise BridgeError(ERR_BAD_REQUEST, "%s must be a short string" % key)
    return value


class BridgeError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def log(*args):
    print("[bridge32]", *args, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
# Dahua classic NetSDK (V3.45 era)
# --------------------------------------------------------------------------

class _DahuaDeviceInfoEx(ctypes.Structure):
    _fields_ = [
        ("sSerialNumber", ctypes.c_char * 48),
        ("nAlarmInPortNum", ctypes.c_int),
        ("nAlarmOutPortNum", ctypes.c_int),
        ("nDiskNum", ctypes.c_int),
        ("nDVRType", ctypes.c_int),
        ("nChanNum", ctypes.c_int),
        ("byLimitLoginTime", ctypes.c_char),
        ("byLeftLogTimes", ctypes.c_char),
        ("bReserved", ctypes.c_char * 2),
        ("nLockLeftTime", ctypes.c_int),
        ("Reserved", ctypes.c_char * 24),
    ]


# CLIENT_DHPTZControlEx2 command codes (SDK_PTZ_ControlType).
DAHUA_PTZ = {
    "up": 0, "down": 1, "left": 2, "right": 3,
    "zoom_in": 4, "zoom_out": 5,
    "focus_near": 6, "focus_far": 7,
    "iris_open": 8, "iris_close": 9,
    "up_left": 32, "up_right": 33, "down_left": 34, "down_right": 35,
}


class DahuaLegacy:
    def __init__(self, dll):
        self.dll = dll
        self.initialized = False

    def init(self):
        if self.initialized:
            return
        # CLIENT_Init(disconnect_cb, user_data); no callback needed here.
        ok = self.dll.CLIENT_Init(None, 0)
        if not ok:
            raise BridgeError(ERR_SDK, "CLIENT_Init failed, error=%d" % self._last_error())
        self.initialized = True

    def _last_error(self):
        try:
            return int(self.dll.CLIENT_GetLastError())
        except Exception:
            return -1

    def login(self, ip, port, username, password):
        if not 1 <= int(port) <= 65535:
            raise BridgeError(ERR_BAD_REQUEST, "port out of range")
        self.init()
        info = _DahuaDeviceInfoEx()
        error = ctypes.c_int(0)
        self.dll.CLIENT_LoginEx2.restype = ctypes.c_longlong
        login_id = self.dll.CLIENT_LoginEx2(
            ip.encode("utf-8"), ctypes.c_ushort(int(port)),
            username.encode("utf-8"), password.encode("utf-8"),
            ctypes.c_int(0),  # EM_LOGIN_SPAC_CAP_TYPE.TCP (classic login)
            None, ctypes.byref(info), ctypes.byref(error))
        if not login_id:
            raise BridgeError(
                ERR_LOGIN_FAILED,
                "CLIENT_LoginEx2 failed, login_error=%d sdk_error=%d"
                % (error.value, self._last_error()))
        serial = info.sSerialNumber.decode("utf-8", "replace").strip("\x00 ")
        return int(login_id), {
            "serial_no": serial[:64],
            "channel_count": max(0, min(MAX_CHANNELS, int(info.nChanNum))),
            "start_channel": 1,  # Dahua channels are 0-based in the SDK
            "dvr_type": int(info.nDVRType),
        }

    def logout(self, login_id):
        return bool(self.dll.CLIENT_Logout(ctypes.c_longlong(login_id)))

    def preview(self, login_id, channel, hwnd, stream_type):
        # SDK_RealPlayType: 0=main stream, 1=sub stream (Realplay_1).
        self.dll.CLIENT_RealPlayEx.restype = ctypes.c_longlong
        play_id = self.dll.CLIENT_RealPlayEx(
            ctypes.c_longlong(login_id), ctypes.c_int(int(channel) - 1),
            ctypes.c_void_p(int(hwnd)), ctypes.c_int(1 if stream_type else 0))
        if not play_id:
            raise BridgeError(ERR_PREVIEW_FAILED,
                              "CLIENT_RealPlayEx failed, sdk_error=%d" % self._last_error())
        return int(play_id)

    def stop_preview(self, play_id):
        return bool(self.dll.CLIENT_StopRealPlayEx(ctypes.c_longlong(play_id)))

    def ptz(self, login_id, channel, command, stop, speed):
        code = DAHUA_PTZ.get(command)
        if code is None:
            raise BridgeError(ERR_BAD_REQUEST, "unknown ptz command: %s" % command)
        # CLIENT_DHPTZControlEx2(login, channel(0-based), cmd, p1, p2, p3, stop, p4)
        ret = self.dll.CLIENT_DHPTZControlEx2(
            ctypes.c_longlong(login_id), ctypes.c_int(int(channel) - 1),
            ctypes.c_uint(code), ctypes.c_long(0),
            ctypes.c_long(max(1, min(8, int(speed or 4)))),
            ctypes.c_long(0), ctypes.c_int(1 if stop else 0), None)
        if not ret:
            raise BridgeError(ERR_PTZ_FAILED,
                              "CLIENT_DHPTZControlEx2 failed, sdk_error=%d" % self._last_error())
        return True


# --------------------------------------------------------------------------
# Hikvision classic HCNetSDK (V5.1.1.3 era)
# --------------------------------------------------------------------------

class _HikDeviceInfoV30(ctypes.Structure):
    _fields_ = [
        ("sSerialNumber", ctypes.c_byte * 48),
        ("byAlarmInPortNum", ctypes.c_ubyte),
        ("byAlarmOutPortNum", ctypes.c_ubyte),
        ("byDiskNum", ctypes.c_ubyte),
        ("byDVRType", ctypes.c_ubyte),
        ("byChanNum", ctypes.c_ubyte),
        ("byStartChan", ctypes.c_ubyte),
        ("byAudioChanNum", ctypes.c_ubyte),
        ("byIPChanNum", ctypes.c_ubyte),
        ("byZeroChanNum", ctypes.c_ubyte),
        ("byMainProto", ctypes.c_ubyte),
        ("bySubProto", ctypes.c_ubyte),
        ("bySupport", ctypes.c_ubyte),
        ("bySupport1", ctypes.c_ubyte),
        ("bySupport2", ctypes.c_ubyte),
        ("wDevType", ctypes.c_ushort),
        ("bySupport3", ctypes.c_ubyte),
        ("byMultiStreamProto", ctypes.c_ubyte),
        ("byStartDChan", ctypes.c_ubyte),
        ("byStartDTalkChan", ctypes.c_ubyte),
        ("byHighDChanNum", ctypes.c_ubyte),
        ("bySupport4", ctypes.c_ubyte),
        ("byLanguageType", ctypes.c_ubyte),
        ("byVoiceInChanNum", ctypes.c_ubyte),
        ("byStartVoiceInChanNo", ctypes.c_ubyte),
        ("byRes3", ctypes.c_ubyte * 2),
        ("byMirrorChanNum", ctypes.c_ubyte),
        ("wStartMirrorChanNo", ctypes.c_ushort),
        ("bySupport5", ctypes.c_ubyte),
        ("byRes2", ctypes.c_ubyte),
    ]


class _HikClientInfo(ctypes.Structure):
    """NET_DVR_CLIENTINFO for the classic NET_DVR_RealPlay."""
    _fields_ = [
        ("lChannel", ctypes.c_long),
        ("lLinkMode", ctypes.c_long),  # bit31: 0=main/1=sub, low bits: link mode
        ("hPlayWnd", ctypes.c_void_p),
        ("sMultiCastIP", ctypes.c_char_p),
        ("byProtoType", ctypes.c_ubyte),
        ("byRes", ctypes.c_ubyte * 3),
    ]


# NET_DVR_PTZControlWithSpeed_Other command codes.
HIK_PTZ = {
    "zoom_in": 11, "zoom_out": 12,
    "focus_near": 13, "focus_far": 14,
    "iris_open": 15, "iris_close": 16,
    "up": 21, "down": 22, "left": 23, "right": 24,
    "up_left": 25, "up_right": 26, "down_left": 27, "down_right": 28,
}


class HikvisionLegacy:
    def __init__(self, dll):
        self.dll = dll
        self.initialized = False

    def init(self):
        if self.initialized:
            return
        if not self.dll.NET_DVR_Init():
            raise BridgeError(ERR_SDK, "NET_DVR_Init failed, error=%d" % self._last_error())
        self.initialized = True

    def _last_error(self):
        try:
            return int(self.dll.NET_DVR_GetLastError())
        except Exception:
            return -1

    def login(self, ip, port, username, password):
        if not 1 <= int(port) <= 65535:
            raise BridgeError(ERR_BAD_REQUEST, "port out of range")
        self.init()
        info = _HikDeviceInfoV30()
        self.dll.NET_DVR_Login_V30.restype = ctypes.c_long
        user_id = self.dll.NET_DVR_Login_V30(
            ip.encode("utf-8"), ctypes.c_ushort(int(port)),
            username.encode("utf-8"), password.encode("utf-8"),
            ctypes.byref(info))
        if user_id < 0:
            raise BridgeError(ERR_LOGIN_FAILED,
                              "NET_DVR_Login_V30 failed, sdk_error=%d" % self._last_error())
        serial = bytes(info.sSerialNumber).decode("utf-8", "replace").strip("\x00 ")
        analog = int(info.byChanNum)
        digital = int(info.byIPChanNum) + int(info.byHighDChanNum) * 256
        return int(user_id), {
            "serial_no": serial[:64],
            "channel_count": max(0, min(MAX_CHANNELS, analog + digital)),
            "analog_channels": analog,
            "digital_channels": digital,
            "start_channel": int(info.byStartChan) or 1,
            "start_digital_channel": int(info.byStartDChan),
            "dvr_type": int(info.byDVRType),
        }

    def logout(self, user_id):
        return bool(self.dll.NET_DVR_Logout(ctypes.c_long(user_id)))

    def preview(self, user_id, channel, hwnd, stream_type):
        info = _HikClientInfo()
        info.lChannel = int(channel)
        info.lLinkMode = (1 if stream_type else 0) << 31
        info.hPlayWnd = int(hwnd)
        info.sMultiCastIP = None
        info.byProtoType = 0
        self.dll.NET_DVR_RealPlay.restype = ctypes.c_long
        handle = self.dll.NET_DVR_RealPlay(
            ctypes.c_long(user_id), ctypes.byref(info), None, None, 0)
        if handle < 0:
            raise BridgeError(ERR_PREVIEW_FAILED,
                              "NET_DVR_RealPlay failed, sdk_error=%d" % self._last_error())
        return int(handle)

    def stop_preview(self, play_id):
        return bool(self.dll.NET_DVR_StopRealPlay(ctypes.c_long(play_id)))

    def ptz(self, user_id, channel, command, stop, speed):
        code = HIK_PTZ.get(command)
        if code is None:
            raise BridgeError(ERR_BAD_REQUEST, "unknown ptz command: %s" % command)
        ret = self.dll.NET_DVR_PTZControlWithSpeed_Other(
            ctypes.c_long(user_id), ctypes.c_long(int(channel)),
            ctypes.c_uint(code), ctypes.c_uint(1 if stop else 0),
            ctypes.c_uint(max(1, min(7, int(speed or 4)))))
        if not ret:
            raise BridgeError(ERR_PTZ_FAILED,
                              "NET_DVR_PTZControlWithSpeed_Other failed, sdk_error=%d"
                              % self._last_error())
        return True


# --------------------------------------------------------------------------
# Bridge core
# --------------------------------------------------------------------------

class Bridge:
    def __init__(self):
        self._drivers = {}    # vendor -> driver instance (lazy)
        self._sessions = {}   # session_id -> {vendor, login_id, info}
        self._plays = {}      # internal play_id -> {vendor, session, sdk_id}
        self._next_session = 1
        self._next_play = 1

    # -- SDK loading -------------------------------------------------------
    def _driver(self, vendor):
        if vendor not in SDK_DIRS:
            raise BridgeError(ERR_BAD_REQUEST, "unknown vendor: %s" % vendor)
        if vendor in self._drivers:
            return self._drivers[vendor]
        if struct.calcsize("P") != 4:
            raise BridgeError(
                ERR_NOT_32BIT,
                "bridge32 must run under 32-bit Python to load %s" % SDK_DLLS[vendor])
        dll_path = os.path.join(SDK_DIRS[vendor], SDK_DLLS[vendor])
        if not os.path.isfile(dll_path):
            raise BridgeError(ERR_DLL_MISSING, "missing DLL: %s" % dll_path)
        # Let the loader resolve the vendor's dependency DLLs.
        # Resolve dependency DLLs via add_dll_directory only; do not mutate
        # PATH (a poisoned PATH entry would become a DLL-planting vector
        # for every later load in this process).
        if hasattr(os, "add_dll_directory"):
            try:
                os.add_dll_directory(SDK_DIRS[vendor])
            except OSError:
                pass
        try:
            dll = ctypes.WinDLL(dll_path)
        except OSError as exc:
            raise BridgeError(ERR_DLL_LOAD, "cannot load %s: %s" % (dll_path, exc))
        driver = DahuaLegacy(dll) if vendor == "dahua" else HikvisionLegacy(dll)
        self._drivers[vendor] = driver
        return driver

    def _session(self, params):
        sid = params.get("session")
        if isinstance(sid, bool) or not isinstance(sid, int):
            raise BridgeError(ERR_BAD_REQUEST, "session must be an integer")
        session = self._sessions.get(sid)
        if session is None:
            raise BridgeError(ERR_NO_SESSION, "no such session: %r" % (sid,))
        return sid, session

    # -- commands ----------------------------------------------------------
    def cmd_ping(self, params):
        return {"pong": True, "python_bits": struct.calcsize("P") * 8,
                "pid": os.getpid()}

    def cmd_init(self, params):
        vendor = params.get("vendor", "")
        self._driver(vendor).init()
        return {"vendor": vendor, "initialized": True}

    def cmd_login(self, params):
        vendor = _req_str(params, "vendor", 32)
        ip = _req_str(params, "ip", 255)
        if not ip:
            raise BridgeError(ERR_BAD_REQUEST, "login requires ip")
        if len(self._sessions) >= MAX_SESSIONS:
            raise BridgeError(ERR_SDK, "too many bridge sessions")
        default_port = 37777 if vendor == "dahua" else 8000
        port = params.get("port") or default_port
        port = _req_int({"port": port}, "port", 1, 65535)
        login_id, info = self._driver(vendor).login(
            ip, port,
            _req_str(params, "username", 128, "admin"),
            _req_str(params, "password", 256, ""))
        sid = self._next_session
        self._next_session += 1
        self._sessions[sid] = {"vendor": vendor, "login_id": login_id, "info": info}
        result = {"session": sid, "vendor": vendor}
        result.update(info)
        return result

    def cmd_logout(self, params):
        sid, session = self._session(params)
        for play_id in [p for p, v in self._plays.items() if v["session"] == sid]:
            self.cmd_stop_preview({"play_id": play_id})
        try:
            ok = self._driver(session["vendor"]).logout(session["login_id"])
        finally:
            self._sessions.pop(sid, None)  # never leak the session slot
        return {"session": sid, "logged_out": bool(ok)}

    def cmd_channels(self, params):
        sid, session = self._session(params)
        info = session["info"]
        count = max(0, min(MAX_CHANNELS, int(info.get("channel_count") or 0)))
        start = max(1, min(MAX_CHANNELS, int(info.get("start_channel") or 1)))
        channels = [{"channel_no": start + i, "name": "Channel %d" % (i + 1),
                     "is_online": True} for i in range(count)]
        return {"session": sid, "channels": channels}

    def cmd_preview(self, params):
        sid, session = self._session(params)
        channel = _req_int(params, "channel", 1, MAX_CHANNELS)
        # HWND is owned by the parent process by design; still require a
        # plausible non-null pointer-sized integer, not a string/float/bool.
        hwnd = _req_int(params, "hwnd", 1, 2 ** 63 - 1)
        stream_type = _req_int(params, "stream_type", 0, 1, default=0)
        if len(self._plays) >= MAX_PLAYS:
            raise BridgeError(ERR_SDK, "too many bridge previews")
        sdk_id = self._driver(session["vendor"]).preview(
            session["login_id"], channel, hwnd, stream_type)
        # Internal IDs: raw SDK handles can collide across vendors/sessions
        # and must not let one session stop another session's stream.
        play_id = self._next_play
        self._next_play += 1
        self._plays[play_id] = {"vendor": session["vendor"], "session": sid,
                                "sdk_id": sdk_id}
        return {"play_id": play_id, "channel": channel}

    def cmd_stop_preview(self, params):
        play_id = params.get("play_id")
        if isinstance(play_id, bool) or not isinstance(play_id, int):
            raise BridgeError(ERR_BAD_REQUEST, "play_id must be an integer")
        play = self._plays.pop(play_id, None)
        if play is None:
            raise BridgeError(ERR_BAD_REQUEST, "no such play_id: %r" % (play_id,))
        ok = self._driver(play["vendor"]).stop_preview(play["sdk_id"])
        return {"play_id": play_id, "stopped": bool(ok)}

    def cmd_ptz(self, params):
        sid, session = self._session(params)
        channel = _req_int(params, "channel", 1, MAX_CHANNELS, default=1)
        command = _req_str(params, "command", 32)
        speed = params.get("speed")
        if speed is not None:
            speed = _req_int(params, "speed", 1, 8)
        self._driver(session["vendor"]).ptz(
            session["login_id"], channel, command,
            bool(params.get("stop")), speed)
        return {"session": sid, "command": command,
                "stop": bool(params.get("stop"))}

    def dispatch(self, request):
        if not isinstance(request, dict) or "cmd" not in request:
            raise BridgeError(ERR_BAD_REQUEST, "request must be an object with cmd")
        cmd = request["cmd"]
        # Explicit whitelist: never resolve arbitrary attributes by name.
        if not isinstance(cmd, str) or cmd not in _COMMANDS:
            raise BridgeError(ERR_UNKNOWN_CMD, "unknown command: %r" % (cmd,))
        params = request.get("params") or {}
        if not isinstance(params, dict):
            raise BridgeError(ERR_BAD_REQUEST, "params must be an object")
        return getattr(self, "cmd_" + cmd)(params)


def main():
    bridge = Bridge()
    log("ready, python_bits=%d pid=%d" % (struct.calcsize("P") * 8, os.getpid()))
    stdin = sys.stdin.buffer
    while True:
        raw = stdin.readline(MAX_LINE_BYTES + 1)
        if not raw:
            return 0
        if len(raw) > MAX_LINE_BYTES and not raw.endswith(b"\n"):
            # Oversized line: drain to the newline, answer once, stay alive.
            while raw and not raw.endswith(b"\n"):
                raw = stdin.readline(MAX_LINE_BYTES + 1)
            sys.stdout.write(json.dumps(
                {"id": None, "ok": False,
                 "error": {"code": ERR_BAD_REQUEST,
                           "message": "request line too large"}}) + "\n")
            sys.stdout.flush()
            continue
        line = raw.decode("utf-8", "replace").strip()
        if not line:
            continue
        request_id = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise BridgeError(ERR_BAD_REQUEST, "request must be an object")
            request_id = request.get("id")
            if isinstance(request_id, bool) or not isinstance(
                    request_id, (int, str, type(None))):
                request_id = None
            if request.get("cmd") == "shutdown":
                sys.stdout.write(json.dumps(
                    {"id": request_id, "ok": True, "result": {"bye": True}}) + "\n")
                sys.stdout.flush()
                return 0
            result = bridge.dispatch(request)
            response = {"id": request_id, "ok": True, "result": result}
        except BridgeError as exc:
            response = {"id": request_id, "ok": False,
                        "error": {"code": exc.code, "message": exc.message[:512]}}
        except (ValueError, TypeError) as exc:
            response = {"id": request_id, "ok": False,
                        "error": {"code": ERR_BAD_REQUEST,
                                  "message": str(exc)[:512]}}
        except Exception as exc:  # keep the bridge alive on unexpected errors
            traceback.print_exc(file=sys.stderr)
            response = {"id": request_id, "ok": False,
                        "error": {"code": ERR_SDK, "message": str(exc)[:512]}}
        sys.stdout.write(json.dumps(response) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    sys.exit(main())
