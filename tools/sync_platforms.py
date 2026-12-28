#!/usr/bin/env python3
"""双平台同步机制：消除 WeViewCam_windows 与 WeViewCam_ubuntu 之间的漂移。

两端是同一套代码的两个平台副本。共享文件（core/ui/adapters/locales/tests/
config_template 及两端同名的根目录文件）必须内容一致（忽略 CRLF/LF 换行差异）；
合法平台差异进白名单并注明原因，其余差异视为漂移。

用法:
    python3 tools/sync_platforms.py --check   # 报漂移，有漂移退出码 1
    python3 tools/sync_platforms.py --apply   # 按方向表/较新一侧同步漂移文件

同步方向: 优先 SYNC_DIRECTION 中人工核对过的方向；否则取 mtime 较新的一侧；
mtime 相同且不在方向表中的漂移不自动同步，报错等人工核对后补进方向表。
"""
from __future__ import annotations

import argparse
import fnmatch
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIN = ROOT / "WeViewCam_windows"
UBU = ROOT / "WeViewCam_ubuntu"

# 自动发现共享文件的目录（相对平台根）；根目录同名文件也自动纳入。
SHARED_DIRS = ["core", "ui", "adapters", "locales", "tests", "config_template"]

# 完全不参与同步的路径（生成物/运行时/厂商二进制）。
EXCLUDE_PATTERNS = [
    "__pycache__/*", "*/__pycache__/*", "*.pyc", "logs/*", "sdk/*",
    "tests/test_devices_reopen.json",  # 测试运行生成的临时文件
]

# 两端都存在但内容合法不同的文件 -> 原因。
WHITELIST_DIFF = {
    "main.py": "平台入口: Windows 版含 PyInstaller noconsole/DLL 目录配置与雅黑字体; "
               "Ubuntu 版含 OpenSSL legacy 与 Qt AT-SPI 规避、Sans 字体",
    "requirements.txt": "Windows 版多 PyInstaller 打包依赖，标题标注平台",
    ".gitignore": "Windows 版多 bridge32/sdk32、bridge32/python32 与 !WeViewCam.spec 规则",
}

# 只在一端存在且合法的路径 -> 原因（fnmatch 模式）。
WHITELIST_ONLY_IN = {
    # Windows 专属
    "bridge32/*": "32 位 SDK 桥接进程，仅 Windows",
    "core/bridge32_client.py": "32 位桥接客户端，仅 Windows",
    "tests/test_bridge32.py": "桥接测试，仅 Windows",
    "tests/test_windows_sdk.py": "Windows SDK 测试，仅 Windows",
    "WeViewCam.spec": "PyInstaller 打包配置，仅 Windows",
    "build_exe.bat": "Windows 打包脚本",
    "pack.bat": "Windows 打包脚本",
    "pack.py": "Windows 便携包打包脚本",
    "run.bat": "Windows 启动脚本",
    # Ubuntu 专属
    "install.sh": "Ubuntu 安装脚本",
    "package.sh": "Ubuntu 打包脚本",
    "package_ubuntu.py": "Ubuntu 打包脚本",
    "run.sh": "Ubuntu 启动脚本",
}

# 人工核对过的漂移同步方向: 相对路径 -> ("win->ubu" | "ubu->win", 原因)
SYNC_DIRECTION = {
    "adapters/onvif/player.py": (
        "win->ubu",
        "Windows 版已改为延迟加载 python-vlc（启动不阻塞），平台无关的改进，Ubuntu 版落后",
    ),
    "core/device_discovery.py": (
        "ubu->win",
        "Ubuntu 版是跨平台超集（Linux 网卡枚举/组播接收、SADP 加密激活、ISAPI/HCNetSDK "
        "激活回退，均有 sys.platform 守卫），Windows 版落后",
    ),
    "core/nvr_channel_provision.py": (
        "ubu->win",
        "Ubuntu 版按平台选 win64/linux64 与 DLL/SO、WinDLL/CDLL，Windows 版硬编码 win64",
    ),
    "tests/test_device_backup.py": (
        "win->ubu",
        "Windows 版多 test_channel_management_enable_online_only 用例，Ubuntu 版缺失",
    ),
}


def _excluded(rel: str) -> bool:
    return any(fnmatch.fnmatch(rel, pat) for pat in EXCLUDE_PATTERNS)


def _only_in_reason(rel: str) -> str | None:
    for pat, reason in WHITELIST_ONLY_IN.items():
        if fnmatch.fnmatch(rel, pat):
            return reason
    return None


def discover(base: Path) -> set[str]:
    """平台目录下参与同步的相对路径集合。"""
    found: set[str] = set()
    for name in SHARED_DIRS:
        d = base / name
        if not d.is_dir():
            continue
        for p in d.rglob("*"):
            if p.is_file():
                rel = p.relative_to(base).as_posix()
                if not _excluded(rel):
                    found.add(rel)
    for p in base.iterdir():
        if p.is_file() and not _excluded(p.name):
            found.add(p.name)
    return found


def _normalized(path: Path) -> bytes:
    return path.read_bytes().replace(b"\r\n", b"\n")


def scan() -> tuple[list[dict], list[dict]]:
    """返回 (漂移列表, 白名单差异列表)。"""
    win_files, ubu_files = discover(WIN), discover(UBU)
    drift: list[dict] = []
    whitelisted: list[dict] = []
    for rel in sorted(win_files | ubu_files):
        in_win, in_ubu = rel in win_files, rel in ubu_files
        if in_win and in_ubu:
            if _normalized(WIN / rel) == _normalized(UBU / rel):
                continue
            if rel in WHITELIST_DIFF:
                whitelisted.append({"rel": rel, "kind": "diff",
                                    "reason": WHITELIST_DIFF[rel]})
            else:
                drift.append({"rel": rel, "kind": "diff"})
        else:
            side = "windows" if in_win else "ubuntu"
            reason = _only_in_reason(rel)
            if reason:
                whitelisted.append({"rel": rel, "kind": f"only-in-{side}",
                                    "reason": reason})
            else:
                drift.append({"rel": rel, "kind": f"only-in-{side}"})
    return drift, whitelisted


def direction_for(item: dict) -> tuple[Path, Path, str] | None:
    """决定同步源/目标；无法决定返回 None。"""
    rel = item["rel"]
    if item["kind"] == "only-in-windows":
        return WIN / rel, UBU / rel, "仅 Windows 有，补到 Ubuntu"
    if item["kind"] == "only-in-ubuntu":
        return UBU / rel, WIN / rel, "仅 Ubuntu 有，补到 Windows"
    if rel in SYNC_DIRECTION:
        arrow, reason = SYNC_DIRECTION[rel]
        if arrow == "win->ubu":
            return WIN / rel, UBU / rel, reason
        return UBU / rel, WIN / rel, reason
    win_m = (WIN / rel).stat().st_mtime
    ubu_m = (UBU / rel).stat().st_mtime
    if win_m > ubu_m:
        return WIN / rel, UBU / rel, "Windows 版较新"
    if ubu_m > win_m:
        return UBU / rel, WIN / rel, "Ubuntu 版较新"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="只报漂移，有漂移退出码 1")
    ap.add_argument("--apply", action="store_true", help="同步漂移文件")
    args = ap.parse_args()
    if not (args.check or args.apply):
        ap.print_help()
        return 2

    drift, whitelisted = scan()
    print(f"白名单合法差异 {len(whitelisted)} 项:")
    for w in whitelisted:
        print(f"  [白名单] {w['rel']} ({w['kind']}): {w['reason']}")
    if not drift:
        print("无漂移：两端共享文件一致。")
        return 0
    print(f"漂移 {len(drift)} 项:")
    unresolved = 0
    for item in drift:
        plan = direction_for(item)
        if plan is None:
            unresolved += 1
            print(f"  [漂移] {item['rel']} ({item['kind']}): mtime 相同且无方向记录，"
                  "请人工核对后补 SYNC_DIRECTION")
            continue
        src, dst, reason = plan
        arrow = "win->ubu" if src.is_relative_to(WIN) else "ubu->win"
        if args.apply:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            print(f"  [已同步 {arrow}] {item['rel']}: {reason}")
        else:
            print(f"  [漂移 {arrow}] {item['rel']}: {reason}")
    if args.apply:
        drift_after, _ = scan()
        if drift_after:
            print(f"同步后仍有 {len(drift_after)} 项漂移（未解决 {unresolved} 项）。")
            return 1
        print("同步完成，两端一致。")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
