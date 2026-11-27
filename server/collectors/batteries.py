"""Заряд наушников, мыши и клавиатуры.

Основной путь — HID-ресиверы (код из проекта DockBattery / HS5_Battery).
Резерв — PnP-свойство DEVPKEY_Device_BatteryPercentage через ctypes.
"""
from __future__ import annotations

import ctypes
import sys
import time
import uuid
import winreg
from ctypes import wintypes

import hid

_KINDS = ("headphones", "mouse", "keyboard")
_LABELS = {"headphones": "наушники", "mouse": "мышь", "keyboard": "клавиатура"}

# Из D:\program\драйвер донгл\project\config.json — проверено на этом железе
_DEVICES = {
    "mouse": {"vids": (0x3151,), "pids": (0x5007, 0x4026, 0x4027, 0x5008),
              "usage_page": 0xFFFF, "interface": 2},
    "headphones": {"vids": (0x10D6,), "pids": (0xB011,),
                   "usage_page": 0xFF90, "report_id": 0x55},
    "keyboard": {"vids": (0x3554,), "pids": (0xFA09,),
                 "usage_page": 0xFF02, "usage": 0x0002,
                 "report_id": 0x13, "command": 0x4A},
}


def _find(vids, pids, usage_page=None, interface=None, usage=None):
    out = []
    for d in hid.enumerate():
        if d["vendor_id"] not in vids or d["product_id"] not in pids:
            continue
        if usage_page is not None and d.get("usage_page") != usage_page:
            continue
        if interface is not None and d.get("interface_number") != interface:
            continue
        if usage is not None and d.get("usage") != usage:
            continue
        out.append(d)
    return out


def _open(info):
    dev = hid.device()
    dev.open_path(info["path"])
    return dev


def read_mouse() -> int | None:
    """AJAZZ AJ159 APEX: feature report 0xF7 -> 0x05, байт 3."""
    cfg = _DEVICES["mouse"]
    seen = set()
    for info in _find(cfg["vids"], cfg["pids"], cfg["usage_page"], cfg["interface"]):
        if info["path"] in seen:
            continue
        seen.add(info["path"])
        dev = None
        try:
            dev = _open(info)
            dev.send_feature_report([0x00, 0xF7] + [0] * 62)
            time.sleep(0.08)
            for _ in range(8):
                r = dev.get_feature_report(0x05, 65)
                if len(r) >= 8 and r[0] == 0x05 and r[1] == 0 and 0 < r[3] <= 100:
                    return r[3]
                time.sleep(0.06)
        except Exception as e:
            print(f"[battery] мышь: {e}", file=sys.stderr)
        finally:
            if dev:
                dev.close()
    return None


def read_headphones() -> int | None:
    """Dark Project HS5: output/input report 0x55, байт 3."""
    cfg = _DEVICES["headphones"]
    rid = cfg["report_id"]
    for info in _find(cfg["vids"], cfg["pids"], cfg["usage_page"]):
        dev = None
        try:
            dev = _open(info)
            dev.write([rid, 0x65, 0x01] + [0] * 62)
            for _ in range(12):
                r = dev.read(300, 150)
                if (r and len(r) >= 4 and r[0] == rid and r[1] == 0x65
                        and r[2] == 0x01 and 0 <= r[3] <= 100):
                    return r[3]
        except Exception as e:
            print(f"[battery] наушники: {e}", file=sys.stderr)
        finally:
            if dev:
                dev.close()
    return None


def read_keyboard() -> int | None:
    """Клавиатура на ресивере 3554:FA09: report 0x13, команда 0x4A."""
    cfg = _DEVICES["keyboard"]
    rid, cmd = cfg["report_id"], cfg["command"]
    candidates = _find(cfg["vids"], cfg["pids"], cfg["usage_page"])
    candidates = [d for d in candidates if d.get("usage") == cfg["usage"]] or candidates
    for info in candidates:
        dev = None
        try:
            dev = _open(info)
            req = bytearray(20)
            req[0], req[1] = rid, cmd
            req[19] = sum(req[:19]) & 0xFF
            for _ in range(3):
                dev.write(bytes(req))
                deadline = time.time() + 0.45
                while time.time() < deadline:
                    r = dev.read(20, 150)
                    if not r:
                        continue
                    rr = list(r)
                    if (len(rr) < 20 or rr[0] != rid or (rr[1] & 0x7F) != cmd
                            or (sum(rr[:19]) & 0xFF) != rr[19]):
                        continue
                    if 1 <= rr[5] <= 100:
                        return rr[5]
                    break
        except Exception as e:
            print(f"[battery] клавиатура: {e}", file=sys.stderr)
        finally:
            if dev:
                dev.close()
    return None


# ---------- резерв: PnP-свойство для устройств без HID-протокола ----------

_BATTERY_KEY = "{104EA319-6EE2-4701-BD47-8DDBF425BBE5}"
_DESC_KEY = "{A45C254E-DF1C-4EFD-8020-67D146A850E0}"


class GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD),
                ("d3", wintypes.WORD), ("d4", ctypes.c_ubyte * 8)]


class DEVPROPKEY(ctypes.Structure):
    _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]


def _key(text: str, pid: int) -> DEVPROPKEY:
    u = uuid.UUID(text)
    return DEVPROPKEY(
        GUID(u.time_low, u.time_mid, u.time_hi_version, tuple(u.bytes[8:])), pid)


_KEY_BAT = _key(_BATTERY_KEY, 2)
_KEY_DESC = _key(_DESC_KEY, 2)
_cm = ctypes.windll.cfgmgr32
_cm.CM_Get_DevNode_PropertyW.argtypes = [
    wintypes.ULONG, ctypes.POINTER(DEVPROPKEY), ctypes.POINTER(wintypes.ULONG),
    ctypes.c_void_p, ctypes.POINTER(wintypes.ULONG), wintypes.DWORD,
]
_cm.CM_Get_DevNode_PropertyW.restype = wintypes.ULONG
_cm.CM_Get_Device_ID_List_SizeW.argtypes = [
    ctypes.POINTER(wintypes.ULONG), wintypes.LPCWSTR, wintypes.DWORD,
]
_cm.CM_Get_Device_ID_ListW.argtypes = [
    wintypes.LPCWSTR, ctypes.c_void_p, wintypes.ULONG, wintypes.DWORD,
]
_cm.CM_Locate_DevNodeW.argtypes = [
    ctypes.POINTER(wintypes.ULONG), wintypes.LPCWSTR, wintypes.DWORD,
]


def _prop(node: int, key: DEVPROPKEY) -> bytes | None:
    size = wintypes.ULONG(0)
    typ = wintypes.ULONG()
    if _cm.CM_Get_DevNode_PropertyW(node, ctypes.byref(key), ctypes.byref(typ),
                                    None, ctypes.byref(size), 0) not in (0, 26):
        return None
    if not size.value or size.value > 4096:
        return None
    buf = ctypes.create_string_buffer(size.value)
    if _cm.CM_Get_DevNode_PropertyW(node, ctypes.byref(key), ctypes.byref(typ),
                                    buf, ctypes.byref(size), 0):
        return None
    return buf.raw[:size.value]


def _kind(name: str, instance_id: str) -> str | None:
    s = (name + " " + instance_id).lower()
    if any(w in s for w in ("mouse", "мышь", "trackpad", "тачпад")):
        return "mouse"
    if any(w in s for w in ("keyboard", "клавиатур")):
        return "keyboard"
    if any(w in s for w in ("headphone", "headset", "наушник", "buds",
                            "airpod", "hands-free", "avrcp", "stereo")):
        return "headphones"
    return None


def _scan_pnp() -> dict[str, dict]:
    count = wintypes.ULONG()
    _cm.CM_Get_Device_ID_List_SizeW(ctypes.byref(count), None, 0x100)
    buf = ctypes.create_unicode_buffer(count.value or 1)
    _cm.CM_Get_Device_ID_ListW(None, buf, count.value, 0x100)
    raw_ids = ctypes.string_at(buf, max(1, count.value) * 2)
    ids = [x for x in raw_ids.decode("utf-16-le", "replace").split("\0") if x]

    found: dict[str, dict] = {}
    for instance_id in ids:
        node = wintypes.ULONG()
        if _cm.CM_Locate_DevNodeW(ctypes.byref(node), instance_id, 0):
            continue
        raw = _prop(node, _KEY_BAT)
        if not raw:
            continue
        level = raw[0] if len(raw) == 1 else int.from_bytes(raw[:4], "little")
        if not 0 <= level <= 100:
            continue
        desc = _prop(node, _KEY_DESC)
        name = (desc.decode("utf-16-le", "replace").rstrip("\0")
                if desc else instance_id.split("\\")[0])
        kind = _kind(name, instance_id)
        if kind:
            found.setdefault(kind, {"name": name, "level": level})
    return found


_cache: tuple[float, list[dict]] | None = None


def get_batteries() -> list[dict]:
    """Всегда три слота: наушники, мышь, клавиатура."""
    global _cache
    now = time.time()
    if _cache and now - _cache[0] < 15:
        return _cache[1]

    levels = {
        "headphones": read_headphones(),
        "mouse": read_mouse(),
        "keyboard": read_keyboard(),
    }
    fallback = {}
    if any(v is None for v in levels.values()):
        try:
            fallback = _scan_pnp()
        except Exception as e:
            print(f"[battery] PnP: {e}", file=sys.stderr)

    out = []
    for kind in _KINDS:
        level = levels[kind]
        name = _LABELS[kind]
        if level is None and kind in fallback:
            level = fallback[kind]["level"]
            name = fallback[kind]["name"]
        out.append({"kind": kind, "name": name, "level": level})

    _cache = (now, out)
    return out
