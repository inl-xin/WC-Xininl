#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WeViewCam Windows Standalone Release Packaging Script (Open Edition).
Builds and packages WeViewCam.exe with PyQt5 into a clean distribution.

Vendor SDK binaries (Hikvision / Dahua / Uniview / Tiandy / VLC) are
proprietary and are NOT distributed with this repository (see ../README.md,
"Vendor SDKs"). If you have downloaded them from the vendors and placed
them under sdk/ locally, they are copied into the package; if they are
missing, packaging still succeeds and the affected brands fall back to
ONVIF/GB28181 or mock mode at runtime. Pass --require-sdk to fail the
build instead when any expected SDK file is missing.

Strictly ensures user's private device configuration is NOT included in the release package.
"""

import argparse
import os
import sys
import shutil
import zipfile
import subprocess

VERSION = "26.12.005"

# Key file per vendor SDK, relative to this directory. Presence of the key
# file is what the runtime adapters actually load; an empty sdk/ directory
# (fresh clone) therefore counts as "SDK missing", not "SDK present".
EXPECTED_SDKS = {
    "Hikvision HCNetSDK": os.path.join("sdk", "hikvision", "win64", "HCNetSDK.dll"),
    "Dahua NetSDK": os.path.join("sdk", "dahua", "win64", "dhnetsdk.dll"),
    "Uniview NetDEVSDK": os.path.join("sdk", "uniview", "win64", "NetDEVSDK.dll"),
    "Tiandy NVSSDK": os.path.join("sdk", "tiandy", "win64", "NVSSDK.dll"),
    "VLC libvlc": os.path.join("sdk", "vlc", "libvlc.dll"),
    # Optional 32-bit legacy bridge runtime (also not distributed with the repo)
    "32-bit bridge Python": os.path.join("bridge32", "python32", "python.exe"),
    "32-bit Dahua SDK (bridge)": os.path.join("bridge32", "sdk32", "dahua", "dhnetsdk.dll"),
    "32-bit Hikvision SDK (bridge)": os.path.join("bridge32", "sdk32", "hikvision", "HCNetSDK.dll"),
}


def check_sdks(base_dir):
    """Return (present, missing) vendor-SDK labels; never raises."""
    present, missing = [], []
    for label, rel_path in EXPECTED_SDKS.items():
        (present if os.path.isfile(os.path.join(base_dir, rel_path)) else missing).append(label)
    return present, missing


def main(argv=None):
    parser = argparse.ArgumentParser(description="Package WeViewCam for Windows (vendor SDKs optional, see README).")
    parser.add_argument(
        "--require-sdk",
        action="store_true",
        help="fail before building if any expected vendor SDK file is missing "
             "(default: warn clearly and package without it)",
    )
    args = parser.parse_args(argv)

    base_dir = os.path.dirname(os.path.abspath(__file__))

    present_sdks, missing_sdks = check_sdks(base_dir)
    if present_sdks:
        print("厂商 SDK 已就绪，将随包复制: " + ", ".join(present_sdks))
    if missing_sdks:
        print("=" * 60)
        print("警告: 以下厂商 SDK 未找到（厂商 SDK 为专有库，不随仓库分发，")
        print("请按 README「厂商 SDK」一节从各厂商官方渠道下载后放入对应目录）:")
        for label in missing_sdks:
            print(f"  - 缺失 {label}: {EXPECTED_SDKS[label]}")
        print("缺失的品牌在运行时将回退 ONVIF/GB28181 或模拟模式，原生功能不可用。")
        print("=" * 60)
        if args.require_sdk:
            print("--require-sdk 已指定且 SDK 不齐全，中止打包。")
            return 2
        print("继续打包（不含上述 SDK）；如需强制齐全请加 --require-sdk。")
    root_dir = os.path.dirname(base_dir)

    out_name = f"weviewcam_windows_v{VERSION}.zip"
    latest_name = "weviewcam_windows.zip"
    out_path = os.path.join(base_dir, out_name)
    latest_path = os.path.join(base_dir, latest_name)
    workspace_out = os.path.join(root_dir, out_name)

    dist_dir = os.path.join(base_dir, "dist", "WeViewCam")
    spec_file = os.path.join(base_dir, "WeViewCam.spec")

    # Kill any stale WeViewCam process if running
    try:
        subprocess.run(["taskkill", "/F", "/IM", "WeViewCam.exe"], capture_output=True)
    except Exception:
        pass

    # Clean legacy version zips
    legacy_zips = [
        os.path.join(base_dir, "weviewcam_windows_v0.1.2.zip"),
        os.path.join(root_dir, "weviewcam_windows_v0.1.2.zip"),
        out_path,
        latest_path
    ]
    for p in legacy_zips:
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    # Ensure config_template/devices.json exists with []
    template_dir = os.path.join(base_dir, "config_template")
    os.makedirs(template_dir, exist_ok=True)
    with open(os.path.join(template_dir, "devices.json"), "w", encoding="utf-8") as f:
        f.write("[]\n")

    # Step 1: Execute PyInstaller compilation using WeViewCam.spec
    print(f"\n正在执行 PyInstaller 原生二进制封装 v{VERSION} ...")
    subprocess.check_call(["pyinstaller", "--noconfirm", spec_file], cwd=base_dir)

    # Step 2: Ensure convenient root files exist in dist/WeViewCam (deduplicate _internal/sdk & strip dev files)
    internal_sdk = os.path.join(dist_dir, "_internal", "sdk")
    if os.path.exists(internal_sdk):
        shutil.rmtree(internal_sdk, ignore_errors=True)

    sdk_src = os.path.join(base_dir, "sdk")
    sdk_dst = os.path.join(dist_dir, "sdk")
    if os.path.exists(sdk_dst):
        shutil.rmtree(sdk_dst, ignore_errors=True)
    if os.path.exists(sdk_src):
        def _ignore_sdk_bloat(directory, files):
            ignored = set()
            norm_dir = directory.replace("\\", "/").lower()
            for f in files:
                low_f = f.lower()
                if low_f in {"play.pdb", "gdiplus.dll", "msvcr100.dll", "msvcr120.dll", "libcrypto-1_1-x64.dll"} or low_f.endswith((".lib", ".h")):
                    ignored.add(f)
                elif norm_dir.endswith("/vlc/plugins") and f in {"gui", "visualization", "lua", "services_discovery", "stream_out", "access_output", "meta_engine"}:
                    ignored.add(f)
            return ignored

        shutil.copytree(sdk_src, sdk_dst, ignore=_ignore_sdk_bloat)
    else:
        # Fresh clone: sdk/ is gitignored and absent. That is expected --
        # vendor SDKs are not distributed with the repo (see README).
        print("  -> 未找到 sdk/ 目录，发布包不含厂商 SDK（缺失清单见上方警告）")

    # 32-bit legacy SDK bridge (bridge32.py + python32 + sdk32) beside exe.
    # bridge32.py ships with the repo; python32/ and sdk32/ are local-only
    # (gitignored) and are copied only when present.
    bridge_src = os.path.join(base_dir, "bridge32")
    bridge_dst = os.path.join(dist_dir, "bridge32")
    if os.path.exists(bridge_src):
        if os.path.exists(bridge_dst):
            shutil.rmtree(bridge_dst, ignore_errors=True)
        shutil.copytree(bridge_src, bridge_dst,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    for f in ["icon.ico", "icon.png", "README.md"]:
        src_f = os.path.join(base_dir, f)
        dst_f = os.path.join(dist_dir, f)
        if os.path.exists(src_f):
            shutil.copy2(src_f, dst_f)

    # Step 3: STRICT PRIVACY SANITIZATION
    # Overwrite any devices.json in dist with clean empty array []
    dist_cfg = os.path.join(dist_dir, "config", "devices.json")
    os.makedirs(os.path.dirname(dist_cfg), exist_ok=True)
    with open(dist_cfg, "w", encoding="utf-8") as f:
        f.write("[]\n")
    print("  -> 已重置发布包中 config/devices.json 为纯净空模板 [] (避免打包本地用户设备)")

    internal_cfg = os.path.join(dist_dir, "_internal", "config", "devices.json")
    if os.path.exists(os.path.dirname(internal_cfg)):
        with open(internal_cfg, "w", encoding="utf-8") as f:
            f.write("[]\n")

    # Ensure no license files are bundled into distribution
    for root, dirs, files in os.walk(dist_dir):
        for f in files:
            if f.lower().endswith(".lic"):
                try:
                    os.remove(os.path.join(root, f))
                    print(f"  -> 已剔除商业授权文件: {f}")
                except Exception:
                    pass

    print(f"正在打包 WeViewCam Windows 独立可执行程序发布包: {out_name} ...")

    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(dist_dir):
            dirs[:] = [d for d in dirs if d != "__pycache__" and not d.startswith(".")]
            for f in files:
                if f.endswith((".pyc", ".lic")):
                    continue
                full_f = os.path.join(root, f)
                rel_f = os.path.relpath(full_f, os.path.dirname(dist_dir))
                zf.write(full_f, arcname=rel_f)

    # Copy to latest and workspace root
    shutil.copy2(out_path, latest_path)
    shutil.copy2(out_path, workspace_out)
    top_root = os.path.dirname(root_dir)
    if os.path.exists(top_root):
        shutil.copy2(out_path, os.path.join(top_root, out_name))
        shutil.copy2(out_path, os.path.join(top_root, latest_name))

    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    print(f"\n========================================================")
    print(f"Windows EXE 打包成功 (v{VERSION})!")
    print(f"发布压缩包: {out_path} ({size_mb:.2f} MB)")
    print(f"工作区副本: {workspace_out}")
    print(f"隐私安全核查: 已完全剔除任何用户私有设备配置")
    if missing_sdks:
        print(f"注意: 本包未包含以下厂商 SDK: {', '.join(missing_sdks)}")
        print("      相关品牌将回退 ONVIF/GB28181 或模拟模式（见 README「厂商 SDK」）。")
    print(f"========================================================")
    return 0

if __name__ == "__main__":
    sys.exit(main())
