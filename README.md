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
- Google Material 风格界面，Windows 便携版解压双击可用

## SDK 说明 / Vendor SDKs

厂商 SDK 为各厂商专有库，不随仓库分发。请到各厂商官方渠道下载后放入对应目录：

- 海康：`WeViewCam_windows/sdk/hikvision/win64/`（HCNetSDK.dll + HCNetSDKCom/）
- 大华：`WeViewCam_windows/sdk/dahua/win64/`（dhnetsdk.dll 等）
- 宇视：`WeViewCam_windows/sdk/uniview/win64/`（NetDEVSDK）
- 天地伟业：`WeViewCam_windows/sdk/tiandy/win64/`（NVSSDK.dll 等）
- VLC：`WeViewCam_windows/sdk/vlc/`

没有 SDK 时对应品牌自动进入模拟模式，ONVIF/GB28181 不受影响。

## 运行 / Run

Windows: `pip install PyQt5 openpyxl onvif-zeep python-vlc opencv-python`，然后 `python WeViewCam_windows/main.py`。打包：`python WeViewCam_windows/pack.py`。
Ubuntu: 同上，入口 `WeViewCam_ubuntu/main.py`。

## 来源 / Credits

基于开源项目 WeViewCam（MIT）二次开发，保留原 LICENSE。
