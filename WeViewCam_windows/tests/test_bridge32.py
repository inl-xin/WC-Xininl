# -*- coding: utf-8 -*-
"""Bridge32 JSON protocol tests using a fake bridge process (no DLLs needed)."""

import json
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.bridge32_client import Bridge32Client, Bridge32Error, Bridge32Unavailable

FAKE_BRIDGE = textwrap.dedent("""
    import json, sys, time
    sessions = {}
    for line in sys.stdin:
        req = json.loads(line)
        cmd, params, rid = req.get("cmd"), req.get("params") or {}, req.get("id")
        if cmd == "shutdown":
            print(json.dumps({"id": rid, "ok": True, "result": {"bye": True}}), flush=True)
            break
        elif cmd == "ping":
            resp = {"id": rid, "ok": True, "result": {"pong": True, "python_bits": 32}}
        elif cmd == "login":
            if params.get("password") == "wrong":
                resp = {"id": rid, "ok": False,
                        "error": {"code": "login_failed", "message": "bad password"}}
            else:
                sessions[1] = params
                resp = {"id": rid, "ok": True,
                        "result": {"session": 1, "vendor": params.get("vendor"),
                                   "serial_no": "FAKE123", "channel_count": 4,
                                   "start_channel": 1}}
        elif cmd == "channels":
            resp = {"id": rid, "ok": True, "result": {"session": 1, "channels": [
                {"channel_no": i + 1, "name": "Channel %d" % (i + 1),
                 "is_online": True} for i in range(4)]}}
        elif cmd == "preview":
            resp = {"id": rid, "ok": True,
                    "result": {"play_id": 99, "channel": params.get("channel")}}
        elif cmd == "slow":
            time.sleep(5)
            resp = {"id": rid, "ok": True, "result": {}}
        elif cmd == "crash":
            sys.exit(3)
        else:
            resp = {"id": rid, "ok": False,
                    "error": {"code": "unknown_command", "message": cmd}}
        print(json.dumps(resp), flush=True)
""")


@pytest.fixture()
def client(tmp_path):
    script = tmp_path / "fake_bridge.py"
    script.write_text(FAKE_BRIDGE, encoding="utf-8")
    c = Bridge32Client(python32_path=sys.executable,
                       bridge_script=str(script), timeout=5.0)
    yield c
    c.close()


def test_ping_and_login_roundtrip(client):
    assert client.ping()["pong"] is True
    result = client.login("dahua", "192.0.2.10", 37777, "admin", "secret")
    assert result["session"] == 1
    assert result["serial_no"] == "FAKE123"
    assert result["channel_count"] == 4


def test_channels_and_preview(client):
    client.login("hikvision", "192.0.2.11", 8000, "admin", "secret")
    channels = client.channels(1)
    assert [c["channel_no"] for c in channels] == [1, 2, 3, 4]
    play = client.preview(1, channel=2, hwnd=123456)
    assert play == {"play_id": 99, "channel": 2}


def test_error_response_raises_with_code(client):
    with pytest.raises(Bridge32Error) as exc:
        client.login("dahua", "192.0.2.10", 37777, "admin", "wrong")
    assert exc.value.code == "login_failed"


def test_unknown_command_error(client):
    with pytest.raises(Bridge32Error) as exc:
        client.call("nonsense")
    assert exc.value.code == "unknown_command"


def test_timeout_kills_and_respawns(client):
    with pytest.raises(Bridge32Unavailable) as exc:
        client.call("slow", timeout=0.5)
    assert exc.value.code == "timeout"
    # Next call transparently respawns a fresh bridge.
    assert client.ping()["pong"] is True


def test_bridge_crash_reported(client):
    client.ping()
    with pytest.raises(Bridge32Unavailable) as exc:
        client.call("crash")
    assert exc.value.code == "bridge_died"


def test_missing_python32(tmp_path):
    script = tmp_path / "fake_bridge.py"
    script.write_text(FAKE_BRIDGE, encoding="utf-8")
    c = Bridge32Client(python32_path=str(tmp_path / "nope.exe"),
                       bridge_script=str(script))
    with pytest.raises(Bridge32Unavailable) as exc:
        c.ping()
    assert exc.value.code == "python32_missing"


def test_real_bridge_script_reports_missing_dll():
    """The real bridge32.py without DLLs must answer dll_missing / not_32bit."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = os.path.join(root, "bridge32", "bridge32.py")
    c = Bridge32Client(python32_path=sys.executable, bridge_script=script,
                       timeout=5.0)
    try:
        assert c.ping()["pong"] is True
        with pytest.raises(Bridge32Error) as exc:
            c.init("dahua")
        # On 64-bit test Python: not_32bit_python; on 32-bit without DLLs:
        # dll_missing.  Either is a clear, machine-readable refusal.
        assert exc.value.code in ("dll_missing", "not_32bit_python")
        with pytest.raises(Bridge32Error) as exc:
            c.call("login", {"vendor": "dahua", "ip": "192.0.2.10"})
        assert exc.value.code in ("dll_missing", "not_32bit_python")
    finally:
        c.close()


# --- security regression tests ----------------------------------------------

def test_bridge_rejects_type_confusion_and_unknown_cmds():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = os.path.join(root, "bridge32", "bridge32.py")
    c = Bridge32Client(python32_path=sys.executable, bridge_script=script,
                       timeout=5.0)
    try:
        for cmd, params in [
            ("__class__", {}),
            ("login", {"vendor": "dahua", "ip": "192.0.2.1", "port": 70000}),
            ("login", {"vendor": "dahua", "ip": "192.0.2.1", "port": "37777"}),
            ("login", {"vendor": "../dahua", "ip": "192.0.2.1"}),
            ("preview", {"session": True, "channel": 1, "hwnd": 1}),
            ("preview", {"session": 1, "channel": -1, "hwnd": 1}),
            ("preview", {"session": 1, "channel": 1, "hwnd": "1; rm"}),
            ("ptz", {"session": 1, "channel": 1, "command": "up",
                      "speed": 999}),
            ("ping", ["not", "a", "dict"]),
        ]:
            with pytest.raises(Bridge32Error):
                c.call(cmd, params)
        assert c.ping()["pong"] is True  # bridge survived all of it
    finally:
        c.close()


def test_bridge_oversized_line_rejected_but_alive(tmp_path):
    import subprocess
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    script = os.path.join(root, "bridge32", "bridge32.py")
    proc = subprocess.Popen([sys.executable, "-I", script],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True)
    try:
        proc.stdin.write('{"id":1,"cmd":"ping","params":{"x":"'
                         + "A" * 200000 + '"}}\n')
        proc.stdin.write('{"id":2,"cmd":"ping","params":{}}\n')
        proc.stdin.flush()
        first = json.loads(proc.stdout.readline())
        second = json.loads(proc.stdout.readline())
        assert first["ok"] is False
        assert second["ok"] is True and second["id"] == 2
    finally:
        proc.kill()
