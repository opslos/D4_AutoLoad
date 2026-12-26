from __future__ import annotations

from pathlib import Path
from typing import Optional

import cv2
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api_phase2 import router as phase2_router
from app.config import REPO_ROOT
from app.gamedata import gamedata
from app.matcher.compare import compare_item_with_build
from app.matcher.knowledge import ELEMENT_ZH, knowledge_engine
from app.parsers.d2core import import_d2core_build
from app.schemas import BuildSummary, CompareResult, UnifiedBuild
from app.storage import LocalStore
from app.vision.capture import capture_around_cursor, decode_image_bytes
from app.vision.ocr import ocr_engine
from app.vision.tooltip import parse_tooltip_image

app = FastAPI(title="D4-AutoCraft Local Engine", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(phase2_router)
try:
    from app.api_phase3 import router as phase3_router

    app.include_router(phase3_router)
except ImportError:
    pass

store = LocalStore()


class ImportBuildRequest(BaseModel):
    url: str


class SetActiveBuildRequest(BaseModel):
    bd_id: str
    variant_index: int = 0


class SyncGameDataRequest(BaseModel):
    channel: str = "ptr"


@app.get("/api/health")
def health() -> dict:
    active_bd_id, active_var = store.get_active_selection()
    return {
        "status": "ok",
        "active_bd_id": active_bd_id,
        "active_variant_index": active_var,
        "gamedata": gamedata.status(),
        "vision": ocr_engine.status(),
    }


@app.post("/api/gamedata/sync")
async def sync_gamedata(req: SyncGameDataRequest) -> dict:
    try:
        counts = await gamedata.sync_from_d2core(req.channel)
        return {"status": "ok", "channel": req.channel, "counts": counts}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"同步国服词典失败: {exc}") from exc


@app.post("/api/builds/import", response_model=UnifiedBuild)
async def api_import_build(req: ImportBuildRequest) -> UnifiedBuild:
    try:
        build = await import_d2core_build(req.url, gamedata)
        store.save_build(build, set_active=True)
        return build
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"解析暗黑核 BD 失败: {exc}") from exc


@app.get("/api/builds", response_model=list[BuildSummary])
def api_list_builds() -> list[BuildSummary]:
    return store.list_builds()


@app.get("/api/builds/{bd_id}", response_model=UnifiedBuild)
def api_get_build(bd_id: str) -> UnifiedBuild:
    build = store.get_build(bd_id)
    if not build:
        raise HTTPException(status_code=404, detail="未找到该 BD")
    return build


@app.post("/api/builds/active")
def api_set_active_build(req: SetActiveBuildRequest) -> dict:
    ok = store.set_active_selection(req.bd_id, req.variant_index)
    if not ok:
        raise HTTPException(status_code=404, detail="未找到该 BD")
    return {"status": "ok", "bd_id": req.bd_id, "variant_index": req.variant_index}


@app.delete("/api/builds/{bd_id}")
def api_delete_build(bd_id: str) -> dict:
    ok = store.delete_build(bd_id)
    if not ok:
        raise HTTPException(status_code=404, detail="未找到该 BD")
    return {"status": "ok"}


@app.post("/api/scan/hover", response_model=CompareResult)
def api_scan_hover(slot_id: Optional[str] = None) -> CompareResult:
    from app.config import DEBUG_CAPTURE_DIR
    from app.vision.tooltip import locate_tooltip_crop

    cap = capture_around_cursor()
    rel_x = cap.cursor_x - cap.region_left
    rel_y = cap.cursor_y - cap.region_top
    crop = locate_tooltip_crop(cap.image_bgr, cursor_rel_x=rel_x, cursor_rel_y=rel_y)
    # Persist latest hover crop (1 single file overwritten) for easy troubleshooting
    try:
        cv2.imwrite(str(DEBUG_CAPTURE_DIR / "last_hover_crop.png"), crop)
    except Exception:
        pass
    item = parse_tooltip_image(crop)
    del cap.image_bgr, crop
    build = store.get_active_build()
    return compare_item_with_build(
        item,
        build,
        gamedata,
        explicit_slot_id=slot_id,
        cursor_x=cap.cursor_x,
        cursor_y=cap.cursor_y,
    )


@app.post("/api/scan/image", response_model=CompareResult)
async def api_scan_image(
    file: UploadFile = File(...),
    slot_id: Optional[str] = Form(default=None),
) -> CompareResult:
    raw_bytes = await file.read()
    img = decode_image_bytes(raw_bytes)
    if img is None:
        raise HTTPException(status_code=400, detail="无法解码上传的图片")
    item = parse_tooltip_image(img)
    del img
    build = store.get_active_build()
    return compare_item_with_build(item, build, gamedata, explicit_slot_id=slot_id)


@app.post("/api/ocr/unload")
def api_unload_ocr() -> dict:
    released = ocr_engine.unload()
    return {"released": released, "vision": ocr_engine.status()}


@app.get("/api/knowledge")
def api_get_knowledge() -> dict:
    overview = knowledge_engine.get_overview(gamedata)
    build = store.get_active_build()
    active_elements: list[str] = []
    if build and build.variants:
        v = build.variants[max(0, min(build.active_variant_index, len(build.variants) - 1))]
        active_elements = [ELEMENT_ZH.get(e, e) for e in knowledge_engine.infer_build_elements(build, v)]
    overview["active_build_elements"] = active_elements
    return overview


class EquivalenceTestRequest(BaseModel):
    scanned_text: str
    target_text: str
    slot_id: str = "5"


@app.post("/api/knowledge/test")
def api_test_equivalence(req: EquivalenceTestRequest) -> dict:
    build = store.get_active_build()
    b_elems: list[str] = []
    if build and build.variants:
        v = build.variants[max(0, min(build.active_variant_index, len(build.variants) - 1))]
        b_elems = knowledge_engine.infer_build_elements(build, v)
    eq = knowledge_engine.evaluate_equivalence(
        req.scanned_text, req.target_text, slot_id=req.slot_id, build_elements=b_elems
    )
    return {
        "matched": eq.matched,
        "weight": eq.weight,
        "match_type": eq.match_type,
        "reason_zh": eq.reason_zh,
        "rule_id": eq.rule_id,
        "build_elements": [ELEMENT_ZH.get(e, e) for e in b_elems],
    }


@app.get("/api/demo/fixtures")
def api_list_demo_fixtures() -> list[dict]:
    fixtures_dir = REPO_ROOT / "tests" / "fixtures" / "real_3440x1440"
    if not fixtures_dir.exists():
        return []
    labels = {
        "01_gloves.jpg": "实机截图 1 · 傲慢之原始护手 (手套)",
        "02_dagger.jpg": "实机截图 2 · 分裂能量之仪祭反曲刀 (匕首)",
        "03_esu_boots.jpg": "实机截图 3 · 艾苏的传家宝 (神话靴子)",
        "04_focus.jpg": "实机截图 4 · 风暴利角之击 (暗金聚能器)",
    }
    return [
        {"name": p.name, "label": labels.get(p.name, p.name)}
        for p in sorted(fixtures_dir.glob("*.jpg"))
    ]


@app.post("/api/demo/scan/{filename}", response_model=CompareResult)
def api_scan_demo_fixture(filename: str, slot_id: Optional[str] = None) -> CompareResult:
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="非法文件名")
    p = REPO_ROOT / "tests" / "fixtures" / "real_3440x1440" / filename
    if not p.exists():
        raise HTTPException(status_code=404, detail="未找到示例截图")
    img = cv2.imread(str(p))
    if img is None:
        raise HTTPException(status_code=500, detail="无法读取示例截图")
    item = parse_tooltip_image(img)
    del img
    build = store.get_active_build()
    return compare_item_with_build(item, build, gamedata, explicit_slot_id=slot_id)
