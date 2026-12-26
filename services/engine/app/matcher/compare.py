from __future__ import annotations

from typing import Optional

from rapidfuzz import fuzz, process

from app.gamedata import GameDataStore, normalize_affix_template
from app.matcher.knowledge import ELEMENT_ZH, EquivalenceMatch, knowledge_engine
from app.schemas import (
    CompareResult,
    GearSlotSpec,
    ModCompareResult,
    ScannedItem,
    UnifiedBuild,
)


def enrich_scanned_mods(item: ScannedItem, gd: GameDataStore) -> ScannedItem:
    """Resolve each OCR affix line against the zhCN affix dictionary and knowledge base."""
    norm_choices = list(gd.affix_norm_to_keys.keys())
    for mod in item.mods:
        norm = normalize_affix_template(mod.raw_text)
        mod.normalized_text = norm
        if not norm:
            continue
        if norm in gd.affix_norm_to_keys:
            best_key = gd.affix_norm_to_keys[norm][0]
            mod.matched_key = best_key
            mod.matched_label = gd.affix_by_key.get(best_key, {}).get("tpl", norm)
            mod.match_confidence = 100.0
            continue
        concept = knowledge_engine.resolve_concept(norm)
        if concept:
            mod.matched_label = concept.name_zh
            mod.match_confidence = 98.0
        if norm_choices:
            match = process.extractOne(norm, norm_choices, scorer=fuzz.ratio)
            if match and match[1] >= 84.0:
                best_norm, score, _ = match
                keys = gd.affix_norm_to_keys.get(best_norm, [])
                if keys:
                    best_key = keys[0]
                    mod.matched_key = best_key
                    mod.matched_label = gd.affix_by_key.get(best_key, {}).get("tpl", best_norm)
                    mod.match_confidence = round(float(score), 1)
    return item


def _select_target_slot(
    item: ScannedItem,
    gear: dict[str, GearSlotSpec],
    explicit_slot_id: Optional[str] = None,
    build_elements: Optional[list[str]] = None,
) -> Optional[GearSlotSpec]:
    if explicit_slot_id and explicit_slot_id in gear:
        return gear[explicit_slot_id]

    if item.raw_name:
        for slot in gear.values():
            if slot.name and (slot.name in item.raw_name or item.raw_name in slot.name):
                return slot

    if item.slot_guess:
        if item.slot_guess == "9" and "9" in gear and "10" in gear:
            s9 = _quick_overlap(item, gear["9"], build_elements)
            s10 = _quick_overlap(item, gear["10"], build_elements)
            return gear["9"] if s9 >= s10 else gear["10"]
        if item.slot_guess in gear:
            return gear[item.slot_guess]

    if item.item_type_text:
        for slot in gear.values():
            if item.item_type_text in slot.item_type_label or item.item_type_text in slot.slot_label:
                return slot

    return None


def _quick_overlap(
    item: ScannedItem,
    target: GearSlotSpec,
    build_elements: Optional[list[str]] = None,
) -> float:
    score = 0.0
    for sm in item.mods:
        sn = sm.normalized_text or normalize_affix_template(sm.raw_text)
        for tm in target.mods:
            tn = normalize_affix_template(tm.label_zh)
            if sn and tn and (sn == tn or fuzz.ratio(sn, tn) >= 84):
                score += 1.0
                break
            eq = knowledge_engine.evaluate_equivalence(
                sm.raw_text, tm.label_zh, slot_id=target.slot_id, build_elements=build_elements
            )
            if eq.matched:
                score += eq.weight
                break
    return score


def compare_item_with_build(
    item: ScannedItem,
    build: Optional[UnifiedBuild],
    gd: GameDataStore,
    explicit_slot_id: Optional[str] = None,
    cursor_x: int = 0,
    cursor_y: int = 0,
) -> CompareResult:
    enrich_scanned_mods(item, gd)

    if build is None or not build.variants:
        return CompareResult(
            summary="尚未激活任何暗黑核 BD，请先在主界面导入并激活一个构筑。",
            scanned_item=item,
            cursor_x=cursor_x,
            cursor_y=cursor_y,
            elapsed_ms=item.elapsed_ms,
        )

    var_idx = max(0, min(build.active_variant_index, len(build.variants) - 1))
    variant = build.variants[var_idx]
    build_elements = knowledge_engine.infer_build_elements(build, variant)
    target_slot = _select_target_slot(item, variant.gear, explicit_slot_id, build_elements)

    if target_slot is None:
        return CompareResult(
            bd_id=build.bd_id,
            build_title=build.title,
            variant_index=var_idx,
            variant_name=variant.name,
            build_elements=[ELEMENT_ZH.get(e, e) for e in build_elements],
            summary=f"已识别装备【{item.raw_name or '未知'}】，但未自动匹配到当前 BD 对应部位，请在调试台手动指定部位。",
            scanned_item=item,
            cursor_x=cursor_x,
            cursor_y=cursor_y,
            elapsed_ms=item.elapsed_ms,
        )

    unique_matched: Optional[bool] = None
    if target_slot.rarity in ("unique", "mythic"):
        unique_matched = bool(
            target_slot.name
            and item.raw_name
            and (
                target_slot.name in item.raw_name
                or item.raw_name in target_slot.name
                or fuzz.WRatio(item.raw_name, target_slot.name) >= 75
            )
        )

    target_entries = [(m, normalize_affix_template(m.label_zh)) for m in target_slot.mods]
    used_target_indices: set[int] = set()
    mod_results: list[ModCompareResult] = []
    matched_count = 0
    equiv_count = 0
    effective_matched_weight = 0.0
    ga_hits = 0
    mw_crit_hits = 0

    # Two-pass matching so direct exact hits always claim their target slot before equivalence matches
    pending_scanned: list[tuple[int, object]] = []
    resolved_by_pos: dict[int, ModCompareResult] = {}

    for pos, sm in enumerate(item.mods):
        sn = sm.normalized_text or normalize_affix_template(sm.raw_text)
        best_idx = -1
        best_sim = 0.0
        for idx, (tm, tn) in enumerate(target_entries):
            if idx in used_target_indices:
                continue
            if sm.matched_key and sm.matched_key == tm.key:
                best_idx = idx
                best_sim = 100.0
                break
            if sn and tn:
                if sn == tn:
                    best_idx = idx
                    best_sim = 100.0
                    break
                sim = float(fuzz.ratio(sn, tn))
                if sim > best_sim:
                    best_sim = sim
                    best_idx = idx

        if best_idx >= 0 and best_sim >= 84.0:
            used_target_indices.add(best_idx)
            tm, _ = target_entries[best_idx]
            matched_count += 1
            effective_matched_weight += 1.0
            if sm.is_greater:
                ga_hits += 1
            if sm.mw_crits > 0:
                mw_crit_hits += sm.mw_crits

            if tm.category == "tempered":
                status = "tempered_hit"
            elif tm.category == "transfigured":
                status = "transfigured_hit"
            elif sm.is_greater:
                status = "core_ga"
            else:
                status = "core_hit"

            notes = []
            if sm.is_greater:
                notes.append("太古命中")
            if sm.mw_crits > 0:
                notes.append(f"精造{sm.mw_crits}中")
            if tm.crit_level > 0:
                notes.append(f"BD建议精造{tm.crit_level}中")

            resolved_by_pos[pos] = ModCompareResult(
                raw_text=sm.raw_text,
                status=status,  # type: ignore[arg-type]
                target_label=tm.label_zh,
                is_greater=sm.is_greater,
                mw_crits=sm.mw_crits,
                equiv_weight=1.0,
                note=" · ".join(notes),
            )
        else:
            pending_scanned.append((pos, sm))

    # Pass 2: Slot-aware & BD-element-aware Knowledge Base Equivalence / Subsumption matching
    for pos, sm in pending_scanned:
        best_idx = -1
        best_eq: Optional[EquivalenceMatch] = None
        for idx, (tm, _) in enumerate(target_entries):
            if idx in used_target_indices:
                continue
            eq = knowledge_engine.evaluate_equivalence(
                sm.raw_text,
                tm.label_zh,
                slot_id=target_slot.slot_id,
                build_elements=build_elements,
            )
            if eq.matched and (best_eq is None or eq.weight > best_eq.weight):
                best_eq = eq
                best_idx = idx

        if best_idx >= 0 and best_eq is not None:
            used_target_indices.add(best_idx)
            tm, _ = target_entries[best_idx]
            matched_count += 1
            equiv_count += 1
            effective_matched_weight += best_eq.weight
            if sm.is_greater:
                ga_hits += 1
            if sm.mw_crits > 0:
                mw_crit_hits += sm.mw_crits

            notes = [f"等效({int(round(best_eq.weight * 100))}%)"]
            if sm.is_greater:
                notes.append("太古命中")
            if sm.mw_crits > 0:
                notes.append(f"精造{sm.mw_crits}中")

            resolved_by_pos[pos] = ModCompareResult(
                raw_text=sm.raw_text,
                status="equiv_hit",
                target_label=tm.label_zh,
                is_greater=sm.is_greater,
                mw_crits=sm.mw_crits,
                equiv_weight=best_eq.weight,
                equiv_reason=best_eq.reason_zh,
                note=" · ".join(notes),
            )
        else:
            resolved_by_pos[pos] = ModCompareResult(
                raw_text=sm.raw_text,
                status="extra",
                is_greater=sm.is_greater,
                mw_crits=sm.mw_crits,
                equiv_weight=0.0,
                note="非目标词条",
            )

    mod_results = [resolved_by_pos[i] for i in range(len(item.mods))]
    missing_mods = [
        tm.label_zh
        for idx, (tm, _) in enumerate(target_entries)
        if idx not in used_target_indices
    ]

    target_total = max(1, len(target_entries))
    affix_ratio = min(1.0, effective_matched_weight / target_total)
    ga_bonus = min(15.0, ga_hits * 6.0)
    mw_bonus = min(10.0, mw_crit_hits * 3.5)

    if unique_matched is False:
        raw_score = min(35.0, affix_ratio * 35.0)
    elif unique_matched is True:
        raw_score = min(100.0, 40.0 + affix_ratio * 45.0 + ga_bonus + mw_bonus)
    else:
        raw_score = min(100.0, affix_ratio * 78.0 + ga_bonus + mw_bonus)

    score = round(raw_score, 1)
    if score >= 85:
        grade = "S"
    elif score >= 70:
        grade = "A"
    elif score >= 55:
        grade = "B"
    elif score >= 35:
        grade = "C"
    else:
        grade = "D"

    if unique_matched is False:
        summary = f"目标槽位【{target_slot.slot_label}】需要暗金【{target_slot.name}】，当前装备不匹配。"
    else:
        parts = [f"槽位【{target_slot.slot_label}】命中 {matched_count}/{len(target_entries)} 条目标词条"]
        if equiv_count:
            parts.append(f"含 {equiv_count} 条等效替代")
        if ga_hits:
            parts.append(f"{ga_hits} 条太古命中")
        if mw_crit_hits:
            parts.append(f"精造暴击 {mw_crit_hits} 次")
        summary = "，".join(parts) + "。"

    return CompareResult(
        bd_id=build.bd_id,
        build_title=build.title,
        variant_index=var_idx,
        variant_name=variant.name,
        build_elements=[ELEMENT_ZH.get(e, e) for e in build_elements],
        slot_id=target_slot.slot_id,
        slot_label=target_slot.slot_label,
        target_item_name=target_slot.name or target_slot.item_type_label,
        target_rarity=target_slot.rarity,
        unique_matched=unique_matched,
        score=score,
        grade=grade,  # type: ignore[arg-type]
        matched_count=matched_count,
        equiv_count=equiv_count,
        target_count=len(target_entries),
        ga_hits=ga_hits,
        mw_crit_hits=mw_crit_hits,
        mod_results=mod_results,
        missing_mods=missing_mods,
        summary=summary,
        scanned_item=item,
        cursor_x=cursor_x,
        cursor_y=cursor_y,
        elapsed_ms=item.elapsed_ms,
    )
