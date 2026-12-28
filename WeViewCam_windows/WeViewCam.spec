# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for WeViewCam Windows portable build (onedir).

The vendor SDK tree (sdk/) is intentionally NOT bundled into _internal;
pack.py copies it next to WeViewCam.exe, where main.py and the adapters
look for it at runtime.
"""
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

datas = [
    ("locales", "locales"),
    ("config_template", "config"),
    ("icon.ico", "."),
    ("icon.png", "."),
]
# onvif-zeep ships WSDL/XSD data files that must travel with the package.
datas += collect_data_files("onvif")
datas += collect_data_files("zeep")

hiddenimports = []
hiddenimports += collect_submodules("onvif")
hiddenimports += [
    "vlc",
    "cv2",
    "openpyxl",
    "PyQt5.QtSvg",
]

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "tkinter", "test"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WeViewCam",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="icon.ico",
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="WeViewCam",
)
