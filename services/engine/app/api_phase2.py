from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.gamedata import gamedata
from app.phase2.quantify import DiagnosisReport, diagnose_build_gap
from app.phase2.snapshot import (
    CharacterSnapshot,
    CharacterStats,
    SnapshotStore,
    demo_fill_snapshot,
)
from app.schemas import CompareResult, UnifiedBuild
from app.storage import LocalStore

router = APIRouter(prefix="/api/phase2", tags=["phase2"])

local_store = LocalStore()
snapshot_store = SnapshotStore()


def _parse_optional_int(raw: Optional[str]) -> Optional[int]:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"无效的 variant_index: {raw}") from exc


def _resolve_build_and_variant(
    bd_id: Optional[str],
    variant_index: Optional[int],
) -> tuple[UnifiedBuild, int]:
    cleaned_bd = bd_id.strip() if isinstance(bd_id, str) and bd_id.strip() else None
    if cleaned_bd:
        build = local_store.get_build(cleaned_bd)
        if not build:
            raise HTTPException(status_code=404, detail=f"未找到暗黑核 BD: {cleaned_bd}")
    else:
        build = local_store.get_active_build()
        if not build:
            raise HTTPException(
                status_code=404,
                detail="尚未激活任何暗黑核 BD，请先在主界面导入并激活一个构筑。",
            )

    if not build.variants:
        return build, 0

    raw_var = build.active_variant_index if variant_index is None else variant_index
    clamped = max(0, min(int(raw_var), len(build.variants) - 1))
    return build, clamped


class SaveSlotRequest(BaseModel):
    bd_id: Optional[str] = None
    variant_index: Optional[int] = None
    slot_id: Optional[str] = None
    compare_result: CompareResult


class SaveStatsRequest(BaseModel):
    bd_id: Optional[str] = None
    variant_index: Optional[int] = None
    armor: Optional[float] = None
    all_res: Optional[float] = None
    crit_chance: Optional[float] = None
    attack_speed: Optional[float] = None
    cdr: Optional[float] = None
    life: Optional[float] = None
    main_stat: Optional[float] = None
    paragon_points: Optional[int] = None
    glyph_avg_rank: Optional[float] = None


@router.get("/snapshot", response_model=CharacterSnapshot)
def api_get_snapshot(
    bd_id: Optional[str] = Query(default=None),
    variant_index: Optional[str] = Query(default=None),
) -> CharacterSnapshot:
    var_idx = _parse_optional_int(variant_index)
    build, clamped_var = _resolve_build_and_variant(bd_id, var_idx)
    return snapshot_store.get_snapshot(build.bd_id, clamped_var, build=build)


@router.post("/snapshot/slot", response_model=CharacterSnapshot)
def api_save_snapshot_slot(req: SaveSlotRequest) -> CharacterSnapshot:
    build, clamped_var = _resolve_build_and_variant(req.bd_id, req.variant_index)
    target_slot_id = (
        req.slot_id
        or req.compare_result.slot_id
        or req.compare_result.scanned_item.slot_guess
    )
    if not target_slot_id:
        raise HTTPException(status_code=400, detail="缺少有效的 slot_id，无法写入全身快照")

    snapshot_store.save_slot(
        build.bd_id,
        clamped_var,
        str(target_slot_id),
        req.compare_result,
    )
    return snapshot_store.get_snapshot(build.bd_id, clamped_var, build=build)


@router.post("/snapshot/stats", response_model=CharacterSnapshot)
def api_save_snapshot_stats(req: SaveStatsRequest) -> CharacterSnapshot:
    build, clamped_var = _resolve_build_and_variant(req.bd_id, req.variant_index)
    current_stats, _ = snapshot_store.get_stats(build.bd_id, clamped_var)

    updates = {
        field: getattr(req, field)
        for field in (
            "armor",
            "all_res",
            "crit_chance",
            "attack_speed",
            "cdr",
            "life",
            "main_stat",
            "paragon_points",
            "glyph_avg_rank",
        )
        if getattr(req, field) is not None
    }
    try:
        merged = current_stats.model_copy(update=updates)
        validated = CharacterStats.model_validate(merged.model_dump())
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"角色面板参数不合法: {exc}") from exc

    snapshot_store.save_stats(build.bd_id, clamped_var, validated)
    return snapshot_store.get_snapshot(build.bd_id, clamped_var, build=build)


@router.delete("/snapshot/slot/{slot_id}", response_model=CharacterSnapshot)
def api_delete_snapshot_slot(
    slot_id: str,
    bd_id: Optional[str] = Query(default=None),
    variant_index: Optional[str] = Query(default=None),
) -> CharacterSnapshot:
    var_idx = _parse_optional_int(variant_index)
    build, clamped_var = _resolve_build_and_variant(bd_id, var_idx)
    snapshot_store.delete_slot(build.bd_id, clamped_var, slot_id)
    return snapshot_store.get_snapshot(build.bd_id, clamped_var, build=build)


@router.post("/snapshot/demo-fill")
def api_demo_fill_snapshot(
    bd_id: Optional[str] = Query(default=None),
    variant_index: Optional[str] = Query(default=None),
) -> dict:
    var_idx = _parse_optional_int(variant_index)
    build, clamped_var = _resolve_build_and_variant(bd_id, var_idx)
    fill_res = demo_fill_snapshot(
        snapshot_store=snapshot_store,
        build=build,
        variant_index=clamped_var,
        gd=gamedata,
    )
    snapshot: CharacterSnapshot = fill_res["snapshot"]
    diagnosis = diagnose_build_gap(build, clamped_var, snapshot)
    return {
        "status": "ok",
        "filled_count": fill_res["filled_count"],
        "filled_slots": fill_res["filled_slots"],
        "skipped": fill_res["skipped"],
        "snapshot": snapshot.model_dump(),
        "diagnosis": diagnosis.model_dump(),
    }


@router.get("/diagnosis", response_model=DiagnosisReport)
def api_get_diagnosis(
    bd_id: Optional[str] = Query(default=None),
    variant_index: Optional[str] = Query(default=None),
) -> DiagnosisReport:
    var_idx = _parse_optional_int(variant_index)
    build, clamped_var = _resolve_build_and_variant(bd_id, var_idx)
    snapshot = snapshot_store.get_snapshot(build.bd_id, clamped_var, build=build)
    return diagnose_build_gap(build, clamped_var, snapshot)
