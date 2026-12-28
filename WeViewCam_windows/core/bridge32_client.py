# -*- coding: utf-8 -*-
"""
64-bit main-process client for the 32-bit legacy SDK bridge (bridge32/).

The bridge runs the old 32-bit Dahua/Hikvision SDKs in a separate 32-bit
Python process; this client spawns it and speaks one JSON object per line
over its stdin/stdout.  Preview renders into a window handle owned by this
process (window handles are system-wide on Windows).

Configuration (first match wins):
    Bridge32Client(python32_path=..., bridge_script=...)
    environment WC_BRIDGE32_PYTHON / WC_BRIDGE32_SCRIPT
    defaults: <app>/bridge32/python32/python.exe and <app>/bridge32/bridge32.py
"""

import json
import os
import subprocess
import sys
import threading

try:
    from core.logger import get_logger
    logger = get_logger("bridge32_client")
except Exception:  # standalone import (tests, tools)
    import logging
    logger = logging.getLogger("bridge32_client")


class Bridge32Error(Exception):
    """Bridge returned an error response; ``code`` is machine-readable."""

    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code = code
        self.message = message


class Bridge32Unavailable(Bridge32Error):
    """Bridge process could not start / died / timed out."""


MAX_RESPONSE_BYTES = 1024 * 1024


def _clean_text(value, limit=512):
    """Bridge/SDK strings end up in logs and UI: strip control chars
    (log injection) and cap length."""
    text = str(value or "")
    return "".join(ch for ch in text
                   if ch in "\t" or 0x20 <= ord(ch) != 0x7F)[:limit]


def _app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def default_python32_path():
    return os.environ.get("WC_BRIDGE32_PYTHON") or os.path.join(
        _app_dir(), "bridge32", "python32", "python.exe")


def default_bridge_script():
    return os.environ.get("WC_BRIDGE32_SCRIPT") or os.path.join(
        _app_dir(), "bridge32", "bridge32.py")


class Bridge32Client:
    """Thread-safe JSON-lines client; one bridge process per client."""

    def __init__(self, python32_path=None, bridge_script=None, timeout=15.0):
        self.python32_path = python32_path or default_python32_path()
        self.bridge_script = bridge_script or default_bridge_script()
        self.timeout = float(timeout)
        self._proc = None
        self._lock = threading.Lock()
        self._next_id = 1

    # -- lifecycle ---------------------------------------------------------
    def start(self):
        if self.is_alive():
            return self
        if not os.path.isfile(self.python32_path):
            raise Bridge32Unavailable(
                "python32_missing",
                "32-bit Python not found: %s" % self.python32_path)
        if not os.path.isfile(self.bridge_script):
            raise Bridge32Unavailable(
                "bridge_script_missing",
                "bridge script not found: %s" % self.bridge_script)
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            # List-form argv (no shell).  -I: isolated mode, ignore
            # PYTHONPATH/PYTHON* env so a poisoned environment cannot make
            # the bridge import attacker modules.  Paths themselves come
            # from app config / WC_BRIDGE32_* env and are trusted config.
            self._proc = subprocess.Popen(
                [self.python32_path, "-I", self.bridge_script],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                bufsize=1, creationflags=creationflags,
                cwd=os.path.dirname(os.path.abspath(self.bridge_script)))
        except OSError as exc:
            raise Bridge32Unavailable("spawn_failed", str(exc))
        logger.info("bridge32 started pid=%s", self._proc.pid)
        return self

    def is_alive(self):
        return self._proc is not None and self._proc.poll() is None

    def close(self):
        proc, self._proc = self._proc, None
        if proc is None:
            return
        try:
            if proc.poll() is None:
                try:
                    proc.stdin.write(json.dumps(
                        {"id": 0, "cmd": "shutdown", "params": {}}) + "\n")
                    proc.stdin.flush()
                except (OSError, ValueError):
                    pass
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        finally:
            for stream in (proc.stdin, proc.stdout):
                try:
                    stream.close()
                except Exception:
                    pass

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.close()
        return False

    # -- protocol ----------------------------------------------------------
    def call(self, cmd, params=None, timeout=None):
        """Send one command, return its ``result`` dict or raise Bridge32Error."""
        timeout = self.timeout if timeout is None else float(timeout)
        timeout = max(0.1, min(120.0, timeout))
        with self._lock:
            if not self.is_alive():
                self.start()
            request_id = self._next_id
            self._next_id += 1
            line = json.dumps({"id": request_id, "cmd": cmd,
                               "params": params or {}}) + "\n"
            try:
                self._proc.stdin.write(line)
                self._proc.stdin.flush()
            except (OSError, ValueError) as exc:
                raise Bridge32Unavailable("bridge_died", "write failed: %s" % exc)
            response = self._read_response(timeout)
        if not isinstance(response, dict):
            raise Bridge32Unavailable("protocol_mismatch",
                                      "bridge reply is not an object")
        if response.get("id") != request_id:
            raise Bridge32Unavailable(
                "protocol_mismatch",
                "expected id %s, got %r" % (request_id, response.get("id")))
        if not response.get("ok"):
            error = response.get("error") or {}
            if not isinstance(error, dict):
                error = {}
            raise Bridge32Error(_clean_text(error.get("code", "unknown"), 64),
                                _clean_text(error.get("message",
                                                      "bridge error")))
        result = response.get("result") or {}
        if not isinstance(result, dict):
            raise Bridge32Unavailable("protocol_mismatch",
                                      "bridge result is not an object")
        return result

    def _read_response(self, timeout):
        """Read one JSON line, enforcing ``timeout`` via a helper thread."""
        box = {}

        def reader():
            try:
                # Bounded read: a wedged/compromised bridge must not be
                # able to exhaust main-process memory with one huge line.
                box["line"] = self._proc.stdout.readline(MAX_RESPONSE_BYTES + 1)
            except Exception as exc:  # pragma: no cover - defensive
                box["error"] = exc

        thread = threading.Thread(target=reader, daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            # A late reply would desync the protocol; kill the bridge so the
            # next call respawns a clean one.
            logger.warning("bridge32 timeout after %.1fs, restarting", timeout)
            proc, self._proc = self._proc, None
            try:
                proc.kill()
            except OSError:
                pass
            raise Bridge32Unavailable(
                "timeout", "bridge did not answer within %.1fs" % timeout)
        if box.get("line") and len(box["line"]) > MAX_RESPONSE_BYTES:
            proc, self._proc = self._proc, None
            try:
                proc.kill()
            except OSError:
                pass
            raise Bridge32Unavailable("protocol_mismatch",
                                      "bridge response too large")
        if "error" in box or not box.get("line"):
            raise Bridge32Unavailable(
                "bridge_died",
                "bridge closed stdout (exit=%s)"
                % (self._proc.poll() if self._proc else None))
        try:
            return json.loads(box["line"])
        except ValueError:
            raise Bridge32Unavailable(
                "protocol_mismatch",
                "non-JSON reply: %r" % _clean_text(box["line"], 200))

    # -- convenience wrappers ----------------------------------------------
    def ping(self):
        return self.call("ping", timeout=5.0)

    def init(self, vendor):
        return self.call("init", {"vendor": vendor})

    def login(self, vendor, ip, port=None, username="admin", password=""):
        return self.call("login", {"vendor": vendor, "ip": ip, "port": port,
                                   "username": username, "password": password},
                         timeout=30.0)

    def logout(self, session):
        return self.call("logout", {"session": session})

    def channels(self, session):
        return self.call("channels", {"session": session}).get("channels", [])

    def preview(self, session, channel, hwnd, stream_type=0):
        return self.call("preview", {"session": session, "channel": channel,
                                     "hwnd": int(hwnd),
                                     "stream_type": stream_type}, timeout=30.0)

    def stop_preview(self, play_id):
        return self.call("stop_preview", {"play_id": play_id})

    def ptz(self, session, channel, command, stop=False, speed=4):
        return self.call("ptz", {"session": session, "channel": channel,
                                 "command": command, "stop": stop,
                                 "speed": speed})
