from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import aiosqlite

from backend.schemas.domain import utc_now_iso


class SQLiteStore:
    """Async SQLite persistence for sessions, chat turns, Itineraries, and Blackboard state."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)

    async def init(self) -> None:
        async with aiosqlite.connect(self.db_path) as db:
            await db.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    destination TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    blackboard_json TEXT,
                    latest_itinerary_json TEXT,
                    latest_telemetry_json TEXT
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    metadata_json TEXT,
                    FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
                );
                """
            )
            await db.commit()

    async def create_session(self, title: str = "新旅行规划") -> Dict[str, Any]:
        sid = uuid.uuid4().hex[:12]
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (sid, title, now, now),
            )
            await db.commit()
        return {
            "id": sid,
            "title": title,
            "destination": "",
            "created_at": now,
            "updated_at": now,
        }

    async def list_sessions(self, query: str = "") -> List[Dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if query.strip():
                like = f"%{query.strip()}%"
                cursor = await db.execute(
                    "SELECT id, title, destination, created_at, updated_at FROM sessions "
                    "WHERE title LIKE ? OR destination LIKE ? ORDER BY updated_at DESC",
                    (like, like),
                )
            else:
                cursor = await db.execute(
                    "SELECT id, title, destination, created_at, updated_at FROM sessions ORDER BY updated_at DESC"
                )
            rows = await cursor.fetchall()
        return [dict(r) for r in rows]

    async def get_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,))
            row = await cursor.fetchone()
            if row is None:
                return None
            msg_cur = await db.execute(
                "SELECT id, role, content, created_at, metadata_json FROM messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            )
            msgs = [
                {
                    "id": m["id"],
                    "role": m["role"],
                    "content": m["content"],
                    "created_at": m["created_at"],
                    "metadata": json.loads(m["metadata_json"]) if m["metadata_json"] else None,
                }
                for m in await msg_cur.fetchall()
            ]
        data = dict(row)
        return {
            "id": data["id"],
            "title": data["title"],
            "destination": data["destination"],
            "created_at": data["created_at"],
            "updated_at": data["updated_at"],
            "blackboard": json.loads(data["blackboard_json"]) if data["blackboard_json"] else None,
            "latest_itinerary": json.loads(data["latest_itinerary_json"]) if data["latest_itinerary_json"] else None,
            "latest_telemetry": json.loads(data["latest_telemetry_json"]) if data["latest_telemetry_json"] else None,
            "messages": msgs,
        }

    async def delete_session(self, session_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            cur = await db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            await db.commit()
            return cur.rowcount > 0

    async def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "INSERT INTO messages (session_id, role, content, created_at, metadata_json) VALUES (?, ?, ?, ?, ?)",
                (
                    session_id,
                    role,
                    content,
                    now,
                    json.dumps(metadata, ensure_ascii=False) if metadata else None,
                ),
            )
            await db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id))
            await db.commit()

    async def save_planning_result(
        self,
        session_id: str,
        *,
        title: str,
        destination: str,
        blackboard_dict: Dict[str, Any],
        itinerary_dict: Dict[str, Any],
        telemetry_dict: Dict[str, Any],
    ) -> None:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE sessions SET title = ?, destination = ?, updated_at = ?, "
                "blackboard_json = ?, latest_itinerary_json = ?, latest_telemetry_json = ? WHERE id = ?",
                (
                    title,
                    destination,
                    now,
                    json.dumps(blackboard_dict, ensure_ascii=False),
                    json.dumps(itinerary_dict, ensure_ascii=False),
                    json.dumps(telemetry_dict, ensure_ascii=False),
                    session_id,
                ),
            )
            await db.commit()
