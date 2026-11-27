import asyncio
import json

import aiohttp


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        async with session.ws_connect("http://127.0.0.1:8765/ws", timeout=10) as ws:
            msg = await ws.receive_json(timeout=10)
    print("refresh =", msg.get("refresh"))
    print("theme   =", msg.get("theme"))
    print("stats   =", bool(msg.get("stats")))
    print("media   =", bool(msg.get("media_list")))
    print("keys    =", sorted(json.loads(json.dumps(msg)).keys()))


asyncio.run(main())
