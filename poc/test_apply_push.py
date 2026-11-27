"""Проверка: «Сохранить всё» толкает телефону и тему, и программы сразу."""
from __future__ import annotations

import asyncio

import aiohttp


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8765/ws", timeout=10) as ws:
            first = await ws.receive_json(timeout=10)
            async with session.post("http://127.0.0.1:8765/api/apply",
                                    json={}, timeout=aiohttp.ClientTimeout(total=10)) as r:
                ans = await r.json()
            pushed = await ws.receive_json(timeout=10)

    print("ответ API:", ans)
    print("было: theme", first.get("theme"), "refresh", first.get("refresh"))
    print("пуш: theme", pushed.get("theme"), "refresh", pushed.get("refresh"))
    ok = (ans["theme"] > first.get("theme", 0)
          and ans["refresh"] > first.get("refresh", 0)
          and pushed.get("theme") == ans["theme"]
          and pushed.get("refresh") == ans["refresh"])
    print("РЕЗУЛЬТАТ:", "ОК — телефон получил и тему, и программы" if ok else "ПРОВАЛ")
    assert ok


asyncio.run(main())
