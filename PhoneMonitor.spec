# -*- mode: python ; coding: utf-8 -*-
"""Один exe: сервер + настройки. web/ и config.json живут рядом с exe."""
from PyInstaller.utils.hooks import collect_submodules

hidden = [
    "settings",
    "server", "server.paths", "server.apps", "server.main", "server.scanner",
    "server.collectors", "server.collectors._winrt",
    "server.collectors.audio", "server.collectors.batteries",
    "server.collectors.media", "server.collectors.notifs",
    "server.collectors.stats",
    "aiohttp", "psutil", "hid", "winappaudiorouter", "ttkbootstrap", "PIL.Image", "pystray", "tray",
    "pycaw", "pycaw.pycaw", "pycaw.utils", "pycaw.constants",
    "pycaw.api.audiopolicy", "pycaw.api.audiopolicy.IAudioSessionControl2",
    "win32api", "win32con", "win32gui", "win32pdh", "win32process", "win32ui",
    "pythoncom", "win32com", "win32com.shell", "win32com.client",
]
hidden += collect_submodules("winsdk")
# тесты comtypes в exe не нужны — только раздувают и тормозят сборку
hidden += collect_submodules("comtypes", filter=lambda n: ".test" not in n and not n.endswith(".test"))

a = Analysis(
    ["main.py"],
    pathex=[SPECPATH],
    binaries=[],
    datas=[("settings.ico", ".")],
    hiddenimports=hidden,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PhoneMonitor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=["settings.ico"],
)
