"""Один постоянный event loop для WinRT-вызовов (медиа, уведомления)."""
from __future__ import annotations

import asyncio
import concurrent.futures
import threading


class _WinRtLoop:
    def __init__(self) -> None:
        self._loop = asyncio.new_event_loop()
        self._lock = threading.Lock()  # WinRT/COM не любят параллельные вызовы
        self._thread = threading.Thread(target=self._run, daemon=True, name="winrt-loop")
        self._thread.start()

    def _run(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def run(self, coro, timeout: float = 5.0):
        # Рассылка и опрос могут дёрнуть WinRT одновременно — ходим по очереди.
        with self._lock:
            fut = asyncio.run_coroutine_threadsafe(coro, self._loop)
            try:
                return fut.result(timeout=timeout)
            except concurrent.futures.TimeoutError:
                fut.cancel()
                raise


winrt = _WinRtLoop()
