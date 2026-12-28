# WC-Xininl 32 位旧 SDK 桥接（bridge32）

主程序是 64 位，加载不了旧模拟录像机年代的 32 位厂商 SDK
（大华 NetSDK V3.45、海康 HCNetSDK V5.1.1.3）。桥接方案：单独起一个
**32 位 Python 进程**加载这些 DLL，主程序通过 stdin/stdout 的
JSON 行协议指挥它。预览画面直接渲染到主程序窗口的句柄（hwnd）上——
Windows 窗口句柄是全系统通用的，32 位 SDK 能画进 64 位进程的窗口。

```
64 位主程序 ──JSON 行──> bridge32.py（32 位 Python）
core/bridge32_client.py        │ ctypes
                               ├─ sdk32/dahua/dhnetsdk.dll      (V3.45)
                               └─ sdk32/hikvision/HCNetSDK.dll  (V5.1.1.3)
```

## 目录布局（部署后）

```
WeViewCam/
  WeViewCam.exe
  bridge32/
    bridge32.py            本目录脚本
    python32/              32 位 embeddable Python（见下）
      python.exe
      python311.dll
      ...
    sdk32/
      dahua/               从 SDK测试工具.rar 提取（见下）
        dhnetsdk.dll
        dhconfigsdk.dll, avnetsdk.dll, dhplay.dll, ...（同目录全部 DLL）
      hikvision/
        HCNetSDK.dll
        HCNetSDKCom/       整个组件目录
        PlayCtrl.dll, HCCore.dll, ...（同目录全部 DLL）
```

## 部署步骤

1. **32 位 embeddable Python**：从 python.org 下载
   `python-3.11.x-embed-win32.zip`（注意是 win32 不是 amd64），
   解压到 `bridge32/python32/`。桥脚本只用标准库，不用装任何包。
   也可以用环境变量 `WC_BRIDGE32_PYTHON` 指向别处的 32 位 python.exe。
2. **大华 DLL**：解压 `SDK测试工具.rar`，把
   `SDK测试工具\32位\NetSDK_Chn_Bin\库文件\` 下的全部 DLL 复制到
   `bridge32/sdk32/dahua/`（至少要有 `dhnetsdk.dll` 及其依赖，
   全拷最省事）。
3. **海康 DLL**：把
   `SDK测试工具\海康SDK\CH-HCNetSDK(Windows32)V5.1.1.3\库文件\`
   下的全部 DLL 和 `HCNetSDKCom\` 目录复制到
   `bridge32/sdk32/hikvision/`。
4. 验证：`bridge32\python32\python.exe bridge32\bridge32.py`，
   然后输入一行 `{"id":1,"cmd":"ping","params":{}}` 回车，
   应返回 `{"id": 1, "ok": true, "result": {"pong": true, "python_bits": 32, ...}}`。
   再试 `{"id":2,"cmd":"init","params":{"vendor":"dahua"}}`，
   返回 ok 即 DLL 加载成功；返回 `dll_missing` 说明 DLL 没放对位置。

## 协议

一行一个 JSON 对象。请求 `{"id":N,"cmd":"...","params":{...}}`；
成功 `{"id":N,"ok":true,"result":{...}}`；
失败 `{"id":N,"ok":false,"error":{"code":"...","message":"..."}}`。

| 命令 | params | result |
|---|---|---|
| `ping` | – | `pong, python_bits, pid` |
| `init` | `vendor`（dahua/hikvision） | `vendor, initialized` |
| `login` | `vendor, ip, port, username, password` | `session, serial_no, channel_count, start_channel, ...` |
| `logout` | `session` | `session, logged_out` |
| `channels` | `session` | `channels[{channel_no,name,is_online}]` |
| `preview` | `session, channel, hwnd, stream_type`（0 主/1 子） | `play_id, channel` |
| `stop_preview` | `play_id` | `play_id, stopped` |
| `ptz` | `session, channel, command, stop, speed` | `session, command, stop` |
| `shutdown` | – | `bye`，随后进程退出 |

通道号对外统一 1 起：大华内部转 0 起，海康按设备 `byStartChan`。
`ptz.command` 取值：`up/down/left/right/up_left/up_right/down_left/
down_right/zoom_in/zoom_out/focus_near/focus_far/iris_open/iris_close`。

错误码：`dll_missing`（DLL 不在位）、`dll_load_failed`（依赖缺失或
位数不对）、`not_32bit_python`、`login_failed`、`preview_failed`、
`ptz_failed`、`no_such_session`、`unknown_command`、`bad_request`、
`sdk_error`。客户端侧另有 `python32_missing`、`bridge_script_missing`、
`spawn_failed`、`bridge_died`、`timeout`、`protocol_mismatch`。

经典接口：大华 `CLIENT_Init / CLIENT_LoginEx2(TCP) / CLIENT_RealPlayEx /
CLIENT_DHPTZControlEx2`；海康 `NET_DVR_Init / NET_DVR_Login_V30 /
NET_DVR_RealPlay / NET_DVR_PTZControlWithSpeed_Other`。

## 主程序侧用法

```python
from core.bridge32_client import Bridge32Client, Bridge32Error

with Bridge32Client() as bridge:          # 自动找 bridge32/python32/python.exe
    info = bridge.login("dahua", "192.168.1.64", 37777, "admin", "******")
    channels = bridge.channels(info["session"])
    play = bridge.preview(info["session"], channel=1, hwnd=int(widget.winId()))
    bridge.ptz(info["session"], 1, "left", stop=False)
    bridge.ptz(info["session"], 1, "left", stop=True)
    bridge.stop_preview(play["play_id"])
    bridge.logout(info["session"])
```

客户端线程安全；命令超时会杀掉桥进程，下次调用自动重启，
避免迟到回复把协议搞乱序。

## 未验证项

- 尚未在真机上验证：需要 32 位 Python + rar 里的 DLL + 一台旧模拟
  录像机联调（登录、通道数、预览出图、云台）。
- `channels` 目前按登录返回的通道总数生成占位名称，未读通道标题
  （大华 `ChannelTitle` 配置 / 海康通道名配置可后续补）。
- 回放、抓图、报警未做；需要时按同一协议加命令即可。
