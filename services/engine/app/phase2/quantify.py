from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.phase2.snapshot import CharacterSnapshot, CharacterStats
from app.schemas import BuildVariantSpec, CompareResult, GearSlotSpec, UnifiedBuild

GradeType = Literal["S", "A", "B", "C", "D"]

# Canonical equipment display order in Diablo IV
SLOT_ORDER: tuple[str, ...] = (
    "0",   # 头盔
    "1",   # 胸甲
    "2",   # 手套
    "3",   # 裤子
    "4",   # 靴子
    "5",   # 主手武器
    "6",   # 双手钝击
    "7",   # 双手挥砍
    "11",  # 远程武器
    "12",  # 副手 / 法器
    "8",   # 护符
    "9",   # 戒指 1
    "10",  # 戒指 2
)

WEAPON_SLOT_IDS: frozenset[str] = frozenset({"5", "6", "7", "11", "12"})

# Slot importance weights: weapons, amulet, offhand, and gloves outweigh pants/boots
SLOT_BASE_WEIGHT: dict[str, float] = {
    "5": 1.8,   # 主手武器
    "6": 1.8,   # 双手钝击
    "7": 1.8,   # 双手挥砍
    "11": 1.8,  # 远程武器
    "8": 1.5,   # 护符
    "12": 1.4,  # 副手 / 法器
    "2": 1.3,   # 手套
    "9": 1.2,   # 戒指 1
    "10": 1.2,  # 戒指 2
    "0": 1.1,   # 头盔
    "1": 1.1,   # 胸甲
    "3": 0.9,   # 裤子
    "4": 0.9,   # 靴子
}

SOCKET_HINT_KEYWORDS: tuple[str, ...] = (
    "镶孔",
    "宝石",
    "符文",
    "红宝石",
    "蓝宝石",
    "绿宝石",
    "翡翠",
    "黄宝石",
    "紫宝石",
    "钻石",
    "骷髅",
    "触发",
    "仪祭",
    "祈愿",
)


class DiagnosisDimensions(BaseModel):
    mechanics_score: float = 0.0
    breakpoint_score: float = 0.0
    gear_score: float = 0.0
    dps_ratio_pct: float = 0.0


class BreakpointCheck(BaseModel):
    key: str
    label: str
    current: float
    target: float
    unit: str = ""
    passed: bool
    ratio_pct: float
    gap_text: str


class SlotScoreEntry(BaseModel):
    slot_id: str
    slot_label: str
    target_name: str
    target_rarity: str
    is_core: bool
    scanned: bool
    equipped_name: str
    score: float
    grade: GradeType
    weight: float
    gap_impact: float
    missing_mods: list[str] = Field(default_factory=list)
    advice: str = ""


class UpgradePriority(BaseModel):
    rank: int
    slot_id: str
    slot_label: str
    current_score: float
    expected_gain_pct: float
    action_type: str
    title: str
    detail: str


class DiagnosisReport(BaseModel):
    bd_id: str
    variant_index: int = 0
    build_title: str = ""
    variant_name: str = ""
    overall_score: float = 0.0
    overall_grade: GradeType = "D"
    scanned_slot_count: int = 0
    total_slot_count: int = 0
    dimensions: DiagnosisDimensions = Field(default_factory=DiagnosisDimensions)
    breakpoints: list[BreakpointCheck] = Field(default_factory=list)
    dps_breakdown: dict[str, Any] = Field(default_factory=dict)
    slot_scores: list[SlotScoreEntry] = Field(default_factory=list)
    upgrade_priorities: list[UpgradePriority] = Field(default_factory=list)
    stats: CharacterStats = Field(default_factory=CharacterStats)


def score_to_grade(score: float) -> GradeType:
    if score >= 85.0:
        return "S"
    if score >= 70.0:
        return "A"
    if score >= 55.0:
        return "B"
    if score >= 35.0:
        return "C"
    return "D"


def _slot_weight(slot: GearSlotSpec) -> float:
    base = SLOT_BASE_WEIGHT.get(slot.slot_id, 1.0)
    if slot.is_mythic or slot.rarity == "mythic":
        return round(base + 0.4, 2)
    if slot.is_core or slot.rarity == "unique":
        return round(base + 0.3, 2)
    return round(base, 2)


def _ordered_slots(gear: dict[str, GearSlotSpec]) -> list[GearSlotSpec]:
    order_map = {sid: idx for idx, sid in enumerate(SLOT_ORDER)}
    return sorted(
        gear.values(),
        key=lambda s: (order_map.get(s.slot_id, 999), s.slot_id),
    )


def _has_socket_or_rune_evidence(res: CompareResult, slot: GearSlotSpec) -> float:
    """Return 1.0 if tooltip clearly shows socketed gem/rune, 0.55 if scanned item likely cropped sockets."""
    raw_blob = " ".join(res.scanned_item.raw_lines) + " " + res.scanned_item.aspect_text
    for sock in slot.sockets:
        if sock.label_zh and sock.label_zh in raw_blob:
            return 1.0
    if "空镶孔" in raw_blob:
        return 0.25
    if any(kw in raw_blob for kw in SOCKET_HINT_KEYWORDS):
        return 1.0
    # Many tooltip crops stop above sockets; give partial credit when item is scanned
    return 0.55


def _compute_mechanics_score(
    slots_ordered: list[GearSlotSpec],
    scanned_map: dict[str, CompareResult],
) -> float:
    if not slots_ordered:
        return 0.0

    # 1. Core Uniques / Mythics match
    unique_total_w = 0.0
    unique_hit_w = 0.0
    for slot in slots_ordered:
        if slot.is_core or slot.rarity in ("unique", "mythic"):
            w = 1.5 if (slot.is_core or slot.rarity == "mythic") else 1.0
            unique_total_w += w
            res = scanned_map.get(slot.slot_id)
            if res is not None:
                if res.unique_matched is True:
                    unique_hit_w += w * 1.0
                elif res.unique_matched is False:
                    unique_hit_w += w * 0.1
                else:
                    # Fallback if unique_matched wasn't set on a core legendary
                    unique_hit_w += w * (0.85 if res.score >= 55 else 0.45)

    # 2. Legendary / Aspect presence
    leg_total = 0.0
    leg_hit = 0.0
    for slot in slots_ordered:
        if slot.rarity == "legendary":
            leg_total += 1.0
            res = scanned_map.get(slot.slot_id)
            if res is not None:
                aspect_target = (slot.aspect_name or slot.name or "").strip()
                item_blob = f"{res.scanned_item.raw_name} {res.scanned_item.aspect_text}"
                if aspect_target and aspect_target in item_blob:
                    leg_hit += 1.0
                elif res.score >= 55.0:
                    leg_hit += 0.8
                elif res.score >= 35.0:
                    leg_hit += 0.6
                else:
                    leg_hit += 0.4

    # 3. Socket / Rune presence
    sock_total = 0.0
    sock_hit = 0.0
    for slot in slots_ordered:
        if slot.sockets:
            sock_total += 1.0
            res = scanned_map.get(slot.slot_id)
            if res is not None:
                sock_hit += _has_socket_or_rune_evidence(res, slot)

    weighted_sum = 0.0
    active_weights = 0.0
    if unique_total_w > 0:
        weighted_sum += 0.55 * (unique_hit_w / unique_total_w)
        active_weights += 0.55
    if leg_total > 0:
        weighted_sum += 0.30 * (leg_hit / leg_total)
        active_weights += 0.30
    if sock_total > 0:
        weighted_sum += 0.15 * (sock_hit / sock_total)
        active_weights += 0.15

    if active_weights <= 0:
        return 0.0
    return round(min(100.0, max(0.0, (weighted_sum / active_weights) * 100.0)), 1)


def _compute_breakpoints(
    stats: CharacterStats,
    variant: BuildVariantSpec,
) -> tuple[float, list[BreakpointCheck]]:
    bd_paragon_target = variant.paragon_total_points if variant.paragon_total_points > 0 else 250

    specs = [
        ("armor", "护甲上限", float(stats.armor), 1000.0, "", 1.3),
        ("all_res", "全元素抗性", float(stats.all_res), 70.0, "%", 1.3),
        ("crit_chance", "暴击几率", float(stats.crit_chance), 85.0, "%", 1.2),
        ("attack_speed", "攻击速度", float(stats.attack_speed), 40.0, "%", 1.1),
        ("cdr", "冷却缩减", float(stats.cdr), 35.0, "%", 1.2),
        ("life", "最大生命", float(stats.life), 15000.0, "", 1.1),
        ("glyph_avg_rank", "雕文均级", float(stats.glyph_avg_rank), 46.0, "级", 1.4),
        ("paragon_points", "巅峰点数", float(stats.paragon_points), float(bd_paragon_target), "点", 1.4),
    ]

    checks: list[BreakpointCheck] = []
    weighted_score = 0.0
    total_w = 0.0

    for key, label, current, target, unit, weight in specs:
        ratio = min(1.0, max(0.0, current / target)) if target > 0 else 1.0
        passed = current >= target
        ratio_pct = round(ratio * 100.0, 1)
        if passed:
            gap_text = "已达标"
        else:
            diff = target - current
            if unit in ("", "点"):
                diff_str = f"{int(round(diff))}"
            elif unit == "级":
                diff_str = f"{diff:.1f}".rstrip("0").rstrip(".")
            else:
                diff_str = f"{diff:.1f}".rstrip("0").rstrip(".")
            gap_text = f"差 {diff_str}{unit}"

        checks.append(
            BreakpointCheck(
                key=key,
                label=label,
                current=round(current, 1),
                target=round(target, 1),
                unit=unit,
                passed=passed,
                ratio_pct=ratio_pct,
                gap_text=gap_text,
            )
        )
        weighted_score += ratio_pct * weight
        total_w += weight

    bp_score = round(weighted_score / total_w, 1) if total_w > 0 else 0.0
    return bp_score, checks


def _compute_dps_ratio(
    slots_ordered: list[GearSlotSpec],
    scanned_map: dict[str, CompareResult],
    stats: CharacterStats,
    variant: BuildVariantSpec,
) -> tuple[float, dict[str, Any]]:
    """
    Transparent Diablo IV multiplicative DPS estimation:
      DPS_ratio = weapon_ip_factor * main_stat_factor * crit_as_factor * matched_mult_factor
    """
    # 1. Weapon / Item Power factor
    weapon_slots = [s for s in slots_ordered if s.slot_id in WEAPON_SLOT_IDS]
    if weapon_slots:
        w_factors: list[float] = []
        for ws in weapon_slots:
            res = scanned_map.get(ws.slot_id)
            target_ip = max(800, ws.item_power or 800)
            if res is None:
                w_factors.append(0.45)
            else:
                ip = res.scanned_item.item_power or 750
                f = min(1.0, max(0.35, (ip / target_ip) ** 1.4))
                if res.unique_matched is False:
                    f *= 0.65
                w_factors.append(f)
        weapon_ip_factor = sum(w_factors) / len(w_factors)
    else:
        weapon_ip_factor = 1.0

    # 2. Main Stat multiplicative bucket: (1 + MainStat / 1000) vs target 2500
    target_main_stat = 2500.0
    main_stat_factor = min(
        1.0,
        (1.0 + max(0.0, stats.main_stat) / 1000.0) / (1.0 + target_main_stat / 1000.0),
    )

    # 3. Crit / Attack Speed / CDR uptime multiplicative bucket
    crit_mult = 1.0 + (min(100.0, max(0.0, stats.crit_chance)) / 100.0) * 1.5
    target_crit_mult = 1.0 + 0.85 * 1.5  # 2.275
    as_mult = 1.0 + min(100.0, max(0.0, stats.attack_speed)) / 100.0
    target_as_mult = 1.40
    cdr_mult = 1.0 + min(75.0, max(0.0, stats.cdr)) / 200.0
    target_cdr_mult = 1.175
    crit_as_factor = min(
        1.0,
        (crit_mult / target_crit_mult) * (as_mult / target_as_mult) * (cdr_mult / target_cdr_mult),
    )

    # 4. Matched [x] multipliers across gear slots + glyph/paragon scaling
    target_prod = 1.0
    current_prod = 1.0
    for slot in slots_ordered:
        res = scanned_map.get(slot.slot_id)
        if slot.is_mythic or slot.rarity == "mythic":
            t_mult = 1.45
            target_prod *= t_mult
            if res is not None:
                if res.unique_matched is False:
                    current_prod *= 1.05
                else:
                    current_prod *= 1.0 + (t_mult - 1.0) * (0.65 + 0.35 * (res.score / 100.0))
        elif slot.is_core or slot.rarity == "unique":
            t_mult = 1.35
            target_prod *= t_mult
            if res is not None:
                if res.unique_matched is False:
                    current_prod *= 1.05
                else:
                    current_prod *= 1.0 + (t_mult - 1.0) * (0.65 + 0.35 * (res.score / 100.0))
        else:
            t_mult = 1.22
            target_prod *= t_mult
            if res is not None:
                current_prod *= 1.0 + (t_mult - 1.0) * (0.45 + 0.55 * (res.score / 100.0))

    gear_mult_ratio = (current_prod / target_prod) if target_prod > 0 else 1.0

    bd_paragon_target = variant.paragon_total_points if variant.paragon_total_points > 0 else 250
    glyph_ratio = min(1.0, max(0.0, stats.glyph_avg_rank) / 46.0)
    paragon_ratio = min(1.0, max(0.0, stats.paragon_points) / max(1.0, float(bd_paragon_target)))
    paragon_mult_factor = (0.55 + 0.45 * glyph_ratio) * (0.65 + 0.35 * paragon_ratio)

    matched_mult_factor = min(1.0, gear_mult_ratio * paragon_mult_factor)
    raw_dps_ratio = weapon_ip_factor * main_stat_factor * crit_as_factor * matched_mult_factor
    dps_ratio_pct = round(min(100.0, max(0.0, raw_dps_ratio * 100.0)), 1)

    breakdown = {
        "weapon_ip_factor": round(weapon_ip_factor, 3),
        "main_stat_factor": round(main_stat_factor, 3),
        "crit_as_factor": round(crit_as_factor, 3),
        "matched_mult_factor": round(matched_mult_factor, 3),
        "gear_mult_ratio": round(gear_mult_ratio, 3),
        "paragon_mult_factor": round(paragon_mult_factor, 3),
    }
    return dps_ratio_pct, breakdown


def _build_slot_advice(
    slot: GearSlotSpec,
    target_name: str,
    res: CompareResult | None,
    missing_mods: list[str],
) -> str:
    if res is None:
        if slot.is_mythic or slot.rarity == "mythic":
            return f"尚未录入【{slot.slot_label}】；若缺失神话【{target_name}】，优先刷折磨首领或用璀璨火花+符文定向合成。"
        if slot.rarity == "unique":
            return f"尚未录入【{slot.slot_label}】；目标暗金【{target_name}】建议优先刷折磨首领定向掉落，或按 F9 补扫。"
        return f"尚未录入【{slot.slot_label}】；请在游戏中悬停该部位按 F9 扫描以纳入完整诊断。"

    equipped = res.scanned_item.raw_name or "当前装备"
    if res.unique_matched is False:
        if slot.is_mythic or slot.rarity == "mythic":
            return f"当前【{equipped}】非目标神话【{target_name}】，核心机制缺失，优先刷折磨首领或火花合成替换。"
        return f"当前【{equipped}】非目标暗金【{target_name}】，建议定向刷折磨首领获取核心暗金。"

    if res.score >= 85.0:
        return f"已达毕业水准（{res.grade} 级），无需优先投入资源。"

    if res.score < 55.0:
        if slot.rarity == "legendary":
            return f"底材契合度偏低（缺 {len(missing_mods)} 条词条），建议用低语古币赌博【{slot.item_type_label or slot.slot_label}】或刷狂潮宝箱换底材。"
        return f"已装备目标暗金，但太古与关键数值偏低，建议继续刷首领追求高太古底材并重洗精造。"

    if missing_mods and slot.rarity == "legendary":
        return f"底材可用，建议秘术师附魔重洗补齐【{missing_mods[0]}】，再铁匠精造追核心词条 2-3 中。"
    if res.mw_crit_hits < 2:
        return f"核心词条基本齐全，建议铁匠重置精造并冲击核心词条 2-3 中，冲击 S 级。"
    return f"表现良好，微调剩余缺失词条（{missing_mods[0] if missing_mods else '精造暴击'}）即可毕业。"


def _build_upgrade_priorities(
    slot_entries: list[SlotScoreEntry],
    slots_by_id: dict[str, GearSlotSpec],
    scanned_map: dict[str, CompareResult],
    breakpoints: list[BreakpointCheck],
) -> list[UpgradePriority]:
    candidates: list[UpgradePriority] = []

    for entry in slot_entries:
        if entry.score >= 85.0:
            continue
        slot = slots_by_id[entry.slot_id]
        res = scanned_map.get(entry.slot_id)
        is_unique_or_mythic = slot.rarity in ("unique", "mythic") or slot.is_mythic

        if (res is None and is_unique_or_mythic) or (res is not None and res.unique_matched is False):
            bonus = 12.0 if (slot.is_mythic or slot.rarity == "mythic") else 8.0
            gain = round(min(45.0, entry.gap_impact * 1.45 + bonus), 1)
            action_type = "boss_farm"
            if slot.is_mythic or slot.rarity == "mythic":
                title = f"定向获取神话【{entry.target_name}】({entry.slot_label})"
                detail = f"当前缺口影响 {entry.gap_impact}%，优先刷折磨首领/幽暗之城或璀璨火花合成，补齐后可激活核心乘区。"
            else:
                title = f"折磨首领定向刷【{entry.target_name}】({entry.slot_label})"
                detail = f"当前部位机制未闭环（评分 {entry.score}），定向刷首领补齐核心暗金收益最高。"
        elif res is None:
            gain = round(min(24.0, entry.gap_impact * 0.95), 1)
            action_type = "scan"
            title = f"补扫【{entry.slot_label}】确认底材与威能"
            detail = f"【{entry.slot_label}】权重 {entry.weight}，尚未录入快照；按 F9 扫描后可精准定位重洗/赌博目标。"
        elif entry.score < 60.0 and slot.rarity == "legendary":
            gain = round(min(30.0, entry.gap_impact * 1.15 + 2.0), 1)
            action_type = "gamble"
            title = f"低语古币赌博更换【{entry.slot_label}】底材"
            miss_hint = "、".join(entry.missing_mods[:2]) if entry.missing_mods else "核心太古词条"
            detail = f"当前仅 {entry.score} 分，缺失 {miss_hint}；建议低语古币定向赌博【{slot.item_type_label or entry.slot_label}】。"
        elif entry.missing_mods and slot.rarity == "legendary":
            gain = round(min(20.0, entry.gap_impact * 1.0 + 1.5), 1)
            action_type = "enchant"
            title = f"秘术师附魔重洗【{entry.slot_label}】"
            detail = f"优先重洗出【{entry.missing_mods[0]}】，配合回火与精造可稳定提至 A/S 级。"
        else:
            gain = round(min(18.0, entry.gap_impact * 0.95 + 1.0), 1)
            action_type = "masterwork"
            title = f"铁匠精造【{entry.slot_label}】冲击核心词条多中"
            detail = f"当前 {entry.score} 分（{entry.grade} 级），重置精造追核心词条 2-3 中即可进一步放大输出。"

        candidates.append(
            UpgradePriority(
                rank=0,
                slot_id=entry.slot_id,
                slot_label=entry.slot_label,
                current_score=entry.score,
                expected_gain_pct=gain,
                action_type=action_type,
                title=title,
                detail=detail,
            )
        )

    bp_advice_map: dict[str, tuple[str, str, str, float]] = {
        "armor": (
            "breakpoint",
            "补齐 1000 护甲上限（防暴毙）",
            "通过防具护甲词条、违抗/护甲回火或饰品骷髅宝石补满 1000 护甲。",
            28.0,
        ),
        "all_res": (
            "breakpoint",
            "补满 70% 全元素抗性",
            "饰品镶嵌钻石/单抗宝石，或通过巅峰盘抗性节点与熏香快速拉满 70% 全抗。",
            28.0,
        ),
        "glyph_avg_rank": (
            "paragon",
            "冲刺深坑将核心雕文升至 46 级传奇",
            "46 级解锁传奇雕文独立 [x] 增伤乘区与范围扩大，是中后期最高 ROI 稳定提升。",
            26.0,
        ),
        "crit_chance": (
            "breakpoint",
            "堆高暴击几率至 85%+ 阈值",
            "优先在手套、戒指、副手及精造中补充暴击几率，稳住暴击覆盖率。",
            22.0,
        ),
        "cdr": (
            "breakpoint",
            "提升冷却缩减至 35%+ 保障循环",
            "优先在头盔、护符、副手上追求太古冷却缩减并精造命中，消除技能真空期。",
            22.0,
        ),
        "attack_speed": (
            "breakpoint",
            "补充攻击速度达到 40%+ 档位",
            "手套/戒指补攻速词条或吃加速灵药，提高核心技能出手档位。",
            18.0,
        ),
        "life": (
            "breakpoint",
            "提高最大生命值至 15000+ 安全线",
            "防具镶嵌红宝石并保留关键生命上限词条，避免高层深坑被秒杀。",
            18.0,
        ),
        "paragon_points": (
            "paragon",
            "补齐巅峰点数解锁完整传奇节点",
            "继续刷深坑/恶梦地下城提升巅峰等级，并在「巅峰领航」页用预算模式优先点亮雕文孔与传奇节点。",
            20.0,
        ),
    }

    for bp in breakpoints:
        if bp.passed or bp.key not in bp_advice_map:
            continue
        deficit_ratio = max(0.0, (bp.target - bp.current) / bp.target) if bp.target > 0 else 0.0
        if deficit_ratio < 0.03:
            continue
        action_type, title, detail_base, scale = bp_advice_map[bp.key]
        gain = round(min(32.0, deficit_ratio * scale + 3.5), 1)
        candidates.append(
            UpgradePriority(
                rank=0,
                slot_id=f"breakpoint:{bp.key}",
                slot_label=bp.label,
                current_score=bp.ratio_pct,
                expected_gain_pct=gain,
                action_type=action_type,
                title=title,
                detail=f"当前 {bp.current}{bp.unit} / 目标 {bp.target}{bp.unit}（{bp.gap_text}）。{detail_base}",
            )
        )

    candidates.sort(key=lambda c: (-c.expected_gain_pct, c.current_score, c.slot_id))
    ranked: list[UpgradePriority] = []
    for idx, item in enumerate(candidates[:10], start=1):
        ranked.append(item.model_copy(update={"rank": idx}))
    return ranked


def diagnose_build_gap(
    build: UnifiedBuild,
    variant_index: int,
    snapshot: CharacterSnapshot,
) -> DiagnosisReport:
    """
    Four-Dimensional Quantified Gap Diagnosis Engine:
      1. mechanics_score  (30%): Core uniques/mythics, legendary aspects, sockets/runes
      2. breakpoint_score (25%): Armor, All Res, Crit, AS, CDR, Life, Glyph Rank, Paragon Points
      3. gear_score       (30%): Slot-weighted average across all BD gear slots
      4. dps_ratio_pct    (15%): Transparent D4 multiplicative DPS estimation
    """
    if not build.variants:
        return DiagnosisReport(
            bd_id=build.bd_id,
            variant_index=0,
            build_title=build.title,
            variant_name="",
            stats=snapshot.stats,
        )

    clamped_var = max(0, min(variant_index, len(build.variants) - 1))
    variant = build.variants[clamped_var]
    slots_ordered = _ordered_slots(variant.gear)
    slots_by_id = {s.slot_id: s for s in slots_ordered}
    scanned_map = snapshot.slots
    stats = snapshot.stats

    total_slot_count = len(slots_ordered)
    scanned_slot_count = sum(1 for s in slots_ordered if s.slot_id in scanned_map)

    # Dimension 1: Mechanics
    mechanics_score = _compute_mechanics_score(slots_ordered, scanned_map)

    # Dimension 2: Breakpoints
    breakpoint_score, breakpoints = _compute_breakpoints(stats, variant)

    # Dimension 3: Slot-weighted Gear Score & per-slot breakdown
    weights = {s.slot_id: _slot_weight(s) for s in slots_ordered}
    total_weight = sum(weights.values()) or 1.0

    weighted_gear_sum = 0.0
    slot_entries: list[SlotScoreEntry] = []
    for slot in slots_ordered:
        w = weights[slot.slot_id]
        res = scanned_map.get(slot.slot_id)
        scanned = res is not None
        score = round(float(res.score), 1) if res is not None else 0.0
        grade: GradeType = res.grade if res is not None else "D"
        equipped_name = res.scanned_item.raw_name if res is not None else ""
        target_name = slot.name or slot.aspect_name or slot.item_type_label or slot.slot_label
        missing_mods = list(res.missing_mods) if res is not None else [m.label_zh for m in slot.mods]
        gap_impact = round(((100.0 - score) * w) / total_weight, 1)
        weighted_gear_sum += score * w

        slot_entries.append(
            SlotScoreEntry(
                slot_id=slot.slot_id,
                slot_label=slot.slot_label,
                target_name=target_name,
                target_rarity=slot.rarity,
                is_core=bool(slot.is_core or slot.is_mythic or slot.rarity == "mythic"),
                scanned=scanned,
                equipped_name=equipped_name,
                score=score,
                grade=grade,
                weight=w,
                gap_impact=gap_impact,
                missing_mods=missing_mods,
                advice=_build_slot_advice(slot, target_name, res, missing_mods),
            )
        )

    gear_score = round(weighted_gear_sum / total_weight, 1) if slots_ordered else 0.0

    # Dimension 4: Transparent D4 Multiplicative DPS Ratio
    dps_ratio_pct, dps_breakdown = _compute_dps_ratio(
        slots_ordered, scanned_map, stats, variant
    )

    # Overall score & grade
    overall_score = round(
        0.30 * mechanics_score
        + 0.25 * breakpoint_score
        + 0.30 * gear_score
        + 0.15 * dps_ratio_pct,
        1,
    )
    overall_grade = score_to_grade(overall_score)

    upgrade_priorities = _build_upgrade_priorities(
        slot_entries, slots_by_id, scanned_map, breakpoints
    )

    return DiagnosisReport(
        bd_id=build.bd_id,
        variant_index=clamped_var,
        build_title=build.title,
        variant_name=variant.name,
        overall_score=overall_score,
        overall_grade=overall_grade,
        scanned_slot_count=scanned_slot_count,
        total_slot_count=total_slot_count,
        dimensions=DiagnosisDimensions(
            mechanics_score=mechanics_score,
            breakpoint_score=breakpoint_score,
            gear_score=gear_score,
            dps_ratio_pct=dps_ratio_pct,
        ),
        breakpoints=breakpoints,
        dps_breakdown=dps_breakdown,
        slot_scores=slot_entries,
        upgrade_priorities=upgrade_priorities,
        stats=stats,
    )
