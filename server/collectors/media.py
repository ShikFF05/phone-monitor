"""Медиа: все активные плееры Windows (SMTC) + управление + обложки."""
from __future__ import annotations

import asyncio
import hashlib
import sys
import time

from winsdk.windows.media.control import (
    GlobalSystemMediaTransportControlsSessionManager as SessionManager,
)
from winsdk.windows.storage.streams import DataReader

from ._winrt import winrt

_art_cache: dict[str, dict] = {}   # ключ обложки -> bytes/mime
_snapshots: list[dict] = []        # последние снимки всех сессий
_last_app: str | None = None


def _status_name(info) -> str:
    try:
        return info.playback_status.name.lower()
    except Exception:
        return str(info.playback_status).split(".")[-1].lower()


async def _read_thumb(props) -> bytes | None:
    thumb = props.thumbnail
    if thumb is None:
        return None
    stream = await thumb.open_read_async()
    size = stream.size
    if not size:
        return None
    reader = DataReader(stream)
    await reader.load_async(size)
    buf = bytearray(size)
    reader.read_bytes(buf)
    return bytes(buf)


async def _snapshot_one(s) -> dict | None:
    try:
        props = await asyncio.wait_for(s.try_get_media_properties_async(), timeout=2.0)
        info = s.get_playback_info()
        tl = s.get_timeline_properties()
        status = _status_name(info)
    except Exception:
        return None

    position = tl.position.total_seconds() if tl.position else 0
    start = tl.start_time.total_seconds() if tl.start_time else 0
    end = tl.end_time.total_seconds() if tl.end_time else 0
    duration = max(0.0, end - start)

    # позиция в снимке «замирает» — докручиваем, пока трек играет
    try:
        updated = tl.last_updated_time.timestamp()
        elapsed = time.time() - updated
        if status == "playing" and 0 <= elapsed < 5:
            position += elapsed
    except Exception:
        pass
    position = max(0.0, min(position, duration or position))

    app_id = s.source_app_user_model_id or ""
    return {
        "key": app_id.replace(".exe", ""),
        "app_id": app_id,
        "app": app_id.replace(".exe", ""),
        "title": props.title or "",
        "artist": props.artist or "",
        "album": props.album_title or "",
        "status": status,
        "position": round(position, 1),
        "duration": round(duration, 1),
        "thumb": await asyncio.wait_for(_read_thumb(props), timeout=2.0),
    }


async def _snapshot_all():
    mgr = await SessionManager.request_async()
    out: list[dict] = []
    for s in mgr.get_sessions():
        snap = await _snapshot_one(s)
        if snap:
            out.append(snap)
    # играющий плеер первый, дальше по порядку Windows
    out.sort(key=lambda x: (0 if x["status"] == "playing" else 1, x["app"].lower()))
    return out


def _collect() -> list[dict]:
    """Снимаем все медиа-сессии и раскладываем обложки по ключам."""
    global _snapshots, _last_app
    try:
        raw = winrt.run(_snapshot_all(), timeout=12.0)
    except Exception as e:
        print(f"[media] {e}", file=sys.stderr)
        return _snapshots

    used: set[str] = set()
    for snap in raw:
        thumb = snap.pop("thumb", None)
        if thumb:
            v = hashlib.md5(thumb).hexdigest()[:10]
            snap["art_version"] = v
            snap["has_art"] = True
            used.add(v)
            if v not in _art_cache:
                _art_cache[v] = {
                    "data": thumb,
                    "mime": "image/png" if thumb[:4] == b"\x89PNG" else "image/jpeg",
                }
        else:
            snap["art_version"] = "0"
            snap["has_art"] = False
    # старые обложки не нужны — память не раздуваем
    for k in list(_art_cache):
        if k not in used:
            _art_cache.pop(k, None)

    _snapshots = raw
    _last_app = raw[0]["app_id"] if raw else None
    return _snapshots


def get_media_list() -> list[dict]:
    return [dict(m) for m in _collect()]


def get_media() -> dict | None:
    """Первая (обычно играющая) сессия — для обратной совместимости."""
    items = get_media_list()
    return items[0] if items else None


def get_art(key: str | None = None) -> tuple[bytes | None, str]:
    item = _art_cache.get(key or "") if key else None
    if item:
        return item["data"], item["mime"]
    first = next((m for m in _snapshots if m.get("has_art")), None)
    item = _art_cache.get(first["art_version"]) if first else None
    return (item["data"], item["mime"]) if item else (None, "image/png")


# ---------- громкость ТОЛЬКО выбранного музыкального приложения ----------
def _music_session(app_id: str | None):
    from pycaw.pycaw import AudioUtilities

    want = (app_id or _last_app or "").lower().replace(".exe", "")
    for s in AudioUtilities.GetAllSessions():
        p = s.Process
        if not p:
            continue
        name = (p.name() or "").lower().replace(".exe", "")
        if want and name == want:
            return s
    return None


def get_volume(app_id: str | None = None) -> int | None:
    """Процент 0..100 или None, если плеера нет."""
    try:
        from pycaw.pycaw import ISimpleAudioVolume
        s = _music_session(app_id)
        if not s:
            return None
        vol = s._ctl.QueryInterface(ISimpleAudioVolume).GetMasterVolume()
        return int(round(vol * 100))
    except Exception as e:
        print(f"[media] громкость: {e}", file=sys.stderr)
        return None


def set_volume(value: int, app_id: str | None = None) -> bool:
    try:
        from pycaw.pycaw import ISimpleAudioVolume
        s = _music_session(app_id)
        if not s:
            return False
        v = max(0.0, min(1.0, float(value) / 100.0))
        s._ctl.QueryInterface(ISimpleAudioVolume).SetMasterVolume(v, None)
        return True
    except Exception as e:
        print(f"[media] громкость: {e}", file=sys.stderr)
        return False


async def _control(action: str, app_id: str | None):
    mgr = await SessionManager.request_async()
    sessions = mgr.get_sessions()
    s = None
    if app_id:
        for sess in sessions:
            if (sess.source_app_user_model_id or "").lower() == app_id.lower():
                s = sess
                break
    if s is None:
        # старое поведение: играющий трек > первый попавшийся
        for sess in sessions:
            try:
                if _status_name(sess.get_playback_info()) == "playing":
                    s = sess
                    break
            except Exception:
                pass
        if s is None and sessions:
            s = sessions[0]
    if s is None:
        return False, "нет активного плеера"
    if action == "play_pause":
        ok = await s.try_toggle_play_pause_async()
    elif action == "next":
        ok = await s.try_skip_next_async()
    elif action == "prev":
        ok = await s.try_skip_previous_async()
    elif action == "stop":
        ok = await s.try_stop_async()
    else:
        return False, "неизвестное действие"
    return bool(ok), "ok" if ok else "не получилось"


def control(action: str, app_id: str | None = None) -> tuple[bool, str]:
    try:
        return winrt.run(_control(action, app_id))
    except Exception as e:
        return False, str(e)
