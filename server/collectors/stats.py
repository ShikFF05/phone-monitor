"""Статы ПК: ЦП, ОЗУ, GPU (через счётчики Windows), сеть. Обновление раз в секунду."""
from __future__ import annotations

import threading
import time

import psutil

try:
    import win32pdh
except Exception:  # pywin32 не установлен — GPU будет без загрузки
    win32pdh = None

_lock = threading.Lock()
_snapshot: dict = {
    "cpu_pct": 0, "cpu_temp": None,
    "ram_pct": 0, "ram_used": 0, "ram_total": 0,
    "gpu_pct": None, "gpu_mem_used": None, "gpu_mem_total": None, "gpu_temp": None,
    "net_down": 0, "net_up": 0, "uptime_sec": 0,
}
_started = False


class _GpuCounters:
    """Загрузка GPU через счётчики производительности Windows (работает на любой карте)."""

    def __init__(self) -> None:
        self.q = None
        self.handles: list = []
        self.mem_q = None
        self.mem_handles: list = []
        self.refreshed = 0.0

    def _close(self) -> None:
        for q in (self.q, self.mem_q):
            if q:
                try:
                    win32pdh.CloseQuery(q)
                except Exception:
                    pass
        self.q = self.mem_q = None
        self.handles, self.mem_handles = [], []

    def _refresh(self) -> None:
        self._close()
        try:
            self.q = win32pdh.OpenQuery()
            _, instances = win32pdh.EnumObjectItems(None, None, "GPU Engine", win32pdh.PERF_DETAIL_WIZARD)
            for name in instances:
                if "engtype_3d" not in name.lower():
                    continue
                try:
                    path = win32pdh.MakeCounterPath((None, "GPU Engine", name, None, -1, "Utilization Percentage"))
                    self.handles.append(win32pdh.AddCounter(self.q, path))
                except Exception:
                    pass
        except Exception:
            self.q = None

        try:
            self.mem_q = win32pdh.OpenQuery()
            _, instances = win32pdh.EnumObjectItems(None, None, "GPU Adapter Memory", win32pdh.PERF_DETAIL_WIZARD)
            for name in instances:
                try:
                    path = win32pdh.MakeCounterPath((None, "GPU Adapter Memory", name, None, -1, "Dedicated Usage"))
                    self.mem_handles.append(win32pdh.AddCounter(self.mem_q, path))
                except Exception:
                    pass
        except Exception:
            self.mem_q = None
        self.refreshed = time.monotonic()

    def read(self) -> dict | None:
        if win32pdh is None:
            return None
        if self.q is None or time.monotonic() - self.refreshed > 15:
            self._refresh()
        if self.q is None and self.mem_q is None:
            return None

        load = None
        try:
            win32pdh.CollectQueryData(self.q)
            total = 0.0
            for h in self.handles:
                try:
                    _, val = win32pdh.GetFormattedCounterValue(h, win32pdh.PDH_FMT_DOUBLE)
                    if val == val:  # отсекаем NaN
                        total += val
                except Exception:
                    pass
            load = max(0.0, min(100.0, total))
        except Exception:
            load = None

        mem_used = None
        try:
            win32pdh.CollectQueryData(self.mem_q)
            vals = []
            for h in self.mem_handles:
                try:
                    _, val = win32pdh.GetFormattedCounterValue(h, win32pdh.PDH_FMT_DOUBLE)
                    if val == val:
                        vals.append(val)
                except Exception:
                    pass
            if vals:
                mem_used = max(vals) / 1048576  # МБ
        except Exception:
            pass

        return {"load": load, "mem_used": mem_used}


def _loop() -> None:
    gpu = _GpuCounters()
    last_net = psutil.net_io_counters()
    last_t = time.monotonic()
    psutil.cpu_percent(interval=None)  # прогрев

    while True:
        try:
            cpu = psutil.cpu_percent(interval=None)
            vm = psutil.virtual_memory()

            now = time.monotonic()
            net = psutil.net_io_counters()
            dt = max(0.001, now - last_t)
            down = max(0.0, (net.bytes_recv - last_net.bytes_recv) / dt)
            up = max(0.0, (net.bytes_sent - last_net.bytes_sent) / dt)
            last_net, last_t = net, now

            g = gpu.read() or {}
            mem_total = None
            try:
                import subprocess
                out = subprocess.run(
                    ["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=3,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ).stdout.strip().splitlines()
                if out:
                    mem_total = float(out[0].strip())
            except Exception:
                pass

            snap = {
                "cpu_pct": round(cpu),
                "cpu_temp": None,
                "ram_pct": round(vm.percent),
                "ram_used": vm.used,
                "ram_total": vm.total,
                "gpu_pct": None if g.get("load") is None else round(g["load"]),
                "gpu_mem_used": None if g.get("mem_used") is None else round(g["mem_used"]),
                "gpu_mem_total": mem_total,
                "gpu_temp": None,
                "net_down": round(down),
                "net_up": round(up),
                "uptime_sec": int(time.time() - psutil.boot_time()),
            }
            with _lock:
                _snapshot.update(snap)
        except Exception:
            pass
        time.sleep(1)


def start() -> None:
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="stats").start()


def get_stats() -> dict:
    start()
    with _lock:
        return dict(_snapshot)
