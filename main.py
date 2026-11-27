"""Phone Monitor — один exe на ПК: трей + сервер + телефон.

В трее: сервер работает постоянно, окно настроек открывается по клику.
На старте: поднимаем сервер, будим телефон, открываем монитор и сразу
посылаем свежие данные (плюс повтор через 5 сек, пока WebView подключится).
"""
from __future__ import annotations

import queue
import subprocess
import sys
import threading
import time
import urllib.request

from server.main import PORT, refresh_now, serve
from server.paths import USER_DIR


def wait_server(timeout: float = 20.0) -> bool:
    """Ждём, пока сервер начнёт отвечать (сторожу нужен живой порт)."""
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{PORT}/api/apps"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def phone_setup() -> None:
    """Горизонтальный экран, лаунчер, adb reverse и сторож — как start.bat."""
    script = USER_DIR / "phone_landscape.ps1"
    if not script.exists():
        print(f"[phone] нет скрипта {script}", file=sys.stderr)
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", str(script)],
            capture_output=True, text=True, timeout=90, creationflags=flags,
        )
        if r.returncode == 0:
            print("[phone] телефон настроен, сторож запущен")
        else:
            print(f"[phone] скрипт вернул {r.returncode}: {(r.stderr or r.stdout).strip()[:400]}",
                  file=sys.stderr)
    except Exception as e:
        print(f"[phone] ошибка настройки: {e}", file=sys.stderr)

    # телефон разбужен — данные летят сразу, и ещё раз, когда WebView подключится
    refresh_now()
    retry = threading.Timer(5.0, refresh_now)
    retry.daemon = True
    retry.start()


def open_settings(actions: queue.Queue, settings_open: threading.Event) -> None:
    if settings_open.is_set():
        return
    settings_open.set()
    try:
        import settings
        settings.main()
    except Exception as e:
        print(f"[settings] ошибка окна: {e}", file=sys.stderr)
        actions.put("fallback")
    finally:
        settings_open.clear()


def main() -> None:
    args = set(sys.argv[1:])
    only_server = "--server-only" in args
    only_settings = "--settings-only" in args

    if not only_settings:
        if only_server:
            serve()
            return
        threading.Thread(target=serve, name="phone-server", daemon=True).start()
        if not wait_server():
            print(f"[http] сервер не поднялся за 20 сек (порт {PORT})", file=sys.stderr)
        # телефон настраиваем в фоне, чтобы трей появился сразу
        threading.Thread(target=phone_setup, name="phone-setup", daemon=True).start()

    if only_settings:
        open_settings(queue.Queue(), threading.Event())
        return

    # трей в отдельном потоке; главный поток раздаёт команды меню
    import tray as tray_mod
    actions: "queue.Queue[str]" = queue.Queue()
    settings_open = threading.Event()
    threading.Thread(target=tray_mod.run_tray,
                     args=(actions, settings_open), name="phone-tray", daemon=True).start()

    while True:
        action = actions.get()
        if action == "settings" or action == "fallback":
            open_settings(actions, settings_open)
        elif action == "refresh":
            threading.Thread(target=phone_setup, name="phone-refresh", daemon=True).start()
        elif action == "exit":
            tray_mod.stop()
            break


if __name__ == "__main__":
    main()
