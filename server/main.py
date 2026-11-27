"""Phone Monitor — ПК-сервер.

Запуск:  python server/main.py
Телефон открывает http://localhost:8765 (проброс по USB через adb reverse).
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

from aiohttp import web, WSMsgType

from server.paths import USER_DIR, RES_DIR

BASE = USER_DIR          # config.json и всё пользовательское — рядом с exe
WEB = USER_DIR / "web"   # отдаём телефону файлы из папки программы
CONFIG = USER_DIR / "config.json"

sys.path.insert(0, str(RES_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from server import apps as apps_mod  # noqa: E402
from server.collectors import audio as audio_mod  # noqa: E402
from server.collectors import batteries as batteries_mod  # noqa: E402
from server.collectors import media as media_mod  # noqa: E402
from server.collectors import notifs as notifs_mod  # noqa: E402
from server.collectors import stats as stats_mod  # noqa: E402


def read_config() -> dict:
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}


CFG = read_config()
PORT = int(CFG.get("port", 8765))
ADB = CFG.get("adb_path") or "adb"

clients: set[web.WebSocketResponse] = set()
STATE: dict = {"stats": None, "media": None, "media_list": [], "notifications": [], "ts": 0}
_LOOP: asyncio.AbstractEventLoop | None = None
REFRESH_ID = 0  # сигнал телефону: перечитать список программ/звук/батареи
THEME_ID = 0    # сигнал телефону: перечитать theme.css / settings.js


# ---------------------------------------------------------------- adb reverse
def adb_reverse_once() -> bool:
    try:
        r = subprocess.run(
            [ADB, "reverse", f"tcp:{PORT}", f"tcp:{PORT}"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return r.returncode == 0
    except Exception:
        return False


async def adb_reverse_loop() -> None:
    ok = await asyncio.to_thread(adb_reverse_once)
    print(f"[adb] reverse {'ok' if ok else 'FAILED'} -> tcp:{PORT}")
    while True:
        await asyncio.sleep(10)
        await asyncio.to_thread(adb_reverse_once)


# ---------------------------------------------------------------- state
def media_payload(items: list[dict]) -> list[dict]:
    """Кладём в каждый трек его собственную обложку."""
    for m in items:
        m["art"] = (f"/api/media/art?key={m.get('art_version', '0')}"
                    if m.get("has_art") else None)
    return items


def build_state() -> dict:
    """Отдаём уже собранные данные — опрос не должен ждать WinRT."""
    return {
        "stats": STATE["stats"], "media": STATE["media"],
        "media_list": STATE["media_list"],
        "notifications": STATE["notifications"], "ts": STATE["ts"] or time.time(),
        "theme": THEME_ID, "refresh": REFRESH_ID,
    }


async def broadcast_once() -> None:
    """Один полный цикл чтения метрик и рассылки на телефон."""
    global REFRESH_ID
    try:
        STATE["stats"] = await asyncio.to_thread(stats_mod.get_stats)
        tracks = await asyncio.to_thread(media_mod.get_media_list)
        STATE["media"] = tracks[0] if tracks else None
        STATE["media_list"] = tracks
        STATE["ts"] = time.time()
        STATE["notifications"] = await asyncio.to_thread(notifs_mod.get_notifications)

        tracks = media_payload(tracks)
        payload = {
            "stats": STATE["stats"],
            "media": tracks[0] if tracks else None,
            "media_list": tracks,
            "notifications": STATE["notifications"],
            "refresh": REFRESH_ID,
            "theme": THEME_ID,
        }
        if clients:
            data = json.dumps(payload, ensure_ascii=False)
            await asyncio.gather(*[ws.send_str(data) for ws in list(clients)], return_exceptions=True)
    except Exception as e:
        print(f"[state] ошибка: {e}", file=sys.stderr)


async def broadcast_loop() -> None:
    while True:
        await broadcast_once()
        await asyncio.sleep(1)


def refresh_now() -> None:
    """Сбросить кэши и немедленно отправить свежие данные на телефон.

    Вызывается из главного потока exe (в том числе после будильника телефона).
    """
    global REFRESH_ID
    REFRESH_ID += 1
    for mod in (apps_mod, notifs_mod, batteries_mod, media_mod):
        cache = getattr(mod, "_ICON_CACHE", None) or getattr(mod, "_art_cache", None)
        if cache is not None and hasattr(cache, "clear"):
            cache.clear()
    notifs_mod._cache_at = 0.0
    batteries_mod._cache = None
    if _LOOP is not None and _LOOP.is_running():
        asyncio.run_coroutine_threadsafe(broadcast_once(), _LOOP)
        print("[refresh] данные отправлены на телефон")


# ---------------------------------------------------------------- handlers
async def api_apply(_req):
    """Применить всё, что поменяли на ПК: программы, разделы, тему, экран.

    Шлём лёгкую метку — телефон сам перечитает /api/apps и theme.css.
    """
    global THEME_ID, REFRESH_ID
    THEME_ID += 1
    REFRESH_ID += 1
    for mod in (apps_mod, notifs_mod, batteries_mod, media_mod):
        cache = getattr(mod, "_ICON_CACHE", None) or getattr(mod, "_art_cache", None)
        if cache is not None and hasattr(cache, "clear"):
            cache.clear()
    if clients:
        data = json.dumps({"theme": THEME_ID, "refresh": REFRESH_ID},
                          ensure_ascii=False)
        await asyncio.gather(*[ws.send_str(data) for ws in list(clients)],
                             return_exceptions=True)
    return web.json_response({"ok": True, "theme": THEME_ID,
                              "refresh": REFRESH_ID},
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def index(_req):
    return web.FileResponse(WEB / "index.html")


async def api_state(_req):
    return web.json_response(build_state(), dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def api_theme_reload(_req):
    """Настройки записали theme.css — просим телефон перечитать тему.

    Не дёргаем коллекторы: кнопка должна отвечать мгновенно.
    """
    global THEME_ID
    THEME_ID += 1
    if clients:
        data = json.dumps({"theme": THEME_ID}, ensure_ascii=False)
        await asyncio.gather(*[ws.send_str(data) for ws in list(clients)],
                             return_exceptions=True)
    return web.json_response({"ok": True, "theme": THEME_ID})


async def api_art(req):
    key = req.query.get("key", "")
    data, mime = await asyncio.to_thread(media_mod.get_art, key)
    if not data:
        return web.Response(status=404)
    return web.Response(body=data, content_type=mime,
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


async def api_media_volume_get(req):
    app_id = req.query.get("app")
    return web.json_response({"value": await asyncio.to_thread(media_mod.get_volume, app_id)})


async def api_media_volume_set(req):
    try:
        body = await req.json()
        value = int(body.get("value", 0))
        app_id = body.get("app") or None
    except Exception:
        value, app_id = 0, None
    ok = await asyncio.to_thread(media_mod.set_volume, value, app_id)
    return web.json_response({"ok": ok, "value": value}, status=200 if ok else 400)


async def api_media_action(req):
    action = req.match_info["action"]
    app_id = req.query.get("app")
    ok, msg = await asyncio.to_thread(media_mod.control, action, app_id)
    return web.json_response({"ok": ok, "msg": msg})


async def api_batteries(_req):
    data = await asyncio.to_thread(batteries_mod.get_batteries)
    return web.json_response({"devices": data},
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def api_audio_sessions(_req):
    data = await asyncio.to_thread(audio_mod.sessions)
    return web.json_response({"apps": data, "current": audio_mod.current_device()},
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def api_audio_devices(_req):
    return web.json_response({"devices": audio_mod.devices()},
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def api_audio_icon(req):
    pid = int(req.match_info["pid"])
    data = await asyncio.to_thread(audio_mod.icon, pid)
    if not data:
        return web.Response(status=404)
    return web.Response(body=data, content_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})


async def api_audio_volume(req):
    try:
        body = await req.json()
        pid = int(body.get("id", 0))
        value = int(body.get("value", 0))
    except Exception:
        pid, value = 0, 0
    ok = await asyncio.to_thread(audio_mod.set_volume, pid, value)
    return web.json_response({"ok": ok}, status=200 if ok else 400)


async def api_audio_device(req):
    try:
        body = await req.json()
        pid = int(body.get("id", 0))
        device_id = str(body.get("device_id", ""))
    except Exception:
        pid, device_id = 0, ""
    ok = await asyncio.to_thread(audio_mod.set_device, pid, device_id)
    app = None
    if ok:
        # сессия переезжает на другой endpoint не мгновенно — перечитываем
        app = await asyncio.to_thread(audio_mod.refreshed_app, pid, device_id)
    return web.json_response(
        {"ok": ok, "device_id": device_id, "app": app},
        status=200 if ok else 400,
    )


async def api_audio_default_device(req):
    try:
        body = await req.json()
        device_id = str(body.get("device_id", ""))
    except Exception:
        device_id = ""
    ok = await asyncio.to_thread(audio_mod.set_default_device, device_id)
    current = await asyncio.to_thread(audio_mod.current_device) if ok else None
    return web.json_response(
        {"ok": ok, "device_id": device_id, "current": current},
        status=200 if ok else 400,
    )


async def api_apps(_req):
    return web.json_response(
        {"apps": apps_mod.list_apps(), "categories": apps_mod.list_categories()},
        dumps=lambda o: json.dumps(o, ensure_ascii=False),
    )


async def api_apps_icon(req):
    app_id = req.match_info["id"]
    data = await asyncio.to_thread(apps_mod.get_icon, app_id)
    if not data:
        return web.Response(status=404)
    return web.Response(body=data, content_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400"})


async def api_apps_launch(req):
    try:
        body = await req.json()
    except Exception:
        body = {}
    ok, msg = await asyncio.to_thread(apps_mod.launch, body.get("id", ""))
    return web.json_response({"ok": ok, "msg": msg}, status=200 if ok else 400,
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def api_apps_add(req):
    try:
        body = await req.json()
    except Exception:
        body = {}
    ok, msg = await asyncio.to_thread(apps_mod.add_app, body)
    return web.json_response({"ok": ok, "msg": msg, "id": msg}, status=200 if ok else 400,
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def api_apps_edit(req):
    app_id = req.match_info["id"]
    try:
        body = await req.json()
    except Exception:
        body = {}
    if req.method == "DELETE":
        ok, msg = await asyncio.to_thread(apps_mod.remove_app, app_id)
    else:
        ok, msg = await asyncio.to_thread(apps_mod.update_app, app_id, body)
    return web.json_response({"ok": ok, "msg": msg}, status=200 if ok else 400,
                             dumps=lambda o: json.dumps(o, ensure_ascii=False))


async def ws_handler(req):
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(req)
    clients.add(ws)
    try:
        # первое сообщение — сразу свежее, с меткой обновления
        payload = build_state()
        payload["refresh"] = REFRESH_ID
        await ws.send_str(json.dumps(payload, ensure_ascii=False))
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        clients.discard(ws)
    return ws


# ---------------------------------------------------------------- app
async def on_startup(app: web.Application):
    app["bg"] = [
        asyncio.create_task(broadcast_loop()),
        asyncio.create_task(adb_reverse_loop()),
    ]
    print(f"\n  Phone Monitor сервер: http://localhost:{PORT}")
    print(f"  Телефон: подключён по USB -> http://localhost:{PORT}\n")


async def on_cleanup(app: web.Application):
    for t in app.get("bg", []):
        t.cancel()


def create_app() -> web.Application:
    app = web.Application()
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    app.router.add_get("/", index)
    app.router.add_get("/api/state", api_state)
    app.router.add_post("/api/theme/reload", api_theme_reload)
    app.router.add_post("/api/apply", api_apply)
    app.router.add_get("/api/media/art", api_art)
    app.router.add_get("/api/media/volume", api_media_volume_get)
    app.router.add_post("/api/media/volume", api_media_volume_set)
    app.router.add_post("/api/media/{action}", api_media_action)
    app.router.add_get("/api/batteries", api_batteries)
    app.router.add_get("/api/audio/sessions", api_audio_sessions)
    app.router.add_get("/api/audio/devices", api_audio_devices)
    app.router.add_get("/api/audio/icon/{pid}", api_audio_icon)
    app.router.add_post("/api/audio/volume", api_audio_volume)
    app.router.add_post("/api/audio/device", api_audio_device)
    app.router.add_post("/api/audio/default-device", api_audio_default_device)
    app.router.add_get("/api/apps", api_apps)
    app.router.add_get("/api/apps/icon/{id}", api_apps_icon)
    app.router.add_post("/api/apps/launch", api_apps_launch)
    app.router.add_post("/api/apps", api_apps_add)
    app.router.add_put("/api/apps/{id}", api_apps_edit)
    app.router.add_delete("/api/apps/{id}", api_apps_edit)
    app.router.add_get("/ws", ws_handler)
    app.router.add_static("/", WEB)
    return app


# Запуск без signal handlers: сервер живёт в потоке внутри exe,
# а главный поток отдан окну настроек.
async def _serve_async() -> None:
    global _LOOP
    _LOOP = asyncio.get_running_loop()
    runner = web.AppRunner(create_app())
    await runner.setup()
    try:
        site = web.TCPSite(runner, host="127.0.0.1", port=PORT)
        await site.start()
    except OSError as e:
        print(f"[http] порт {PORT} занят: {e}", file=sys.stderr)
        await runner.cleanup()
        return
    print(f"[http] http://127.0.0.1:{PORT}")
    await asyncio.Event().wait()


def serve() -> None:
    """Блокирующий запуск сервера (в отдельном потоке основного exe)."""
    asyncio.run(_serve_async())


if __name__ == "__main__":
    serve()
