"""In-memory connection hub for the bot chat, keyed by real user ID, plus delivery tasks."""
import asyncio
from typing import Any

from fastapi import WebSocket


class BotChatHub:
    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = {}
        self._tasks: set[asyncio.Task] = set()

    def register(self, user_id: int, ws: WebSocket) -> None:
        self._connections.setdefault(user_id, set()).add(ws)

    def unregister(self, user_id: int, ws: WebSocket) -> None:
        conns = self._connections.get(user_id)
        if conns is None:
            return
        conns.discard(ws)
        if not conns:
            del self._connections[user_id]

    def is_connected(self, user_id: int) -> bool:
        return bool(self._connections.get(user_id))

    async def send_to_user(self, user_id: int, payload: dict[str, Any]) -> None:
        for ws in list(self._connections.get(user_id, ())):
            try:
                await ws.send_json(payload)
            except Exception:
                self.unregister(user_id, ws)

    def schedule(self, user_id: int, payload: dict[str, Any], delay_seconds: float) -> asyncio.Task:
        """Deliver ``payload`` to the user after a delay without blocking the caller."""

        async def _run() -> None:
            if delay_seconds > 0:
                await asyncio.sleep(delay_seconds)
            await self.send_to_user(user_id, payload)

        task = asyncio.get_running_loop().create_task(_run())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def drain(self) -> None:
        """Wait for all pending deliveries (used by tests)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)


hub = BotChatHub()
