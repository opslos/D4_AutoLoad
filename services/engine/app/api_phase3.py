from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.phase3.paragon_planner import (
    ParagonDiffResult,
    ParagonPlanResult,
    ParagonProgress,
    ParagonProgressStore,
    SkillPlanResult,
    build_paragon_plan,
    build_skill_plan,
    diff_paragon_variants,
)
from app.schemas import UnifiedBuild
from app.storage import LocalStore

router = APIRouter(prefix="/api/phase3", tags=["phase3"])

_store = LocalStore()
_progress_store = ParagonProgressStore()


class SaveParagonProgressRequest(BaseModel):
    bd_id: Optional[str] = None
    variant_index: Optional[int] = None
    completed_boards: list[int] = Field(default_factory=list)
    completed_nodes: list[str] = Field(default_factory=list)


def _resolve_build_and_variant(
    bd_id: Optional[str],
    variant_index: Optional[int],
) -> tuple[UnifiedBuild, int]:
    if bd_id:
        build = _store.get_build(bd_id)
        if not build:
            raise HTTPException(status_code=404, detail=f"未找到 BD: {bd_id}")
        var_idx = build.active_variant_index if variant_index is None else variant_index
    else:
        build = _store.get_active_build()
        if not build:
            raise HTTPException(status_code=404, detail="当前未激活任何 BD，请先导入暗黑核构筑")
        var_idx = build.active_variant_index if variant_index is None else variant_index

    if build.variants:
        var_idx = max(0, min(var_idx, len(build.variants) - 1))
    else:
        var_idx = 0
    return build, var_idx


@router.get("/paragon/plan", response_model=ParagonPlanResult)
def api_paragon_plan(
    bd_id: Optional[str] = Query(default=None),
    variant_index: Optional[int] = Query(default=None),
    budget: Optional[int] = Query(default=None, ge=0),
) -> ParagonPlanResult:
    build, var_idx = _resolve_build_and_variant(bd_id, variant_index)
    return build_paragon_plan(build, variant_index=var_idx, budget=budget)


@router.get("/paragon/diff", response_model=ParagonDiffResult)
def api_paragon_diff(
    bd_id: Optional[str] = Query(default=None),
    from_var: int = Query(default=0, ge=0),
    to_var: int = Query(default=1, ge=0),
) -> ParagonDiffResult:
    build, _ = _resolve_build_and_variant(bd_id, None)
    if not build.variants:
        raise HTTPException(status_code=400, detail="该 BD 不包含任何变体")
    max_idx = len(build.variants) - 1
    if from_var > max_idx or to_var > max_idx:
        raise HTTPException(
            status_code=400,
            detail=f"变体索引越界：可用范围为 0..{max_idx}",
        )
    return diff_paragon_variants(build, from_var=from_var, to_var=to_var)


@router.get("/skills/plan", response_model=SkillPlanResult)
def api_skills_plan(
    bd_id: Optional[str] = Query(default=None),
    variant_index: Optional[int] = Query(default=None),
) -> SkillPlanResult:
    build, var_idx = _resolve_build_and_variant(bd_id, variant_index)
    return build_skill_plan(build, variant_index=var_idx)


@router.get("/paragon/progress", response_model=ParagonProgress)
def api_get_paragon_progress(
    bd_id: Optional[str] = Query(default=None),
    variant_index: Optional[int] = Query(default=None),
) -> ParagonProgress:
    build, var_idx = _resolve_build_and_variant(bd_id, variant_index)
    return _progress_store.load_progress(build.bd_id, var_idx)


@router.post("/paragon/progress", response_model=ParagonProgress)
def api_save_paragon_progress(req: SaveParagonProgressRequest) -> ParagonProgress:
    build, var_idx = _resolve_build_and_variant(req.bd_id, req.variant_index)
    return _progress_store.save_progress(
        bd_id=build.bd_id,
        variant_index=var_idx,
        completed_boards=req.completed_boards,
        completed_nodes=req.completed_nodes,
    )
