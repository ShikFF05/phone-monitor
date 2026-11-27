"""Сканирование установленных программ Windows.

Источники: ярлыки меню «Пуск» (.lnk) и разделы Uninstall в реестре.
Ничего не меняет — только собирает name / path / icon_path.

Рецепт взят из готовых проектов (без тяжёлых зависимостей, только pywin32):
- https://github.com/tjguk/winshell — обход меню Пуск и чтение .lnk
- https://github.com/netinvent/windows_tools/blob/master/windows_tools/installed_software/__init__.py — Uninstall 32/64
- https://brian3johnson.github.io/pywin32/com/shell.html — IShellLink.GetPath / GetIconLocation
"""
from __future__ import annotations

import os
import re
import winreg
from pathlib import Path

# Мусор, который не стоит показывать как «программу».
_SKIP_NAME = re.compile(
    r"(uninstall|unins\d*|remove|update|diagnostic|redistributable|"
    r"microsoft visual c\+\+|kb\d+|windows (driver|update)|"
    r"microsoft edge webview2|ms help|office click-to-run|"
    r"^microsoft .* redistributable)", re.I)

_SKIP_PATH = re.compile(
    r"(?:\\|^)(?:System32|SysWOW64|WinSxS|WindowsPowerShell|Installer"
    r"|Microsoft\\Windows\\|Windows\\Microsoft.NET\\)", re.I)

_START_MENU = (
    os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs"),
    os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"),
                 r"Microsoft\Windows\Start Menu\Programs"),
)

_UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
_UNINSTALL_KEYS = (
    (winreg.HKEY_LOCAL_MACHINE, _UNINSTALL, winreg.KEY_WOW64_64KEY),
    (winreg.HKEY_LOCAL_MACHINE, _UNINSTALL, winreg.KEY_WOW64_32KEY),
    (winreg.HKEY_CURRENT_USER, _UNINSTALL, 0),
    (winreg.HKEY_CURRENT_USER, _UNINSTALL, winreg.KEY_WOW64_32KEY),
)


def _split_icon(raw: str) -> str:
    """Из '\"C:\\App\\a.exe\",-27' достаём путь. Индекс иконки нам не нужен."""
    if not raw:
        return ""
    s = str(raw).strip()
    if "," in s:
        path, idx = s.rsplit(",", 1)
        if idx.strip().lstrip("-").isdigit():
            s = path
    return os.path.expandvars(s.strip().strip('"'))


def _good_file(path: str, exe_only: bool = False) -> str:
    if not path or not os.path.isfile(path):
        return ""
    if exe_only and not path.lower().endswith(".exe"):
        return ""
    if _SKIP_PATH.search(path):
        return ""
    if os.path.basename(path).lower().startswith(("unins", "uninstall", "remove")):
        return ""  # деинсталляторы под видом программ — не нужны
    return path


def _exe_of(raw: str) -> str:
    return _good_file(_split_icon(raw), exe_only=True)


def _icon_of(raw: str, fallback: str = "") -> str:
    return _good_file(_split_icon(raw)) or fallback


def _key_str(key: winreg.HKEYType, name: str) -> str:
    try:
        return str(winreg.QueryValueEx(key, name)[0] or "")
    except OSError:
        return ""


def _read_lnk(path: str) -> tuple[str, str]:
    """IShellLink надёжнее WScript.Shell: резолвит юникодные и виртуальные ярлыки."""
    import pythoncom
    from win32com.shell import shell

    link = pythoncom.CoCreateInstance(
        shell.CLSID_ShellLink, None, pythoncom.CLSCTX_INPROC_SERVER,
        shell.IID_IShellLink)
    try:
        link.QueryInterface(pythoncom.IID_IPersistFile).Load(path)
        target = link.GetPath(shell.SLGP_RAWPATH)
        target = target[0] if isinstance(target, tuple) else target
        icon = link.GetIconLocation()
        return str(target or ""), str(icon[0] if icon else "")
    finally:
        link = None  # освобождаем COM-объект до CoUninitialize


def _from_shortcuts() -> list[dict]:
    import pythoncom

    pythoncom.CoInitialize()
    found: list[dict] = []
    try:
        for root in _START_MENU:
            if not root or not os.path.isdir(root):
                continue
            for lnk in Path(root).rglob("*.lnk"):
                try:
                    target, icon_raw = _read_lnk(str(lnk))
                    exe = _exe_of(target)
                    if not exe or _SKIP_NAME.search(lnk.stem):
                        continue
                    found.append({
                        "name": lnk.stem.strip(),
                        "path": exe,
                        "icon_path": _icon_of(icon_raw, exe),
                        "type": "exe",
                        "source": "Пуск",
                    })
                except Exception:
                    continue
    finally:
        pythoncom.CoUninitialize()
    return found


def _from_registry() -> list[dict]:
    found: list[dict] = []
    for hive, sub, flags in _UNINSTALL_KEYS:
        try:
            parent = winreg.OpenKey(hive, sub, 0, winreg.KEY_READ | flags)
        except OSError:
            continue
        with parent:
            i = 0
            while i < 500:
                try:
                    child = winreg.EnumKey(parent, i)
                    i += 1
                except OSError:
                    break
                try:
                    key = winreg.OpenKey(parent, child)
                except OSError:
                    continue
                with key:
                    name = _key_str(key, "DisplayName").strip()
                    if (not name or _SKIP_NAME.search(name)
                            or _key_str(key, "SystemComponent") == "1"
                            or _key_str(key, "ParentKeyName")):
                        continue
                    raw = _key_str(key, "DisplayIcon")
                    exe = _exe_of(raw)
                    if not exe:
                        continue  # без .exe нечего запускать — ярлык надёжнее
                    found.append({
                        "name": name,
                        "path": exe,
                        "icon_path": _icon_of(raw, exe),
                        "type": "exe",
                        "source": "Реестр",
                    })
    return found


def scan_installed() -> list[dict]:
    """Отсортированный список уникальных программ (до 300 штук)."""
    items = _from_shortcuts() + _from_registry()
    unique: dict[str, dict] = {}
    for item in items:
        key = os.path.basename(item["path"]).casefold()
        old = unique.get(key)
        if old is None:
            unique[key] = item
        elif item["source"] == "Пуск" and old["source"] != "Пуск":
            unique[key] = item  # ярлык приоритетнее реестра
        elif len(item["name"]) < len(old["name"]):
            old["name"] = item["name"]
    return sorted(unique.values(), key=lambda a: a["name"].lower())[:300]
