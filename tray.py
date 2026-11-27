"""Иконка Phone Monitor в трее: сервер живёт в фоне, окно — по клику."""
from __future__ import annotations

import queue
import sys
import threading

import pystray
from PIL import Image, ImageDraw

from server.paths import RES_DIR

_ICON: pystray.Icon | None = None


def make_image() -> Image.Image:
    path = RES_DIR / "settings.ico"
    try:
        return Image.open(path).copy()
    except Exception:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((6, 6, 58, 58), fill="#4ade80")
        d.text((22, 20), "PM", fill="#0b0f14")
        return img


def run_tray(actions: "queue.Queue[str]", settings_open: threading.Event) -> None:
    global _ICON
    menu = pystray.Menu(
        pystray.MenuItem("Настройки", lambda: _ask(actions, settings_open, "settings"), default=True),
        pystray.MenuItem("Обновить телефон", lambda: actions.put("refresh")),
        pystray.MenuItem("Выход", lambda: actions.put("exit")),
    )
    _ICON = pystray.Icon("PhoneMonitor", make_image(), "Phone Monitor — сервер включён", menu)
    print("[tray] иконка в трее", flush=True)
    try:
        _ICON.run()
    except Exception as e:
        print(f"[tray] иконка не запустилась: {e}", file=sys.stderr)
        actions.put("fallback")


def _ask(actions: "queue.Queue[str]", settings_open: threading.Event, action: str) -> None:
    if not settings_open.is_set():
        actions.put(action)


def stop() -> None:
    if _ICON is not None:
        try:
            _ICON.stop()
        except Exception:
            pass
