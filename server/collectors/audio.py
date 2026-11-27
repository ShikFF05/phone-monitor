"""Микшер: громкость программ и переключение вывода звука."""
from __future__ import annotations

import sys
import time

import comtypes
from pycaw.api.audiopolicy import IAudioSessionControl2
from pycaw.pycaw import (
    AudioUtilities,
    DEVICE_STATE,
    EDataFlow,
)
from pycaw.utils import AudioSession
import winappaudiorouter as war


def _default_id() -> str | None:
    try:
        return AudioUtilities.GetSpeakers().id
    except Exception:
        return None


def devices() -> list[dict]:
    """Только реально подключённые устройства вывода."""
    out: list[dict] = []
    try:
        for d in AudioUtilities.GetAllDevices(EDataFlow.eRender.value,
                                              DEVICE_STATE.ACTIVE.value):
            out.append({"id": d.id, "name": d.FriendlyName or "Устройство"})
    except Exception as e:
        print(f"[audio] устройства: {e}", file=sys.stderr)
    return out


def _session_rows() -> list[dict]:
    """Сессии со ВСЕХ активных устройств вывода, а не только с дефолтного.

    pycaw.GetAllSessions() смотрит лишь на дефолтный выход — поэтому после
    per-app роутинга программа «пропадала» и ползунок оставался старым.
    """
    rows: list[dict] = []
    comtypes.CoInitialize()
    try:
        for dev in AudioUtilities.GetAllDevices(EDataFlow.eRender.value,
                                                DEVICE_STATE.ACTIVE.value):
            try:
                mgr = dev.AudioSessionManager
                enum = mgr.GetSessionEnumerator()
            except Exception:
                continue
            for i in range(enum.GetCount()):
                try:
                    ctl = enum.GetSession(i)
                    if not ctl:
                        continue
                    ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                    if not ctl2:
                        continue
                    s = AudioSession(ctl2)
                    p = s.Process
                    if not p:
                        continue
                    try:
                        volume = int(round(s.SimpleAudioVolume.GetMasterVolume() * 100))
                    except Exception:
                        volume = None
                    try:
                        muted = bool(s.SimpleAudioVolume.GetMute())
                    except Exception:
                        muted = False
                    rows.append({
                        "pid": int(s.ProcessId or p.pid),
                        "device_id": dev.id,
                        "instance": s.InstanceIdentifier,
                        "name": (s.DisplayName or p.name().rsplit(".", 1)[0]).strip() or p.name(),
                        "process": p.name(),
                        "volume": volume,
                        "muted": muted,
                    })
                except Exception as e:
                    print(f"[audio] сессия {i}: {e}", file=sys.stderr)
    finally:
        comtypes.CoUninitialize()
    return rows


def sessions() -> list[dict]:
    """Программы с их громкостью, иконкой и выбранным устройством."""
    default = _default_id()
    rows = _session_rows()
    picked: dict[int, str | None] = {}
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for row in rows:
        key = (row["device_id"], row["instance"])
        if key in seen:
            continue
        seen.add(key)
        pid = row["pid"]
        if pid not in picked:
            try:
                picked[pid] = war.get_app_output_device(process_id=pid).get(pid, default)
            except Exception:
                picked[pid] = default
        out.append({
            "id": str(pid),
            "name": row["name"],
            "process": row["process"],
            "volume": row["volume"],
            "muted": row["muted"],
            "device_id": picked[pid],
        })

    # Если у PID несколько сессий (старый выход + новый) — берём ту,
    # что реально направлена в выбранное устройство.
    best: dict[int, dict] = {}
    for app in out:
        pid = int(app["id"])
        cur = best.get(pid)
        if cur is None or (app["device_id"] == picked.get(pid)
                           and cur["device_id"] != picked.get(pid)):
            best[pid] = app
    result = list(best.values())
    result.sort(key=lambda x: (x["muted"], x["name"].lower()))
    return result


def refreshed_app(pid: int, device_id: str | None = None,
                  attempts: int = 5, delay: float = 0.25) -> dict | None:
    """Перечитать громкость программы после смены вывода (Windows двигает сессию не сразу)."""
    last: dict | None = None
    for _ in range(attempts):
        time.sleep(delay)
        found = next((a for a in sessions() if a["id"] == str(pid)), None)
        if not found:
            continue
        last = found
        if not device_id or found["device_id"] == device_id:
            return found
    return last


def icon(pid: int) -> bytes | None:
    import psutil
    from server import apps
    try:
        return apps.icon_bytes(psutil.Process(pid).exe())
    except Exception:
        return None


def set_volume(pid: int, value: int) -> bool:
    """Ставим громкость всем сессиям этого PID, на каком бы выходе они ни были."""
    ok = False
    comtypes.CoInitialize()
    try:
        for dev in AudioUtilities.GetAllDevices(EDataFlow.eRender.value,
                                                DEVICE_STATE.ACTIVE.value):
            try:
                mgr = dev.AudioSessionManager
                enum = mgr.GetSessionEnumerator()
            except Exception:
                continue
            for i in range(enum.GetCount()):
                try:
                    ctl = enum.GetSession(i)
                    if not ctl:
                        continue
                    ctl2 = ctl.QueryInterface(IAudioSessionControl2)
                    if not ctl2:
                        continue
                    s = AudioSession(ctl2)
                    if int(s.ProcessId or 0) != pid:
                        continue
                    v = max(0.0, min(1.0, float(value) / 100.0))
                    s.SimpleAudioVolume.SetMasterVolume(v, None)
                    if v > 0 and s.SimpleAudioVolume.GetMute():
                        s.SimpleAudioVolume.SetMute(False, None)
                    ok = True
                except Exception as e:
                    print(f"[audio] громкость {pid}: {e}", file=sys.stderr)
    finally:
        comtypes.CoUninitialize()
    return ok


def set_device(pid: int, device_id: str) -> bool:
    """Направляем звук только этой программы в выбранный выход."""
    if not any(d["id"] == device_id for d in devices()):
        return False
    try:
        war.set_app_output_device(process_id=pid, device=device_id)
        return True
    except Exception as e:
        print(f"[audio] вывод {pid}: {e}", file=sys.stderr)
        return False


def current_device() -> dict | None:
    did = _default_id()
    if not did:
        return None
    for d in devices():
        if d["id"] == did:
            return d
    return {"id": did, "name": "Устройство по умолчанию"}


def set_default_device(device_id: str) -> bool:
    """Меняем ОБЩИЙ вывод звука Windows (не только отдельную программу).

    Готовый метод pycaw — IPolicyConfig::SetDefaultEndpoint для всех ролей.
    """
    if not any(d["id"] == device_id for d in devices()):
        return False
    try:
        from pycaw.constants import ERole

        comtypes.CoInitialize()
        try:
            AudioUtilities.SetDefaultDevice(
                device_id,
                roles=[ERole.eConsole, ERole.eMultimedia, ERole.eCommunications],
            )
        finally:
            comtypes.CoUninitialize()
        print(f"[audio] общий вывод -> {device_id}", file=sys.stderr)
        return True
    except Exception as e:
        print(f"[audio] общий вывод: {e}", file=sys.stderr)
        return False
