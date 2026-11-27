"""Список программ: автопоиск, запуск, хранение в config.json."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from pathlib import Path

from .paths import USER_DIR

BASE = USER_DIR
CONFIG = USER_DIR / "config.json"

# Закреплённый раздел «Быстрый доступ» — ровно 4 кнопки на главном экране.
QUICK_ID = "quick"
QUICK_NAME = "Быстрый доступ"
QUICK_EMOJI = "⚡"
QUICK_SLOTS = 4

DEFAULTS = [
    {"id": "telegram", "name": "Telegram", "icon": "✈️", "type": "exe",
     "path": r"D:\program\Telegram Desktop\Telegram.exe"},
    {"id": "steam", "name": "Steam", "icon": "🎮", "type": "exe",
     "path": r"D:\program\steam\steam.exe"},
    {"id": "discord", "name": "Discord", "icon": "💬", "type": "shell",
     "path": "discord://", "icon_path": r"%LOCALAPPDATA%\Discord\Discord.exe"},
    {"id": "browser", "name": "Браузер", "icon": "🌐", "type": "url",
     "path": "https://yandex.ru",
     "icon_path": r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"},
]


def _exists(entry: dict) -> bool:
    if entry.get("type") in ("url", "shell"):
        return True
    p = entry.get("path")
    return bool(p) and os.path.exists(os.path.expandvars(p))


# --- иконки программ: берём из .exe через Windows, один раз кэшируем ---
_ICON_CACHE: dict[str, bytes | None] = {}


def _icon_source(entry: dict) -> str | None:
    raw = entry.get("icon_path") or (entry.get("path") if entry.get("type", "exe") == "exe" else None)
    if raw:
        p = os.path.expandvars(raw)
        if os.path.exists(p):
            return p
    aid = (entry.get("id") or "").lower()
    if aid == "discord":
        for p in (r"%LOCALAPPDATA%\Discord\Discord.exe",
                  r"%LOCALAPPDATA%\Discord\app-1.0.9270\Discord.exe"):
            p = os.path.expandvars(p)
            if os.path.exists(p):
                return p
    if aid in ("browser", "edge", "chrome"):
        for p in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                  r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
            if os.path.exists(p):
                return p
    return None


def _extract_icon(path: str, size: int = 64) -> bytes | None:
    import win32con
    import win32gui
    import win32ui
    from PIL import Image

    large, small = win32gui.ExtractIconEx(path, 0)
    icons = list(large) + list(small)
    if not icons:
        return None
    screen_dc = win32gui.GetDC(0)
    try:
        dc = win32ui.CreateDCFromHandle(screen_dc)
        mem = dc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(dc, size, size)
        mem.SelectObject(bmp)
        win32gui.DrawIconEx(mem.GetSafeHdc(), 0, 0, icons[0], size, size, 0,
                            None, win32con.DI_NORMAL)
        bits = bmp.GetBitmapBits(True)
        img = Image.frombuffer("RGBA", (size, size), bits, "raw", "BGRA", 0, 1).copy()
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return buf.getvalue()
    finally:
        win32gui.ReleaseDC(0, screen_dc)
        for h in icons:
            try:
                win32gui.DestroyIcon(h)
            except Exception:
                pass


def icon_bytes(path: str) -> bytes | None:
    """Иконка по пути к .exe (для микшера и своих программ)."""
    path = os.path.expandvars(path)
    if not path or not os.path.exists(path):
        return None
    key = "path:" + path.lower()
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    try:
        data = _extract_icon(path)
    except Exception as e:
        print(f"[apps] иконка {path}: {e}", file=sys.stderr)
        data = None
    _ICON_CACHE[key] = data
    return data


def get_icon(app_id: str) -> bytes | None:
    if app_id in _ICON_CACHE:
        return _ICON_CACHE[app_id]
    data = None
    try:
        app = next((a for a in ensure_config()["apps"] if a.get("id") == app_id), None)
        if app:
            path = _icon_source(app)
            if path:
                data = icon_bytes(path)
    except Exception as e:
        print(f"[apps] иконка {app_id}: {e}", file=sys.stderr)
    _ICON_CACHE[app_id] = data
    return data


def load_config() -> dict:
    if CONFIG.exists():
        try:
            cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
            cfg.setdefault("categories", [])
            return cfg
        except Exception as e:
            print(f"[apps] битый config.json: {e}", file=sys.stderr)
    return {"apps": [], "categories": []}


def save_config(cfg: dict) -> None:
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_config() -> dict:
    cfg = load_config()
    changed = False
    if not cfg.get("apps"):
        cfg["apps"] = list(DEFAULTS)
        changed = True
    if "categories" not in cfg:
        cfg["categories"] = []
        changed = True
    # быстрый доступ есть всегда, даже в старом конфиге
    cats = cfg.get("categories") or []
    quick = next((c for c in cats if isinstance(c, dict) and c.get("id") == QUICK_ID), None)
    if quick is None:
        quick = {
            "id": QUICK_ID, "name": QUICK_NAME, "emoji": QUICK_EMOJI,
            "apps": [a.get("id") for a in cfg["apps"] if a.get("id")][:QUICK_SLOTS],
        }
        cats.insert(0, quick)
        cfg["categories"] = cats
        changed = True
    else:
        if quick.get("name") != QUICK_NAME or quick.get("emoji") != QUICK_EMOJI \
                or len(quick.get("apps") or []) > QUICK_SLOTS:
            quick["name"] = QUICK_NAME
            quick["emoji"] = QUICK_EMOJI
            quick["apps"] = list(quick.get("apps") or [])[:QUICK_SLOTS]
            changed = True
        if cats and cats[0] is not quick:
            cats.remove(quick)
            cats.insert(0, quick)
            changed = True
    if changed:
        save_config(cfg)
    return cfg


def list_apps() -> list[dict]:
    cfg = ensure_config()
    out = []
    for a in cfg["apps"]:
        out.append({
            "id": a.get("id"),
            "name": a.get("name"),
            "icon": a.get("icon", "🚀"),
            "available": _exists(a),
        })
    return out


def list_categories() -> list[dict]:
    """Категорииprog: имя, эмодзи и ID программ внутри (только существующие)."""
    cfg = ensure_config()
    valid = {a.get("id") for a in cfg.get("apps", [])}
    out: list[dict] = []
    seen: set[str] = set()
    for c in cfg.get("categories", []):
        if not isinstance(c, dict):
            continue
        name = str(c.get("name") or "").strip()
        if not name:
            continue
        cid = str(c.get("id") or _slug(name)).strip() or _slug(name)
        if cid in seen:
            cid = f"{cid}-{len(seen) + 1}"
        seen.add(cid)
        ids: list[str] = []
        for app_id in c.get("apps", []) or []:
            app_id = str(app_id)
            if app_id in valid and app_id not in ids:
                ids.append(app_id)
        out.append({
            "id": cid,
            "name": name,
            "emoji": str(c.get("emoji") or "📁"),
            "apps": ids,
        })
    return out


def _slug(name: str) -> str:
    base = "".join(c.lower() if c.isalnum() else "-" for c in name).strip("-")
    return base or "app"


def add_app(data: dict) -> tuple[bool, str]:
    cfg = ensure_config()
    name = (data.get("name") or "").strip()
    path = (data.get("path") or "").strip()
    if not name or not path:
        return False, "нужны имя и путь"
    app_id = (data.get("id") or _slug(name)).strip()
    if any(a.get("id") == app_id for a in cfg["apps"]):
        return False, "такая кнопка уже есть"
    cfg["apps"].append({
        "id": app_id,
        "name": name,
        "icon": data.get("icon") or "🚀",
        "type": data.get("type") or "exe",
        "path": path,
        "args": data.get("args") or [],
    })
    save_config(cfg)
    return True, app_id


def update_app(app_id: str, data: dict) -> tuple[bool, str]:
    cfg = ensure_config()
    app = next((a for a in cfg["apps"] if a.get("id") == app_id), None)
    if not app:
        return False, "нет такой кнопки"
    for field in ("name", "icon", "type", "path", "args"):
        if field in data:
            app[field] = data[field]
    save_config(cfg)
    return True, "обновлено"


def remove_app(app_id: str) -> tuple[bool, str]:
    cfg = ensure_config()
    before = len(cfg["apps"])
    cfg["apps"] = [a for a in cfg["apps"] if a.get("id") != app_id]
    if len(cfg["apps"]) == before:
        return False, "нет такой кнопки"
    for c in cfg.get("categories", []):
        c["apps"] = [i for i in (c.get("apps") or []) if i != app_id]
    save_config(cfg)
    return True, "удалено"


def _focus_running(entry: dict) -> bool:
    """Если программа уже открыта — поднять её окно поверх остальных."""
    src = entry.get("icon_path") or (entry.get("path") if entry.get("type", "exe") == "exe" else None)
    if not src:
        return False
    name = Path(os.path.expandvars(src)).stem.lower()
    try:
        import psutil
        import win32con
        import win32gui
        import win32process

        pids = {p.pid for p in psutil.process_iter(["name"])
                if (p.info["name"] or "").lower() == name + ".exe"}
        if not pids:
            return False
        found: list[int] = []

        def cb(hwnd, _):
            if (win32process.GetWindowThreadProcessId(hwnd)[1] in pids
                    and win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd)):
                found.append(hwnd)

        win32gui.EnumWindows(cb, None)
        if not found:
            return False
        hwnd = found[0]
        try:
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetWindowPos(hwnd, win32con.HWND_TOPMOST, 0, 0, 0, 0,
                                  win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW)
            win32gui.SetWindowPos(hwnd, win32con.HWND_NOTOPMOST, 0, 0, 0, 0,
                                  win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW)
            win32gui.SetForegroundWindow(hwnd)
        except Exception:
            # Windows иногда не даёт фокус из фонового процесса — жмём Alt, как в TabDeck
            import win32api
            win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
            try:
                win32gui.SetForegroundWindow(hwnd)
            finally:
                win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        return True
    except Exception as e:
        print(f"[apps] поднять окно {name}: {e}", file=sys.stderr)
        return False


def launch(app_id: str) -> tuple[bool, str]:
    cfg = ensure_config()
    app = next((a for a in cfg["apps"] if a.get("id") == app_id), None)
    if not app:
        return False, "нет такой программы"

    if _focus_running(app):
        return True, "уже открыто — на передний план"

    t = app.get("type", "exe")
    path = os.path.expandvars(app.get("path", ""))
    args = app.get("args", [])

    try:
        if t == "url":
            os.startfile(path)  # откроет в браузере по умолчанию
        elif t == "shell":
            os.startfile(path)
        else:
            if not os.path.exists(path):
                return False, f"файл не найден: {path}"
            subprocess.Popen([path, *args], cwd=os.path.dirname(path) or None,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
        return True, "запущено"
    except Exception as e:
        return False, str(e)
