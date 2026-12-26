from __future__ import annotations

from collections import deque
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import api_phase3
from app.phase3.paragon_planner import (
    GATE_EDGE_MAP,
    GRID_SIZE,
    ParagonPlanResult,
    ParagonProgressStore,
    build_paragon_plan,
    build_skill_plan,
    diff_paragon_variants,
    parse_node_str,
    rotate_coord,
)
from app.schemas import (
    BuildVariantSpec,
    EquipSkillSpec,
    ParagonBoardSpec,
    ParagonGlyphSpec,
    UnifiedBuild,
)
from app.storage import LocalStore


def _load_real_25i3_or_fallback() -> UnifiedBuild:
    store = LocalStore()
    real = store.get_build("25I3")
    if real is not None:
        return real
    # Minimal synthetic fallback if DB is absent in a clean CI environment
    return UnifiedBuild(
        bd_id="25I3",
        url="https://www.d2core.com/d4/planner?bd=25I3",
        title="测试巫师构筑",
        char_class="Sorcerer",
        char_class_zh="巫师",
        season=16,
        active_variant_index=0,
        variants=[
            BuildVariantSpec(
                index=0,
                name="测试变体A",
                paragon_total_points=5,
                paragon_boards=[
                    ParagonBoardSpec(
                        board_id="Paragon_Sorc_00",
                        board_name="开始",
                        index=0,
                        rotate=0,
                        x=0,
                        y=0,
                        node_count=5,
                        glyphs=[
                            ParagonGlyphSpec(
                                socket_node="11_10_Generic_Socket",
                                glyph_key="ParagonGlyph_010",
                                glyph_name="战术家",
                                rank=100,
                            )
                        ],
                        nodes=[
                            "14_10_StartNodeSorc",
                            "13_10_Generic_Normal_Int",
                            "12_10_Generic_Magic_HPPercent",
                            "11_10_Generic_Socket",
                            "10_10_Generic_Rare_001",
                            "0_10_Generic_Gate",
                        ],
                    )
                ],
                equip_skills=[
                    EquipSkillSpec(key="sorcerer_ball_lightning", name_zh="sorcerer_ball_lightning", rank=15),
                    EquipSkillSpec(key="sorcerer_teleport", name_zh="sorcerer_teleport", rank=1),
                ],
            )
        ],
    )


def _assert_plan_connected(plan: ParagonPlanResult) -> None:
    """Verify every included node in a ParagonPlanResult is connected to StartNode via 4-neighbor + gate edges."""
    node_by_uid: dict[str, tuple[int, int, int, str]] = {}
    coord_to_uid: dict[tuple[int, int, int], str] = {}
    board_by_id = {b.board_id: b for b in plan.boards}
    start_uid: str | None = None

    for b in plan.boards:
        for n in b.nodes:
            if not n.included:
                continue
            node_by_uid[n.id] = (b.board_index, n.rot_row, n.rot_col, n.node_type)
            coord_to_uid[(b.board_index, n.rot_row, n.rot_col)] = n.id
            if n.node_type == "start":
                start_uid = n.id

    assert start_uid is not None, "StartNode must always be included"
    adj: dict[str, set[str]] = {uid: set() for uid in node_by_uid}

    # Intra-board 4-neighbor edges
    for uid, (bi, rr, rc, _) in node_by_uid.items():
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nb = coord_to_uid.get((bi, rr + dr, rc + dc))
            if nb is not None:
                adj[uid].add(nb)
                adj[nb].add(uid)

    # Inter-board gate edges
    for b in plan.boards:
        if not b.parent or b.parent not in board_by_id:
            continue
        p = board_by_id[b.parent]
        dx, dy = b.x - p.x, b.y - p.y
        if (dx, dy) in GATE_EDGE_MAP:
            (pr, pc), (cr, cc) = GATE_EDGE_MAP[(dx, dy)]
            pu = coord_to_uid.get((p.board_index, pr, pc))
            cu = coord_to_uid.get((b.board_index, cr, cc))
            if pu and cu:
                adj[pu].add(cu)
                adj[cu].add(pu)

    visited: set[str] = {start_uid}
    q = deque([start_uid])
    while q:
        cur = q.popleft()
        for nb in adj[cur]:
            if nb not in visited:
                visited.add(nb)
                q.append(nb)

    assert len(visited) == len(node_by_uid), (
        f"Disconnected paragon tree: visited {len(visited)} of {len(node_by_uid)} included nodes"
    )


def test_rotate_coord_21x21_identity_and_geometry():
    # Exact formula checks
    assert rotate_coord(0, 10, 0) == (0, 10)
    assert rotate_coord(0, 10, 1) == (10, 20)
    assert rotate_coord(0, 10, 2) == (20, 10)
    assert rotate_coord(0, 10, 3) == (10, 0)

    # Center invariant
    for k in range(4):
        assert rotate_coord(10, 10, k) == (10, 10)

    # 4 x 90° clockwise steps return every cell on the 21x21 grid back to origin
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            cr, cc = r, c
            for _ in range(4):
                cr, cc = rotate_coord(cr, cc, 1)
            assert (cr, cc) == (r, c)
            # Also direct rotate=4 == rotate=0
            assert rotate_coord(r, c, 4) == (r, c)
            # 2x90° == 180°, 3x90° == 270°
            r1, c1 = rotate_coord(r, c, 1)
            r2, c2 = rotate_coord(r1, c1, 1)
            r3, c3 = rotate_coord(r2, c2, 1)
            assert (r2, c2) == rotate_coord(r, c, 2)
            assert (r3, c3) == rotate_coord(r, c, 3)


def test_parse_node_str_classification():
    assert parse_node_str("14_10_StartNodeSorc")[:4] == (14, 10, "StartNodeSorc", "start")
    assert parse_node_str("0_10_Generic_Gate")[:4] == (0, 10, "Generic_Gate", "gate")
    assert parse_node_str("6_10_Generic_Socket")[:4] == (6, 10, "Generic_Socket", "socket")
    assert parse_node_str("10_6_Sorcerer_Legendary_007")[:4] == (10, 6, "Sorcerer_Legendary_007", "legendary")
    assert parse_node_str("11_12_Generic_Rare_029")[:4] == (11, 12, "Generic_Rare_029", "rare")
    r, c, k, nt, lbl = parse_node_str("10_12_Generic_Magic_HPPercent")
    assert (r, c, k, nt) == (10, 12, "Generic_Magic_HPPercent", "magic")
    assert "最大生命" in lbl
    r, c, k, nt, lbl = parse_node_str("13_10_Generic_Normal_Int")
    assert (r, c, k, nt) == (13, 10, "Generic_Normal_Int", "normal")
    assert "智力" in lbl


def test_real_25i3_gate_alignment_and_full_plan():
    build = _load_real_25i3_or_fallback()
    if len(build.variants) < 6:
        pytest.skip("Real 25I3 build not present in SQLite")

    plan = build_paragon_plan(build, variant_index=5, budget=None)
    assert plan.bd_id == "25I3"
    assert plan.variant_index == 5
    assert plan.is_pruned is False
    assert plan.pruned_points == 0
    assert plan.allocated_points == plan.total_bd_points
    assert len(plan.boards) == 5
    assert len(plan.steps) == 5

    # Every board step has valid CN metadata
    for idx, step in enumerate(plan.steps):
        assert step.step_index == idx + 1
        assert step.board_index == plan.boards[idx].board_index
        assert step.rotate_deg in (0, 90, 180, 270)
        assert step.node_count == plan.boards[idx].allocated_points
        assert step.board_name in step.title

    # Full graph connectivity across rotated gates
    _assert_plan_connected(plan)

    # Included step orders are unique 1..K and monotonic by board
    last_max_order = 0
    for b in plan.boards:
        inc_orders = [n.step_order for n in b.nodes if n.included]
        assert all(o > last_max_order for o in inc_orders)
        assert len(inc_orders) == len(set(inc_orders))
        if inc_orders:
            last_max_order = max(inc_orders)


@pytest.mark.parametrize("budget", [120, 180])
def test_real_25i3_budget_pruning_connectivity_and_priority(budget: int):
    build = _load_real_25i3_or_fallback()
    if len(build.variants) < 6:
        pytest.skip("Real 25I3 build not present in SQLite")

    plan = build_paragon_plan(build, variant_index=5, budget=budget)
    assert plan.allocated_points == budget
    assert plan.budget_points == budget
    assert plan.pruned_points == plan.total_bd_points - budget
    assert plan.is_pruned is True

    # Strictly connected from StartNode
    _assert_plan_connected(plan)

    # Priority verification: sockets & legendaries retained at much higher rate than normal fillers
    all_nodes = [n for b in plan.boards for n in b.nodes]
    sockets_tot = sum(1 for n in all_nodes if n.node_type == "socket")
    sockets_inc = sum(1 for n in all_nodes if n.node_type == "socket" and n.included)
    leg_tot = sum(1 for n in all_nodes if n.node_type == "legendary")
    leg_inc = sum(1 for n in all_nodes if n.node_type == "legendary" and n.included)
    norm_tot = sum(1 for n in all_nodes if n.node_type == "normal")
    norm_inc = sum(1 for n in all_nodes if n.node_type == "normal" and n.included)

    if budget == 180:
        assert sockets_inc == sockets_tot  # All 5/5 sockets preserved
        assert leg_inc == leg_tot          # All 4/4 legendaries preserved
    else:
        assert sockets_inc >= 4            # At least 4/5 sockets preserved at 120 pts
        assert leg_inc >= 3                # At least 3/4 legendaries preserved at 120 pts

    key_ratio = (sockets_inc + leg_inc) / max(1, sockets_tot + leg_tot)
    norm_ratio = norm_inc / max(1, norm_tot)
    assert key_ratio > norm_ratio, f"Expected key node ratio ({key_ratio:.2f}) > normal ratio ({norm_ratio:.2f})"

    # Pruned nodes have step_order == 0, included nodes have step_order > 0
    for n in all_nodes:
        if n.included:
            assert n.step_order > 0
        else:
            assert n.step_order == 0


def test_budget_zero_edge_case():
    build = _load_real_25i3_or_fallback()
    plan = build_paragon_plan(build, variant_index=min(5, len(build.variants) - 1), budget=0)
    assert plan.allocated_points == 0
    included = [n for b in plan.boards for n in b.nodes if n.included]
    assert len(included) == 1
    assert included[0].node_type == "start"


def test_diff_paragon_variants_on_25i3():
    build = _load_real_25i3_or_fallback()
    if len(build.variants) < 9:
        pytest.skip("Real 25I3 build not present in SQLite")

    # V4 -> V5: same boards & rotations, more nodes & glyphs
    d45 = diff_paragon_variants(build, from_var=4, to_var=5)
    assert d45.from_var == 4
    assert d45.to_var == 5
    assert d45.boards_added == []
    assert d45.boards_removed == []
    assert d45.boards_rotated_changed == []
    assert d45.nodes_to_add_count > d45.nodes_to_refund_count > 0
    assert d45.net_point_delta == d45.to_total_points - d45.from_total_points
    assert d45.net_point_delta == d45.nodes_to_add_count - d45.nodes_to_refund_count
    assert "洗点" in d45.summary and "新点" in d45.summary

    # V5 -> V8: rotation changes detected
    d58 = diff_paragon_variants(build, from_var=5, to_var=8)
    assert len(d58.boards_rotated_changed) >= 2
    assert any(bd.status == "rotated" and bd.rotate_changed for bd in d58.board_diffs)
    assert d58.net_point_delta == d58.nodes_to_add_count - d58.nodes_to_refund_count

    # V3 -> V5: board added & board removed detected
    d35 = diff_paragon_variants(build, from_var=3, to_var=5)
    assert len(d35.boards_added) >= 1
    assert len(d35.boards_removed) >= 1

    # Self diff: zero changes
    d55 = diff_paragon_variants(build, from_var=5, to_var=5)
    assert d55.nodes_to_refund_count == 0
    assert d55.nodes_to_add_count == 0
    assert all(bd.status == "unchanged" for bd in d55.board_diffs)


def test_build_skill_plan_zh_resolution_and_fallback():
    build = _load_real_25i3_or_fallback()
    v_idx = 5 if len(build.variants) > 5 else 0
    plan = build_skill_plan(build, variant_index=v_idx)
    assert plan.bd_id == "25I3"
    assert len(plan.skills) >= 2
    by_key = {s.key: s for s in plan.skills}
    assert by_key["sorcerer_ball_lightning"].name_zh == "球状闪电"
    assert by_key["sorcerer_teleport"].name_zh == "传送术"
    if "sorcerer_ice_armor" in by_key:
        assert by_key["sorcerer_ice_armor"].name_zh == "寒冰甲"
    if "sorcerer_flame_shield" in by_key:
        assert by_key["sorcerer_flame_shield"].name_zh == "火盾"
    if "sorcerer_inferno" in by_key:
        assert by_key["sorcerer_inferno"].name_zh == "炼狱烈焰"

    # Graceful fallback for unknown skill key
    custom = UnifiedBuild(
        bd_id="custom1",
        url="https://www.d2core.com/d4/planner?bd=custom1",
        title="Custom",
        char_class="Sorcerer",
        char_class_zh="巫师",
        variants=[
            BuildVariantSpec(
                index=0,
                name="V0",
                equip_skills=[
                    EquipSkillSpec(key="sorcerer_meteor", name_zh="sorcerer_meteor", rank=12, mods=["Cooldown Reduction"]),
                    EquipSkillSpec(key="mystery_unknown_skill", name_zh="mystery_unknown_skill", rank=3, mods=["UnknownMod"]),
                ],
            )
        ],
    )
    sp = build_skill_plan(custom, 0)
    assert sp.total_skill_ranks == 15
    assert sp.skills[0].name_zh == "陨石术"
    assert sp.skills[0].mods_zh == ["冷却缩减"]
    assert sp.skills[1].name_zh == "mystery_unknown_skill"
    assert sp.skills[1].mods_zh == ["UnknownMod"]


def test_paragon_progress_persistence(tmp_path: Path):
    db_file = tmp_path / "progress_test.sqlite3"
    pstore = ParagonProgressStore(db_path=db_file)

    # Initial empty state
    empty = pstore.load_progress("25I3", 5)
    assert empty.completed_boards == []
    assert empty.completed_nodes == []
    assert empty.updated_at == 0

    # Save with duplicates & unsorted board indices
    saved = pstore.save_progress(
        bd_id="25I3",
        variant_index=5,
        completed_boards=[2, 0, 2, 1],
        completed_nodes=["0:14_10_StartNodeSorc", "0:6_10_Generic_Socket", "0:6_10_Generic_Socket"],
    )
    assert saved.completed_boards == [0, 1, 2]
    assert saved.completed_nodes == ["0:14_10_StartNodeSorc", "0:6_10_Generic_Socket"]
    assert saved.updated_at > 0

    # Reload from fresh instance
    reloaded = ParagonProgressStore(db_path=db_file).load_progress("25I3", 5)
    assert reloaded.completed_boards == [0, 1, 2]
    assert reloaded.completed_nodes == ["0:14_10_StartNodeSorc", "0:6_10_Generic_Socket"]

    # Variant isolation
    other_var = pstore.load_progress("25I3", 4)
    assert other_var.completed_boards == []
    assert other_var.completed_nodes == []


def test_phase3_fastapi_router_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "api_phase3_test.sqlite3"
    local_store = LocalStore(db_path=db_file)
    progress_store = ParagonProgressStore(db_path=db_file)

    build = _load_real_25i3_or_fallback()
    target_var = 5 if len(build.variants) > 5 else 0
    build.active_variant_index = target_var
    local_store.save_build(build, set_active=True)

    monkeypatch.setattr(api_phase3, "_store", local_store)
    monkeypatch.setattr(api_phase3, "_progress_store", progress_store)

    test_app = FastAPI()
    test_app.include_router(api_phase3.router)
    client = TestClient(test_app)

    # 1. GET /api/phase3/paragon/plan (explicit + budget)
    budget_arg = 120 if len(build.variants) > 5 else 3
    r_plan = client.get(f"/api/phase3/paragon/plan?bd_id=25I3&variant_index={target_var}&budget={budget_arg}")
    assert r_plan.status_code == 200
    plan_data = r_plan.json()
    assert plan_data["bd_id"] == "25I3"
    assert plan_data["allocated_points"] == budget_arg
    assert len(plan_data["boards"]) >= 1
    assert len(plan_data["steps"]) == len(plan_data["boards"])

    # Active-build default fallback (no bd_id / variant_index)
    r_plan_active = client.get("/api/phase3/paragon/plan")
    assert r_plan_active.status_code == 200
    assert r_plan_active.json()["variant_index"] == target_var

    # 2. GET /api/phase3/paragon/diff
    if len(build.variants) > 5:
        r_diff = client.get("/api/phase3/paragon/diff?bd_id=25I3&from_var=4&to_var=5")
        assert r_diff.status_code == 200
        diff_data = r_diff.json()
        assert diff_data["from_var"] == 4
        assert diff_data["to_var"] == 5
        assert diff_data["nodes_to_add_count"] > 0
        assert diff_data["summary"]

        r_diff_oob = client.get("/api/phase3/paragon/diff?bd_id=25I3&from_var=0&to_var=999")
        assert r_diff_oob.status_code == 400

    # 3. GET /api/phase3/skills/plan
    r_skills = client.get(f"/api/phase3/skills/plan?bd_id=25I3&variant_index={target_var}")
    assert r_skills.status_code == 200
    skills_data = r_skills.json()
    assert skills_data["bd_id"] == "25I3"
    assert any(s["name_zh"] == "球状闪电" for s in skills_data["skills"])

    # 4. GET & POST /api/phase3/paragon/progress
    r_prog0 = client.get(f"/api/phase3/paragon/progress?bd_id=25I3&variant_index={target_var}")
    assert r_prog0.status_code == 200
    assert r_prog0.json()["completed_boards"] == []

    r_post = client.post(
        "/api/phase3/paragon/progress",
        json={
            "completed_boards": [0, 1],
            "completed_nodes": ["0:14_10_StartNodeSorc", "0:6_10_Generic_Socket"],
        },
    )
    assert r_post.status_code == 200
    post_data = r_post.json()
    assert post_data["bd_id"] == "25I3"
    assert post_data["variant_index"] == target_var
    assert post_data["completed_boards"] == [0, 1]

    r_prog1 = client.get(f"/api/phase3/paragon/progress?bd_id=25I3&variant_index={target_var}")
    assert r_prog1.status_code == 200
    assert r_prog1.json()["completed_boards"] == [0, 1]
    assert r_prog1.json()["completed_nodes"] == ["0:14_10_StartNodeSorc", "0:6_10_Generic_Socket"]

    # 5. Unknown BD -> 404
    r_404 = client.get("/api/phase3/paragon/plan?bd_id=DOES_NOT_EXIST")
    assert r_404.status_code == 404
