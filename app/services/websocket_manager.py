"""WebSocket manager for real-time collaboration on schema editing."""

from __future__ import annotations

import json
import uuid
from typing import Any

import structlog
from fastapi import WebSocket

logger = structlog.get_logger(__name__)


class CollaborationSession:
    """Tracks active participants in a schema editing session."""

    def __init__(self, schema_version_id: uuid.UUID) -> None:
        self.schema_version_id = schema_version_id
        self.connections: dict[str, WebSocket] = {}  # user_id -> ws
        self.cursors: dict[str, dict] = {}  # user_id -> {line, column}
        self.version_vector: int = 0

    async def add(self, user_id: str, ws: WebSocket) -> None:
        self.connections[user_id] = ws
        await self.broadcast({
            "type": "user_joined",
            "user_id": user_id,
            "active_users": list(self.connections.keys()),
        }, exclude=user_id)

    async def remove(self, user_id: str) -> None:
        self.connections.pop(user_id, None)
        self.cursors.pop(user_id, None)
        await self.broadcast({
            "type": "user_left",
            "user_id": user_id,
            "active_users": list(self.connections.keys()),
        })

    async def broadcast(self, message: dict, exclude: str | None = None) -> None:
        payload = json.dumps(message)
        disconnected: list[str] = []
        for uid, ws in self.connections.items():
            if uid == exclude:
                continue
            try:
                await ws.send_text(payload)
            except Exception:
                disconnected.append(uid)
        for uid in disconnected:
            self.connections.pop(uid, None)

    async def handle_cursor_move(self, user_id: str, line: int, column: int) -> None:
        self.cursors[user_id] = {"line": line, "column": column}
        await self.broadcast({
            "type": "cursor_move",
            "user_id": user_id,
            "line": line,
            "column": column,
        }, exclude=user_id)

    async def handle_edit(self, user_id: str, edit: dict) -> None:
        self.version_vector += 1
        await self.broadcast({
            "type": "edit",
            "user_id": user_id,
            "edit": edit,
            "version": self.version_vector,
        }, exclude=user_id)


class WebSocketManager:
    """Global WebSocket manager — maintains per-schema editing sessions."""

    def __init__(self) -> None:
        self._sessions: dict[uuid.UUID, CollaborationSession] = {}

    def get_or_create_session(self, schema_version_id: uuid.UUID) -> CollaborationSession:
        if schema_version_id not in self._sessions:
            self._sessions[schema_version_id] = CollaborationSession(schema_version_id)
        return self._sessions[schema_version_id]

    async def connect(
        self, schema_version_id: uuid.UUID, user_id: str, ws: WebSocket
    ) -> None:
        await ws.accept()
        session = self.get_or_create_session(schema_version_id)
        await session.add(user_id, ws)
        logger.info("ws_connected", schema_id=str(schema_version_id), user=user_id)

    async def disconnect(self, schema_version_id: uuid.UUID, user_id: str) -> None:
        session = self._sessions.get(schema_version_id)
        if session:
            await session.remove(user_id)
            if not session.connections:
                del self._sessions[schema_version_id]
        logger.info("ws_disconnected", schema_id=str(schema_version_id), user=user_id)

    async def handle_message(
        self, schema_version_id: uuid.UUID, user_id: str, data: str
    ) -> None:
        session = self._sessions.get(schema_version_id)
        if not session:
            return

        try:
            msg = json.loads(data)
        except json.JSONDecodeError:
            return

        msg_type = msg.get("type")
        if msg_type == "cursor_move":
            await session.handle_cursor_move(
                user_id, msg.get("line", 0), msg.get("column", 0)
            )
        elif msg_type == "edit":
            await session.handle_edit(user_id, msg.get("edit", {}))
        else:
            logger.debug("ws_unknown_msg_type", msg_type=msg_type)


# Singleton instance
ws_manager = WebSocketManager()
