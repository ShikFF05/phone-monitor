"""Уведомления Windows (Центр уведомлений) через UserNotificationListener."""
from __future__ import annotations

import sys
import time

from winsdk.windows.ui.notifications import NotificationKinds
from winsdk.windows.ui.notifications.management import (
    UserNotificationListener,
    UserNotificationListenerAccessStatus,
)

from ._winrt import winrt

_cache: list[dict] = []
_cache_at = 0.0
_access: str = "unknown"  # unknown | allowed | denied
_MAX = 30


def _texts(notification) -> list[str]:
    out: list[str] = []
    try:
        bindings = notification.visual.bindings
        if not bindings:
            return out
        for el in bindings[0].get_text_elements():
            t = (el.text or "").strip()
            if t:
                out.append(t)
    except Exception:
        pass
    return out


async def _fetch() -> tuple[str, list[dict]]:
    listener = UserNotificationListener.current
    status = await listener.request_access_async()
    if status != UserNotificationListenerAccessStatus.ALLOWED:
        return "denied", []

    items = await listener.get_notifications_async(NotificationKinds.TOAST)
    out: list[dict] = []
    for n in items:
        try:
            app = n.app_info.display_info.display_name or "Приложение"
            texts = _texts(n)
            if not texts:
                continue
            try:
                ts = n.creation_time.timestamp()
            except Exception:
                ts = time.time()
            out.append({
                "app": app,
                "title": texts[0],
                "text": " ".join(texts[1:]) if len(texts) > 1 else "",
                "time": time.strftime("%H:%M", time.localtime(ts)),
                "ts": ts,
            })
        except Exception:
            continue
    out.sort(key=lambda x: x["ts"], reverse=True)
    return "allowed", out[:_MAX]


def get_notifications() -> list[dict]:
    global _cache, _cache_at, _access
    now = time.time()
    if now - _cache_at < 2.5:
        return _cache
    _cache_at = now
    try:
        status, items = winrt.run(_fetch())
        _access = status
        if status == "allowed":
            _cache = items
        else:
            _cache = []
    except Exception as e:
        print(f"[notifs] {e}", file=sys.stderr)
    return _cache


def access_status() -> str:
    return _access
