from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any, Optional

import cv2
from pydantic import BaseModel, Field

from app.config import DB_PATH, REPO_ROOT
from app.gamedata import GameDataStore
from app.matcher.compare import compare_item_with_build
from app.schemas import CompareResult, UnifiedBuild
from app.vision.ocr import ocr_engine
from app.vision.tooltip import parse_tooltip_image

DEMO_FIXTURE_FILES: tuple[str, ...] = (
    "01_gloves.jpg",
    "02_dagger.jpg",
    "03_esu_boots.jpg",
    "04_focus.jpg",
    "05_helm_crop.jpg",
    "06_raiment_chest_crop.jpg",
)


class CharacterStats(BaseModel):
    """Lightweight character panel attributes for Diablo IV breakpoint & DPS diagnosis."""

    armor: float = Field(default=920.0, ge=0.0)
    all_res: float = Field(default=64.0, ge=0.0)
    crit_chance: float = Field(default=72.0, ge=0.0, le=100.0)
    attack_speed: float = Field(default=34.0, ge=0.0, le=200.0)
    cdr: float = Field(default=28.0, ge=0.0, le=90.0)
    life: float = Field(default=13200.0, ge=0.0)
    main_stat: float = Field(default=1850.0, ge=0.0)
    paragon_points: int = Field(default=200, ge=0)
    glyph_avg_rank: float = Field(default=40.0, ge=0.0, le=100.0)


class CharacterSnapshot(BaseModel):
    """Full-body equipped gear snapshot + character panel stats for a (bd_id, variant_index)."""

    bd_id: str
    variant_index: int = 0
    build_title: str = ""
    variant_name: str = ""
    slots: dict[str, CompareResult] = Field(default_factory=dict)
    stats: CharacterStats = Field(default_factory=CharacterStats)
    scanned_slot_count: int = 0
    total_slot_count: int = 0
    updated_at: int = 0


class SnapshotStore:
    """SQLite persistence for per-build/variant gear snapshots and character stats."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS character_snapshots (
                    bd_id TEXT NOT NULL,
                    variant_index INTEGER NOT NULL,
                    slot_id TEXT NOT NULL,
                    compare_result_json TEXT NOT NULL,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (bd_id, variant_index, slot_id)
                );
                CREATE TABLE IF NOT EXISTS character_stats (
                    bd_id TEXT NOT NULL,
                    variant_index INTEGER NOT NULL,
                    armor REAL NOT NULL,
                    all_res REAL NOT NULL,
                    crit_chance REAL NOT NULL,
                    attack_speed REAL NOT NULL,
                    cdr REAL NOT NULL,
                    life REAL NOT NULL,
                    main_stat REAL NOT NULL,
                    paragon_points INTEGER NOT NULL,
                    glyph_avg_rank REAL NOT NULL,
                    updated_at INTEGER NOT NULL,
                    PRIMARY KEY (bd_id, variant_index)
                );
                """
            )

    def save_slot(
        self,
        bd_id: str,
        variant_index: int,
        slot_id: str,
        compare_result: CompareResult,
    ) -> int:
        now = int(time.time())
        normalized = compare_result.model_copy(
            update={
                "bd_id": bd_id,
                "variant_index": variant_index,
                "slot_id": str(slot_id),
            }
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO character_snapshots (
                    bd_id, variant_index, slot_id, compare_result_json, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(bd_id, variant_index, slot_id) DO UPDATE SET
                    compare_result_json=excluded.compare_result_json,
                    updated_at=excluded.updated_at
                """,
                (bd_id, int(variant_index), str(slot_id), normalized.model_dump_json(), now),
            )
        return now

    def delete_slot(self, bd_id: str, variant_index: int, slot_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                """
                DELETE FROM character_snapshots
                WHERE bd_id = ? AND variant_index = ? AND slot_id = ?
                """,
                (bd_id, int(variant_index), str(slot_id)),
            )
            return cur.rowcount > 0

    def clear_slots(self, bd_id: str, variant_index: int) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """
                DELETE FROM character_snapshots
                WHERE bd_id = ? AND variant_index = ?
                """,
                (bd_id, int(variant_index)),
            )
            return cur.rowcount

    def get_slots(self, bd_id: str, variant_index: int) -> tuple[dict[str, CompareResult], int]:
        slots: dict[str, CompareResult] = {}
        latest_ts = 0
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT slot_id, compare_result_json, updated_at
                FROM character_snapshots
                WHERE bd_id = ? AND variant_index = ?
                """,
                (bd_id, int(variant_index)),
            ).fetchall()
            for r in rows:
                try:
                    slots[str(r["slot_id"])] = CompareResult.model_validate_json(
                        r["compare_result_json"]
                    )
                    latest_ts = max(latest_ts, int(r["updated_at"]))
                except Exception:
                    continue
        return slots, latest_ts

    def save_stats(
        self,
        bd_id: str,
        variant_index: int,
        stats: CharacterStats,
    ) -> CharacterStats:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO character_stats (
                    bd_id, variant_index, armor, all_res, crit_chance,
                    attack_speed, cdr, life, main_stat, paragon_points,
                    glyph_avg_rank, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(bd_id, variant_index) DO UPDATE SET
                    armor=excluded.armor,
                    all_res=excluded.all_res,
                    crit_chance=excluded.crit_chance,
                    attack_speed=excluded.attack_speed,
                    cdr=excluded.cdr,
                    life=excluded.life,
                    main_stat=excluded.main_stat,
                    paragon_points=excluded.paragon_points,
                    glyph_avg_rank=excluded.glyph_avg_rank,
                    updated_at=excluded.updated_at
                """,
                (
                    bd_id,
                    int(variant_index),
                    float(stats.armor),
                    float(stats.all_res),
                    float(stats.crit_chance),
                    float(stats.attack_speed),
                    float(stats.cdr),
                    float(stats.life),
                    float(stats.main_stat),
                    int(stats.paragon_points),
                    float(stats.glyph_avg_rank),
                    now,
                ),
            )
        return stats

    def has_stats(self, bd_id: str, variant_index: int) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM character_stats
                WHERE bd_id = ? AND variant_index = ?
                """,
                (bd_id, int(variant_index)),
            ).fetchone()
            return row is not None

    def get_stats(self, bd_id: str, variant_index: int) -> tuple[CharacterStats, int]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT armor, all_res, crit_chance, attack_speed, cdr,
                       life, main_stat, paragon_points, glyph_avg_rank, updated_at
                FROM character_stats
                WHERE bd_id = ? AND variant_index = ?
                """,
                (bd_id, int(variant_index)),
            ).fetchone()
            if not row:
                return CharacterStats(), 0
            return (
                CharacterStats(
                    armor=float(row["armor"]),
                    all_res=float(row["all_res"]),
                    crit_chance=float(row["crit_chance"]),
                    attack_speed=float(row["attack_speed"]),
                    cdr=float(row["cdr"]),
                    life=float(row["life"]),
                    main_stat=float(row["main_stat"]),
                    paragon_points=int(row["paragon_points"]),
                    glyph_avg_rank=float(row["glyph_avg_rank"]),
                ),
                int(row["updated_at"]),
            )

    def get_snapshot(
        self,
        bd_id: str,
        variant_index: int,
        build: Optional[UnifiedBuild] = None,
    ) -> CharacterSnapshot:
        slots, slot_ts = self.get_slots(bd_id, variant_index)
        stats, stats_ts = self.get_stats(bd_id, variant_index)

        build_title = build.title if build else ""
        variant_name = ""
        total_slot_count = len(slots)
        scanned_slot_count = len(slots)

        if build and build.variants:
            clamped = max(0, min(variant_index, len(build.variants) - 1))
            variant = build.variants[clamped]
            variant_name = variant.name
            total_slot_count = len(variant.gear)
            scanned_slot_count = sum(1 for sid in variant.gear if sid in slots)

        return CharacterSnapshot(
            bd_id=bd_id,
            variant_index=variant_index,
            build_title=build_title,
            variant_name=variant_name,
            slots=slots,
            stats=stats,
            scanned_slot_count=scanned_slot_count,
            total_slot_count=total_slot_count,
            updated_at=max(slot_ts, stats_ts),
        )


def demo_fill_snapshot(
    snapshot_store: SnapshotStore,
    build: UnifiedBuild,
    variant_index: int,
    gd: GameDataStore,
    fixtures_dir: Optional[Path] = None,
    unload_after: bool = True,
) -> dict[str, Any]:
    """
    Run real pure-vision tooltip OCR (`parse_tooltip_image`) + `compare_item_with_build`
    on the 6 real 3440x1440 screenshots and persist matched slots into `character_snapshots`.
    """
    fdir = fixtures_dir or (REPO_ROOT / "tests" / "fixtures" / "real_3440x1440")
    clamped_var = (
        max(0, min(variant_index, len(build.variants) - 1))
        if build.variants
        else 0
    )
    variant = build.variants[clamped_var] if build.variants else None
    build_for_var = build.model_copy(update={"active_variant_index": clamped_var})

    filled_slots: list[str] = []
    skipped: list[dict[str, str]] = []

    try:
        for fname in DEMO_FIXTURE_FILES:
            p = fdir / fname
            if not p.exists():
                skipped.append({"file": fname, "reason": "截图文件不存在"})
                continue
            img = cv2.imread(str(p))
            if img is None:
                skipped.append({"file": fname, "reason": "无法解码图片"})
                continue
            try:
                item = parse_tooltip_image(img)
            finally:
                del img

            explicit_slot: Optional[str] = None
            if variant and item.slot_guess and item.slot_guess in variant.gear:
                explicit_slot = item.slot_guess

            result = compare_item_with_build(
                item,
                build_for_var,
                gd,
                explicit_slot_id=explicit_slot,
            )
            target_slot_id = result.slot_id or item.slot_guess
            if not target_slot_id:
                skipped.append(
                    {
                        "file": fname,
                        "reason": f"未能识别装备【{item.raw_name or fname}】对应部位",
                    }
                )
                continue

            snapshot_store.save_slot(build.bd_id, clamped_var, target_slot_id, result)
            filled_slots.append(target_slot_id)

        if not snapshot_store.has_stats(build.bd_id, clamped_var):
            snapshot_store.save_stats(build.bd_id, clamped_var, CharacterStats())
    finally:
        if unload_after:
            try:
                ocr_engine.unload()
            except Exception:
                pass

    snapshot = snapshot_store.get_snapshot(build.bd_id, clamped_var, build=build)
    return {
        "filled_count": len(filled_slots),
        "filled_slots": filled_slots,
        "skipped": skipped,
        "snapshot": snapshot,
    }
