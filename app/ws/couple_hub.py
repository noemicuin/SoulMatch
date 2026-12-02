"""In-memory connection hub for the couple (partner-match) chat, keyed by user ID.

Separate from the partner-chat hub so payloads never leak between the two pages."""
from typing import Any

from fastapi import WebSocket


class CoupleHub:
    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = {}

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
        """Send to every live connection of one user; drop dead ones."""
        for ws in list(self._connections.get(user_id, ())):
            try:
                await ws.send_json(payload)
            except Exception:
                self.unregister(user_id, ws)


hub = CoupleHub()
