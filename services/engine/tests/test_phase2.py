from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import api_phase2
from app.main import app
from app.phase2.quantify import diagnose_build_gap
from app.phase2.snapshot import CharacterStats, SnapshotStore
from app.schemas import (
    BuildVariantSpec,
    CompareResult,
    GearSlotSpec,
    ModSpec,
    ScannedItem,
    SocketSpec,
    UnifiedBuild,
)
from app.storage import LocalStore


def _make_sample_build(bd_id: str = "test_sorc_bd") -> UnifiedBuild:
    """Create a realistic Sorcerer build matching the 6 real 3440x1440 screenshots + extra slots."""
    v0_gear = {
        "0": GearSlotSpec(
            slot_id="0",
            slot_label="头盔",
            item_type="Helm",
            item_type_label="头盔",
            rarity="legendary",
            name="奥术结界之符文小帽",
            aspect_name="奥术结界",
            item_power=900,
            mods=[
                ModSpec(key="m_cdr", label_zh="冷却时间缩减", is_greater=True, crit_level=2),
                ModSpec(key="m_int", label_zh="+121 智力"),
                ModSpec(key="m_life", label_zh="+1450 生命上限"),
            ],
            sockets=[SocketSpec(key="s_rune1", label_zh="符文", type="rune")],
        ),
        "1": GearSlotSpec(
            slot_id="1",
            slot_label="胸甲",
            item_type="ChestArmor",
            item_type_label="胸甲",
            rarity="mythic",
            name="无限法衣",
            is_core=True,
            is_mythic=True,
            item_power=900,
            mods=[
                ModSpec(key="m_int", label_zh="+121 智力"),
                ModSpec(key="m_glass", label_zh="+3 至玻璃大炮", is_greater=True, crit_level=2),
            ],
            sockets=[SocketSpec(key="s_gem1", label_zh="宝石", type="gem")],
        ),
        "2": GearSlotSpec(
            slot_id="2",
            slot_label="手套",
            item_type="Gloves",
            item_type_label="手套",
            rarity="legendary",
            name="傲慢之原始护手",
            aspect_name="傲慢",
            item_power=900,
            mods=[
                ModSpec(key="m_as", label_zh="+12% 攻击速度"),
                ModSpec(key="m_crit", label_zh="+10% 暴击几率"),
                ModSpec(key="m_int", label_zh="+121 智力"),
            ],
        ),
        "3": GearSlotSpec(
            slot_id="3",
            slot_label="裤子",
            item_type="Legs",
            item_type_label="裤子",
            rarity="legendary",
            name="橙色护腿",
            aspect_name="雪卫",
            item_power=900,
            mods=[
                ModSpec(key="m_armor", label_zh="+1800 护甲值"),
                ModSpec(key="m_life", label_zh="+1450 生命上限"),
            ],
        ),
        "4": GearSlotSpec(
            slot_id="4",
            slot_label="靴子",
            item_type="Boots",
            item_type_label="靴子",
            rarity="mythic",
            name="艾苏的传家宝",
            is_core=True,
            is_mythic=True,
            item_power=900,
            mods=[
                ModSpec(key="m_ms", label_zh="+18% 移动速度"),
                ModSpec(key="m_cd", label_zh="+45% 暴击伤害"),
            ],
        ),
        "5": GearSlotSpec(
            slot_id="5",
            slot_label="主手武器",
            item_type="Dagger",
            item_type_label="匕首",
            rarity="legendary",
            name="分裂能量之仪祭反曲刀",
            aspect_name="分裂能量",
            item_power=900,
            mods=[
                ModSpec(key="m_int", label_zh="+121 智力"),
                ModSpec(key="m_life", label_zh="+1450 生命上限"),
                ModSpec(key="m_cd", label_zh="+60% 暴击伤害"),
            ],
        ),
        "12": GearSlotSpec(
            slot_id="12",
            slot_label="副手 / 法器",
            item_type="Focus",
            item_type_label="法器",
            rarity="unique",
            name="风暴利角之击",
            is_core=True,
            item_power=900,
            mods=[
                ModSpec(key="m_crit", label_zh="+10% 暴击几率"),
                ModSpec(key="m_cdr", label_zh="冷却时间缩减"),
            ],
        ),
        "8": GearSlotSpec(
            slot_id="8",
            slot_label="护符",
            item_type="Amulet",
            item_type_label="护符",
            rarity="unique",
            name="碎片护符",
            is_core=True,
            item_power=900,
            mods=[
                ModSpec(key="m_cdr", label_zh="冷却时间缩减"),
                ModSpec(key="m_passive", label_zh="+2 至吞噬烈焰"),
            ],
        ),
        "9": GearSlotSpec(
            slot_id="9",
            slot_label="戒指 1",
            item_type="Ring",
            item_type_label="戒指",
            rarity="unique",
            name="塔拉夏的虹彩戒环",
            is_core=True,
            item_power=900,
            mods=[
                ModSpec(key="m_cdr", label_zh="冷却时间缩减"),
                ModSpec(key="m_nonphys", label_zh="非物理伤害"),
            ],
        ),
        "10": GearSlotSpec(
            slot_id="10",
            slot_label="戒指 2",
            item_type="Ring",
            item_type_label="戒指",
            rarity="legendary",
            name="先祖传奇戒指",
            aspect_name="奇才",
            item_power=900,
            mods=[
                ModSpec(key="m_as", label_zh="+12% 攻击速度"),
                ModSpec(key="m_crit", label_zh="+10% 暴击几率"),
            ],
        ),
    }

    return UnifiedBuild(
        bd_id=bd_id,
        url=f"https://www.d2core.com/d4/planner?bd={bd_id}",
        title="S16 闪电球终局测试构筑",
        char_class="Sorcerer",
        char_class_zh="巫师",
        season=16,
        active_variant_index=0,
        variants=[
            BuildVariantSpec(
                index=0,
                name="终局配装",
                gear=v0_gear,
                paragon_total_points=260,
            ),
            BuildVariantSpec(
                index=1,
                name="速刷配装",
                gear={"5": v0_gear["5"], "4": v0_gear["4"]},
                paragon_total_points=220,
            ),
        ],
    )


def _make_compare_result(
    slot_id: str,
    raw_name: str,
    score: float,
    grade: str,
    unique_matched: bool | None = None,
    missing_mods: list[str] | None = None,
    item_power: int = 900,
    mw_crit_hits: int = 1,
    raw_lines: list[str] | None = None,
) -> CompareResult:
    return CompareResult(
        slot_id=slot_id,
        slot_label=slot_id,
        target_item_name=raw_name,
        unique_matched=unique_matched,
        score=score,
        grade=grade,  # type: ignore[arg-type]
        missing_mods=missing_mods or [],
        mw_crit_hits=mw_crit_hits,
        scanned_item=ScannedItem(
            raw_name=raw_name,
            slot_guess=slot_id,
            item_power=item_power,
            raw_lines=raw_lines or [],
        ),
    )


def test_snapshot_store_crud_and_variant_isolation(tmp_path: Path):
    db_file = tmp_path / "phase2_crud.sqlite3"
    sstore = SnapshotStore(db_path=db_file)
    build = _make_sample_build()

    # Empty snapshot returns defaults
    snap0 = sstore.get_snapshot(build.bd_id, 0, build=build)
    assert snap0.scanned_slot_count == 0
    assert snap0.total_slot_count == 10
    assert snap0.stats.armor > 0

    # Save slots to variant 0 and variant 1
    res_weapon = _make_compare_result("5", "分裂能量之仪祭反曲刀", 82.0, "A")
    res_boots = _make_compare_result("4", "艾苏的传家宝", 91.0, "S", unique_matched=True)
    sstore.save_slot(build.bd_id, 0, "5", res_weapon)
    sstore.save_slot(build.bd_id, 0, "4", res_boots)
    sstore.save_slot(build.bd_id, 1, "5", _make_compare_result("5", "速刷武器", 70.0, "A"))

    snap_v0 = sstore.get_snapshot(build.bd_id, 0, build=build)
    snap_v1 = sstore.get_snapshot(build.bd_id, 1, build=build)
    assert snap_v0.scanned_slot_count == 2
    assert set(snap_v0.slots.keys()) == {"5", "4"}
    assert snap_v1.scanned_slot_count == 1
    assert snap_v1.slots["5"].scanned_item.raw_name == "速刷武器"

    # Overwrite slot 5 in variant 0
    sstore.save_slot(build.bd_id, 0, "5", _make_compare_result("5", "完美匕首", 96.0, "S"))
    assert sstore.get_snapshot(build.bd_id, 0, build=build).slots["5"].score == 96.0

    # Save and load CharacterStats
    custom_stats = CharacterStats(
        armor=1050.0,
        all_res=72.0,
        crit_chance=88.5,
        attack_speed=45.0,
        cdr=38.0,
        life=16500.0,
        main_stat=2400.0,
        paragon_points=260,
        glyph_avg_rank=46.0,
    )
    sstore.save_stats(build.bd_id, 0, custom_stats)
    loaded_stats, ts = sstore.get_stats(build.bd_id, 0)
    assert ts > 0
    assert loaded_stats == custom_stats
    # Variant 1 stats stay untouched (defaults)
    v1_stats, v1_ts = sstore.get_stats(build.bd_id, 1)
    assert v1_ts == 0
    assert v1_stats != custom_stats

    # Delete slot
    assert sstore.delete_slot(build.bd_id, 0, "5") is True
    assert sstore.delete_slot(build.bd_id, 0, "5") is False
    snap_after = sstore.get_snapshot(build.bd_id, 0, build=build)
    assert snap_after.scanned_slot_count == 1
    assert "5" not in snap_after.slots


def test_diagnosis_empty_and_partial_and_full_snapshots(tmp_path: Path):
    sstore = SnapshotStore(db_path=tmp_path / "diag.sqlite3")
    build = _make_sample_build()

    # 1. Empty snapshot edge case
    empty_snap = sstore.get_snapshot(build.bd_id, 0, build=build)
    empty_report = diagnose_build_gap(build, 0, empty_snap)
    assert empty_report.scanned_slot_count == 0
    assert empty_report.total_slot_count == 10
    assert empty_report.dimensions.mechanics_score == 0.0
    assert empty_report.dimensions.gear_score == 0.0
    assert 0.0 <= empty_report.dimensions.dps_ratio_pct <= 100.0
    assert len(empty_report.breakpoints) == 8
    assert len(empty_report.slot_scores) == 10
    assert len(empty_report.upgrade_priorities) > 0
    # Upgrade priorities must be strictly sorted descending by expected_gain_pct
    gains = [p.expected_gain_pct for p in empty_report.upgrade_priorities]
    assert gains == sorted(gains, reverse=True)
    assert [p.rank for p in empty_report.upgrade_priorities] == list(
        range(1, len(empty_report.upgrade_priorities) + 1)
    )

    # 2. Partial snapshot: mix of matched unique, wrong unique, low-score legendary, S-grade weapon
    sstore.save_slot(
        build.bd_id,
        0,
        "1",
        _make_compare_result("1", "无限法衣", 88.0, "S", unique_matched=True, raw_lines=["镶孔: 蓝宝石"]),
    )
    sstore.save_slot(
        build.bd_id,
        0,
        "4",
        _make_compare_result("4", "普通鞋子", 25.0, "D", unique_matched=False),
    )
    sstore.save_slot(
        build.bd_id,
        0,
        "2",
        _make_compare_result(
            "2",
            "普通护手",
            42.0,
            "C",
            missing_mods=["+12% 攻击速度", "+10% 暴击几率"],
        ),
    )
    sstore.save_slot(
        build.bd_id,
        0,
        "5",
        _make_compare_result("5", "分裂能量之仪祭反曲刀", 90.0, "S", item_power=900, mw_crit_hits=3),
    )

    partial_snap = sstore.get_snapshot(build.bd_id, 0, build=build)
    partial_report = diagnose_build_gap(build, 0, partial_snap)
    assert partial_report.scanned_slot_count == 4
    assert partial_report.dimensions.mechanics_score > empty_report.dimensions.mechanics_score
    assert partial_report.dimensions.gear_score > empty_report.dimensions.gear_score
    assert partial_report.dimensions.dps_ratio_pct > empty_report.dimensions.dps_ratio_pct
    assert partial_report.overall_score > empty_report.overall_score

    # Verify actionable CN advice types appear
    action_types = {p.action_type for p in partial_report.upgrade_priorities}
    assert "boss_farm" in action_types
    slot2_entry = next(s for s in partial_report.slot_scores if s.slot_id == "2")
    assert "低语古币" in slot2_entry.advice

    # 3. Full graduation snapshot -> Grade S
    for sid, spec in build.variants[0].gear.items():
        sstore.save_slot(
            build.bd_id,
            0,
            sid,
            _make_compare_result(
                sid,
                spec.name,
                92.0,
                "S",
                unique_matched=True if spec.rarity in ("unique", "mythic") else None,
                item_power=900,
                mw_crit_hits=3,
                raw_lines=["符文", "宝石"],
            ),
        )
    sstore.save_stats(
        build.bd_id,
        0,
        CharacterStats(
            armor=1050.0,
            all_res=75.0,
            crit_chance=90.0,
            attack_speed=48.0,
            cdr=40.0,
            life=18000.0,
            main_stat=2600.0,
            paragon_points=260,
            glyph_avg_rank=50.0,
        ),
    )
    full_snap = sstore.get_snapshot(build.bd_id, 0, build=build)
    full_report = diagnose_build_gap(build, 0, full_snap)
    assert full_report.dimensions.breakpoint_score == 100.0
    assert all(bp.passed for bp in full_report.breakpoints)
    assert full_report.dimensions.mechanics_score >= 95.0
    assert full_report.dimensions.gear_score >= 90.0
    assert full_report.dimensions.dps_ratio_pct >= 90.0
    assert full_report.overall_score >= 90.0
    assert full_report.overall_grade == "S"


def test_weapon_outweighs_boots_in_gear_score(tmp_path: Path):
    build = _make_sample_build()
    s1 = SnapshotStore(db_path=tmp_path / "w1.sqlite3")
    s2 = SnapshotStore(db_path=tmp_path / "w2.sqlite3")

    # Give weapon (slot 5) 100 pts in s1, vs pants (slot 3) 100 pts in s2
    s1.save_slot(build.bd_id, 0, "5", _make_compare_result("5", "主手匕首", 100.0, "S"))
    s2.save_slot(build.bd_id, 0, "3", _make_compare_result("3", "裤子", 100.0, "S"))

    r1 = diagnose_build_gap(build, 0, s1.get_snapshot(build.bd_id, 0, build=build))
    r2 = diagnose_build_gap(build, 0, s2.get_snapshot(build.bd_id, 0, build=build))
    assert r1.dimensions.gear_score > r2.dimensions.gear_score


def test_empty_variants_build_does_not_crash():
    empty_bd = UnifiedBuild(
        bd_id="empty_bd",
        url="https://www.d2core.com/d4/planner?bd=empty_bd",
        title="空构筑",
        char_class="Sorcerer",
        char_class_zh="巫师",
        variants=[],
    )
    from app.phase2.snapshot import CharacterSnapshot

    report = diagnose_build_gap(empty_bd, 0, CharacterSnapshot(bd_id="empty_bd"))
    assert report.overall_score == 0.0
    assert report.total_slot_count == 0


def test_phase2_fastapi_endpoints_and_demo_fill(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "api_phase2.sqlite3"
    temp_local = LocalStore(db_path=db_file)
    temp_snap = SnapshotStore(db_path=db_file)

    monkeypatch.setattr(api_phase2, "local_store", temp_local)
    monkeypatch.setattr(api_phase2, "snapshot_store", temp_snap)

    client = TestClient(app)

    # 1. No active build -> 404
    r404 = client.get("/api/phase2/snapshot")
    assert r404.status_code == 404

    # 2. Save active build
    build = _make_sample_build("api_bd_1")
    temp_local.save_build(build, set_active=True)

    # 3. GET snapshot (including empty query strings)
    r_snap = client.get("/api/phase2/snapshot?bd_id=&variant_index=")
    assert r_snap.status_code == 200
    snap_data = r_snap.json()
    assert snap_data["bd_id"] == "api_bd_1"
    assert snap_data["scanned_slot_count"] == 0
    assert snap_data["total_slot_count"] == 10

    # 4. POST /snapshot/slot
    slot_payload = {
        "bd_id": "api_bd_1",
        "variant_index": 0,
        "slot_id": "5",
        "compare_result": _make_compare_result("5", "分裂能量之仪祭反曲刀", 86.5, "S").model_dump(),
    }
    r_save = client.post("/api/phase2/snapshot/slot", json=slot_payload)
    assert r_save.status_code == 200
    assert r_save.json()["scanned_slot_count"] == 1
    assert "5" in r_save.json()["slots"]

    # 5. POST /snapshot/stats (partial + full)
    r_stats = client.post(
        "/api/phase2/snapshot/stats",
        json={
            "bd_id": "api_bd_1",
            "variant_index": 0,
            "armor": 1020,
            "all_res": 70,
            "crit_chance": 86,
            "attack_speed": 42,
            "cdr": 36,
            "life": 15500,
            "main_stat": 2200,
            "paragon_points": 240,
            "glyph_avg_rank": 46,
        },
    )
    assert r_stats.status_code == 200
    assert r_stats.json()["stats"]["armor"] == 1020.0
    assert r_stats.json()["stats"]["glyph_avg_rank"] == 46.0

    # 6. GET /diagnosis -> verify all required JSON fields
    r_diag = client.get("/api/phase2/diagnosis?bd_id=api_bd_1&variant_index=0")
    assert r_diag.status_code == 200
    diag = r_diag.json()
    for key in (
        "overall_score",
        "overall_grade",
        "scanned_slot_count",
        "total_slot_count",
        "dimensions",
        "breakpoints",
        "slot_scores",
        "upgrade_priorities",
    ):
        assert key in diag, f"missing field {key}"
    for dim_key in ("mechanics_score", "breakpoint_score", "gear_score", "dps_ratio_pct"):
        assert dim_key in diag["dimensions"], f"missing dimension {dim_key}"
    assert diag["scanned_slot_count"] == 1
    assert diag["total_slot_count"] == 10
    assert len(diag["breakpoints"]) == 8
    assert len(diag["slot_scores"]) == 10
    first_slot = diag["slot_scores"][0]
    for s_key in (
        "slot_id",
        "slot_label",
        "target_name",
        "target_rarity",
        "is_core",
        "scanned",
        "equipped_name",
        "score",
        "grade",
        "weight",
        "gap_impact",
        "missing_mods",
        "advice",
    ):
        assert s_key in first_slot
    first_prio = diag["upgrade_priorities"][0]
    for p_key in (
        "rank",
        "slot_id",
        "slot_label",
        "current_score",
        "expected_gain_pct",
        "action_type",
        "title",
        "detail",
    ):
        assert p_key in first_prio

    # 7. DELETE /snapshot/slot/{slot_id}
    r_del = client.delete("/api/phase2/snapshot/slot/5?bd_id=api_bd_1&variant_index=0")
    assert r_del.status_code == 200
    assert r_del.json()["scanned_slot_count"] == 0

    # 8. POST /snapshot/demo-fill using the 6 real screenshots
    fixtures_dir = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "real_3440x1440"
    if fixtures_dir.exists():
        r_demo = client.post("/api/phase2/snapshot/demo-fill?bd_id=api_bd_1&variant_index=0")
        assert r_demo.status_code == 200
        demo_body = r_demo.json()
        assert demo_body["status"] == "ok"
        assert demo_body["filled_count"] == 6
        assert set(demo_body["filled_slots"]) == {"0", "1", "2", "4", "5", "12"}
        assert demo_body["snapshot"]["scanned_slot_count"] == 6
        assert demo_body["diagnosis"]["scanned_slot_count"] == 6
        assert demo_body["diagnosis"]["overall_score"] > 50.0
