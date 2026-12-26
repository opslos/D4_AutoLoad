from __future__ import annotations

import json
import sqlite3
import time
from typing import Optional

from app.config import DB_PATH
from app.schemas import BuildSummary, UnifiedBuild


class LocalStore:
    def __init__(self, db_path=DB_PATH) -> None:
        self.db_path = db_path
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS builds (
                    bd_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    char_class TEXT NOT NULL,
                    char_class_zh TEXT NOT NULL,
                    season INTEGER DEFAULT 0,
                    owner_nick TEXT DEFAULT '',
                    variant_count INTEGER DEFAULT 0,
                    active_variant_index INTEGER DEFAULT 0,
                    payload_json TEXT NOT NULL,
                    saved_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def save_build(self, build: UnifiedBuild, set_active: bool = True) -> None:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO builds (
                    bd_id, title, char_class, char_class_zh, season,
                    owner_nick, variant_count, active_variant_index, payload_json, saved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(bd_id) DO UPDATE SET
                    title=excluded.title,
                    char_class=excluded.char_class,
                    char_class_zh=excluded.char_class_zh,
                    season=excluded.season,
                    owner_nick=excluded.owner_nick,
                    variant_count=excluded.variant_count,
                    active_variant_index=excluded.active_variant_index,
                    payload_json=excluded.payload_json,
                    saved_at=excluded.saved_at
                """,
                (
                    build.bd_id,
                    build.title,
                    build.char_class,
                    build.char_class_zh,
                    build.season,
                    build.owner_nick,
                    len(build.variants),
                    build.active_variant_index,
                    build.model_dump_json(),
                    now,
                ),
            )
            if set_active:
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES ('active_bd_id', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (build.bd_id,),
                )
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES ('active_variant_index', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (str(build.active_variant_index),),
                )

    def get_active_selection(self) -> tuple[Optional[str], int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT key, value FROM settings WHERE key IN ('active_bd_id', 'active_variant_index')"
            ).fetchall()
            kv = {r["key"]: r["value"] for r in rows}
            bd_id = kv.get("active_bd_id")
            var_idx = int(kv.get("active_variant_index", "0"))
            return bd_id, var_idx

    def set_active_selection(self, bd_id: str, variant_index: int) -> bool:
        build = self.get_build(bd_id)
        if not build:
            return False
        clamped = max(0, min(variant_index, max(0, len(build.variants) - 1)))
        build.active_variant_index = clamped
        self.save_build(build, set_active=True)
        return True

    def get_build(self, bd_id: str) -> Optional[UnifiedBuild]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM builds WHERE bd_id = ?", (bd_id,)
            ).fetchone()
            if not row:
                return None
            return UnifiedBuild.model_validate_json(row["payload_json"])

    def get_active_build(self) -> Optional[UnifiedBuild]:
        bd_id, var_idx = self.get_active_selection()
        if not bd_id:
            return None
        build = self.get_build(bd_id)
        if build:
            build.active_variant_index = max(0, min(var_idx, max(0, len(build.variants) - 1)))
        return build

    def list_builds(self) -> list[BuildSummary]:
        active_bd_id, _ = self.get_active_selection()
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT bd_id, title, char_class, char_class_zh, season,
                       owner_nick, variant_count, active_variant_index
                FROM builds
                ORDER BY saved_at DESC
                """
            ).fetchall()
            return [
                BuildSummary(
                    bd_id=r["bd_id"],
                    title=r["title"],
                    char_class=r["char_class"],
                    char_class_zh=r["char_class_zh"],
                    season=r["season"],
                    owner_nick=r["owner_nick"],
                    variant_count=r["variant_count"],
                    active_variant_index=r["active_variant_index"],
                    is_active=(r["bd_id"] == active_bd_id),
                )
                for r in rows
            ]

    def delete_build(self, bd_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM builds WHERE bd_id = ?", (bd_id,))
            active_bd_id, _ = self.get_active_selection()
            if active_bd_id == bd_id:
                conn.execute("DELETE FROM settings WHERE key IN ('active_bd_id', 'active_variant_index')")
            return cur.rowcount > 0
