# WC-Xininl

一个软件统一管理全部录像机。One app to manage all your NVRs and cameras.

## 支持 / Features

- 海康威视、大华、宇视、天地伟业原生 SDK 接入（登录、通道、预览、回放、云台）
- 华为等其他品牌 ONVIF / GB28181 国标自动识别接入
- 新设备自动识别品牌与型号，不用手动选协议
- 设备清单批量导入（Excel/CSV），型号、序列号、固件自动建台账
- 局域网扫描发现设备（海康 SADP、大华搜索、ONVIF WS-Discovery）
- 多分屏实时预览、录像回放、云台控制
- 旧模拟录像机兼容（经典登录/预览接口回退 + 32 位 SDK 桥接进程）
- 设备凭据加密存储（机器绑定密钥），日志自动脱敏
- Google Material 风格界面，Windows 便携版解压双击可用

## SDK 说明 / Vendor SDKs

厂商 SDK 为各厂商专有库，不随仓库分发。请到各厂商官方渠道下载后放入对应目录：

- 海康：`WeViewCam_windows/sdk/hikvision/win64/`（HCNetSDK.dll + HCNetSDKCom/）
- 大华：`WeViewCam_windows/sdk/dahua/win64/`（dhnetsdk.dll 等）
- 宇视：`WeViewCam_windows/sdk/uniview/win64/`（NetDEVSDK）
- 天地伟业：`WeViewCam_windows/sdk/tiandy/win64/`（NVSSDK.dll 等）
- VLC：`WeViewCam_windows/sdk/vlc/`

没有 SDK 时对应品牌自动进入模拟模式，ONVIF/GB28181 不受影响。打包缺 SDK 会明确警告，`pack.py --require-sdk` 可强制要求齐全。

## 运行 / Run

`pip install -r requirements.txt` 后运行 `python WeViewCam_windows/main.py`（Ubuntu 入口 `WeViewCam_ubuntu/main.py`）。打包：`python WeViewCam_windows/pack.py`。
双平台共享代码同步检查：`python tools/sync_platforms.py --check`。

## 来源 / Credits

本项目基于开源项目 [WeViewCam](https://github.com/langdalebecks204-bit/WeViewCam)（MIT 协议）二次开发：保留其统一设备树、ONVIF/RTSP 与局域网发现等基础，在此之上新增台账字段、清单导入品牌推断、全品牌自动识别、宇视/天地伟业原生适配、GB28181 国标接入、32 位旧机桥接、凭据加密与 Google Material 界面。原项目版权归其作者所有，LICENSE 随仓库保留。
