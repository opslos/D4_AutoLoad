from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from app.config import GAMEDATA_DIR
from app.gamedata import GameDataStore, normalize_affix_template
from app.schemas import BuildVariantSpec, UnifiedBuild

ELEMENT_ZH = {
    "fire": "火焰",
    "lightning": "闪电",
    "cold": "冰霜",
    "poison": "毒素",
    "shadow": "暗影",
    "physical": "物理",
    "holy": "神圣",
    "all": "全系",
}


@dataclass
class ConceptInfo:
    id: str
    name_zh: str
    category: str
    element: str
    bucket: str
    aliases: list[str]


@dataclass
class EquivalenceMatch:
    matched: bool
    weight: float = 0.0
    match_type: str = "none"  # synonym | subsumes | element_slot_equiv | slot_equiv | pattern_subsumes | skill_subsumes
    reason_zh: str = ""
    rule_id: str = ""


class AffixKnowledgeEngine:
    """
    Data-driven Diablo IV CN affix taxonomy, alias resolver, BD element inferrer,
    and slot-aware equivalence / subsumption engine.
    """

    def __init__(self, knowledge_path: Optional[Path] = None) -> None:
        self.path = knowledge_path or (GAMEDATA_DIR / "affix_knowledge.json")
        self.concepts: dict[str, ConceptInfo] = {}
        self.alias_to_concept: dict[str, str] = {}
        self.slot_groups: dict[str, set[str]] = {}
        self.equivalence_rules: list[dict[str, Any]] = []
        self.build_element_keywords: dict[str, list[str]] = {}
        self.skill_categories: dict[str, set[str]] = {}
        self.season_tag: str = ""
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.season_tag = str(data.get("season_tag") or "")
        self.slot_groups = {
            k: set(v) for k, v in (data.get("slot_groups") or {}).items()
        }
        self.equivalence_rules = list(data.get("equivalence_rules") or [])
        self.build_element_keywords = {
            k: list(v) for k, v in (data.get("build_element_keywords") or {}).items()
        }
        self.skill_categories = {
            k: set(v) for k, v in (data.get("skill_categories") or {}).items()
        }

        self.concepts.clear()
        self.alias_to_concept.clear()
        for c in data.get("concepts") or []:
            info = ConceptInfo(
                id=c["id"],
                name_zh=c["name_zh"],
                category=c.get("category", "other"),
                element=c.get("element", "none"),
                bucket=c.get("bucket", "other"),
                aliases=list(c.get("aliases") or []),
            )
            self.concepts[info.id] = info
            for alias in [info.name_zh, *info.aliases]:
                norm = normalize_affix_template(alias)
                if norm:
                    self.alias_to_concept[norm] = info.id

    def resolve_concept(self, text: str) -> Optional[ConceptInfo]:
        norm = normalize_affix_template(text)
        if not norm:
            return None
        cid = self.alias_to_concept.get(norm)
        if cid:
            return self.concepts.get(cid)

        # Secondary pattern-based resolution for common phrasing variants
        if norm.endswith("伤害增倍"):
            if "全" in norm or norm == "伤害增倍":
                return self.concepts.get("dmg_all_x")
            if "单体" in norm or "单一目标" in norm or "首领" in norm:
                return self.concepts.get("dmg_single_x")
            if "非物理" in norm or "元素" in norm:
                return self.concepts.get("dmg_non_phys_x")
            if "火" in norm or "燃烧" in norm:
                return self.concepts.get("dmg_fire_x")
            if "闪电" in norm or "电" in norm:
                return self.concepts.get("dmg_lightning_x")
            if "冰" in norm or "寒霜" in norm:
                return self.concepts.get("dmg_cold_x")
            if "毒" in norm:
                return self.concepts.get("dmg_poison_x")
            if "暗影" in norm:
                return self.concepts.get("dmg_shadow_x")
            if "物理" in norm:
                return self.concepts.get("dmg_physical_x")
            if "神圣" in norm or "圣光" in norm:
                return self.concepts.get("dmg_holy_x")
            if "持续" in norm:
                return self.concepts.get("dmg_dot_x")
            if "暴击" in norm:
                return self.concepts.get("dmg_crit_x")
            if "易伤" in norm:
                return self.concepts.get("dmg_vuln_x")
            if "压制" in norm:
                return self.concepts.get("dmg_overpower_x")

        if norm in ("冷却时间缩减", "技能冷却时间缩减", "冷却缩减"):
            return self.concepts.get("cdr_all")
        if norm in ("攻击速度", "攻速"):
            return self.concepts.get("attack_speed")
        if norm in ("暴击几率", "暴击率"):
            return self.concepts.get("crit_chance")
        if norm in ("伤害减免", "全伤害减免", "所受伤害减免"):
            return self.concepts.get("dr_all")
        if norm.endswith("伤害减免") and norm != "伤害减免":
            return self.concepts.get("dr_conditional")

        return None

    def infer_build_elements(
        self,
        build: Optional[UnifiedBuild],
        variant: Optional[BuildVariantSpec],
    ) -> list[str]:
        """
        Infer the active variant's primary damage element(s).
        Prioritizes variant name, gear target affixes, and equipped skills so multi-build
        guide titles (e.g. '暴风雪/电球/陨石合辑') do not pollute the active variant's element.
        """
        if not variant:
            return []

        scores: dict[str, float] = {k: 0.0 for k in self.build_element_keywords}

        # 1. Variant name (strongest signal, e.g. '无钻石心电球终局', '正宗大陨石')
        v_name = variant.name or ""
        for elem, kws in self.build_element_keywords.items():
            for kw in kws:
                if kw in v_name:
                    scores[elem] += 4.0

        # 2. Target gear affixes & unique/aspect names
        for slot in variant.gear.values():
            s_text = f"{slot.name} {slot.aspect_name}"
            for elem, kws in self.build_element_keywords.items():
                for kw in kws:
                    if kw in s_text:
                        scores[elem] += 1.5
            for m in slot.mods:
                c = self.resolve_concept(m.label_zh)
                if c and c.category == "damage_mult" and c.element in scores:
                    scores[c.element] += 3.0
                for elem, kws in self.build_element_keywords.items():
                    if any(kw in m.label_zh for kw in kws):
                        scores[elem] += 0.8

        # 3. Equipped skill keys (e.g. 'sorcerer_meteor', 'sorcerer_ball_lightning')
        skill_text = " ".join(sk.key.lower() for sk in variant.equip_skills)
        skill_hints = {
            "fire": ("meteor", "fireball", "firewall", "hydra", "inferno", "incinerate", "flame"),
            "lightning": ("lightning", "arc_lash", "spark", "charged_bolts", "unstable_currents", "chain"),
            "cold": ("blizzard", "frozen_orb", "ice_shards", "frost", "deep_freeze", "ice_blades"),
            "poison": ("poison", "venom", "rabies", "plague"),
            "shadow": ("shadow", "blight", "sever", "defile", "curse"),
            "physical": ("whirlwind", "hota", "upheaval", "rend", "bone", "pulverize", "landslide", "barrage"),
            "holy": ("holy", "judgement", "arbiter", "heaven", "consecration"),
        }
        for elem, tokens in skill_hints.items():
            for tk in tokens:
                if tk in skill_text:
                    scores[elem] += 2.0

        # 4. Fallback to build title only if variant produced no clear element signal
        max_score = max(scores.values(), default=0.0)
        if max_score < 2.0 and build and build.title:
            for elem, kws in self.build_element_keywords.items():
                for kw in kws:
                    if kw in build.title:
                        scores[elem] += 1.5
            max_score = max(scores.values(), default=0.0)

        if max_score < 1.5:
            return []

        # Keep primary element(s) within 60% of the top score
        return [
            elem
            for elem, sc in sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
            if sc >= max(2.0, max_score * 0.6)
        ]

    def _slot_allowed(self, slot_id: Optional[str], slot_group_name: str) -> bool:
        if not slot_id or slot_group_name == "all_slots":
            return True
        allowed = self.slot_groups.get(slot_group_name)
        return True if not allowed else slot_id in allowed

    def evaluate_equivalence(
        self,
        scanned_text: str,
        target_text: str,
        slot_id: Optional[str] = None,
        build_elements: Optional[list[str]] = None,
    ) -> EquivalenceMatch:
        sn = normalize_affix_template(scanned_text)
        tn = normalize_affix_template(target_text)
        if not sn or not tn:
            return EquivalenceMatch(False)

        sc = self.resolve_concept(sn)
        tc = self.resolve_concept(tn)

        # 1. Exact canonical synonym match (e.g., 法力上限 <-> 资源上限, 护甲 <-> 护甲值)
        if sc and tc and sc.id == tc.id:
            if sn != tn:
                return EquivalenceMatch(
                    matched=True,
                    weight=1.0,
                    match_type="synonym",
                    reason_zh=f"同义词条等效（{sc.name_zh}）",
                    rule_id=f"synonym:{sc.id}",
                )
            return EquivalenceMatch(True, weight=1.0, match_type="exact", reason_zh="", rule_id="exact")

        # 2. Explicit declarative rules from affix_knowledge.json
        if sc and tc:
            b_elems = set(build_elements or [])
            for rule in self.equivalence_rules:
                r_type = rule.get("type", "")
                from_ids = rule.get("from_concepts") or []
                to_ids = rule.get("to_concepts") or []
                slots_key = str(rule.get("slots") or "all_slots")
                weight = float(rule.get("weight", 1.0))
                reason = str(rule.get("reason_zh") or "等效词条")

                if not self._slot_allowed(slot_id, slots_key):
                    continue

                if r_type == "subsumes":
                    if sc.id in from_ids and tc.id in to_ids:
                        return EquivalenceMatch(
                            matched=True,
                            weight=weight,
                            match_type="subsumes",
                            reason_zh=f"{sc.name_zh} 等效覆盖 {tc.name_zh}：{reason}",
                            rule_id=rule["id"],
                        )
                elif r_type == "bidirectional_slot_equiv":
                    if (sc.id in from_ids and tc.id in to_ids) or (sc.id in to_ids and tc.id in from_ids):
                        return EquivalenceMatch(
                            matched=True,
                            weight=weight,
                            match_type="slot_equiv",
                            reason_zh=f"{sc.name_zh} ↔ {tc.name_zh}：{reason}",
                            rule_id=rule["id"],
                        )
                elif r_type == "element_slot_equiv":
                    if sc.id in from_ids and tc.id in to_ids:
                        req_elem = bool(rule.get("require_build_element_match", True))
                        if not req_elem or (sc.element in b_elems):
                            el_zh = ELEMENT_ZH.get(sc.element, sc.element)
                            return EquivalenceMatch(
                                matched=True,
                                weight=weight,
                                match_type="element_slot_equiv",
                                reason_zh=f"当前 BD 主攻【{el_zh}】系，该部位 {sc.name_zh} 与 {tc.name_zh} 效用一致",
                                rule_id=rule["id"],
                            )

        # 3. Dynamic pattern-based subsumption (covers all 570+ zhCN affixes automatically!)
        # 3a. Global CDR covers any specific skill/category CDR (e.g. 传送术冷却时间缩减, 防御冷却时间缩减)
        if sc and sc.id == "cdr_all" and tn.endswith("冷却时间缩减") and tn != "冷却时间缩减":
            return EquivalenceMatch(
                matched=True,
                weight=1.0,
                match_type="pattern_subsumes",
                reason_zh=f"全局冷却缩减完全覆盖【{tn}】",
                rule_id="pattern:cdr_all",
            )

        # 3b. Global Attack Speed covers any skill/category attack speed
        if sc and sc.id == "attack_speed" and tn.endswith("攻击速度") and tn != "攻击速度":
            return EquivalenceMatch(
                matched=True,
                weight=1.0,
                match_type="pattern_subsumes",
                reason_zh=f"全局攻击速度完全覆盖【{tn}】",
                rule_id="pattern:as_all",
            )

        # 3c. Global Crit Chance covers any element/skill crit chance
        if sc and sc.id == "crit_chance" and tn.endswith("暴击几率") and tn != "暴击几率":
            return EquivalenceMatch(
                matched=True,
                weight=1.0,
                match_type="pattern_subsumes",
                reason_zh=f"全局暴击几率完全覆盖【{tn}】",
                rule_id="pattern:crit_all",
            )

        # 3d. Global DR covers any conditional DR
        if sc and sc.id == "dr_all" and tn.endswith("伤害减免") and tn != "伤害减免":
            return EquivalenceMatch(
                matched=True,
                weight=1.0,
                match_type="pattern_subsumes",
                reason_zh=f"全局伤害减免完全覆盖【{tn}】",
                rule_id="pattern:dr_all",
            )

        # 3e. All Resistance covers any single resistance
        if sc and sc.id == "res_all" and tn.endswith("抗性") and "全" not in tn:
            return EquivalenceMatch(
                matched=True,
                weight=1.0,
                match_type="pattern_subsumes",
                reason_zh=f"全元素抗性完全覆盖【{tn}】",
                rule_id="pattern:res_all",
            )

        # 3f. Skill rank hierarchy: 至所有技能 > 至所有[大类]技能 > 至[具体技能]
        if sc and sc.id == "skill_all" and tn.startswith("至"):
            return EquivalenceMatch(
                matched=True,
                weight=1.0,
                match_type="skill_subsumes",
                reason_zh=f"全技能等级完全覆盖【{tn}】",
                rule_id="pattern:skill_all",
            )

        if sc and sc.id in self.skill_categories and tn.startswith("至"):
            skill_name = tn[1:]
            if any(sk in skill_name for sk in self.skill_categories[sc.id]):
                return EquivalenceMatch(
                    matched=True,
                    weight=1.0,
                    match_type="skill_subsumes",
                    reason_zh=f"【{sc.name_zh}】完全覆盖具体技能【{tn}】",
                    rule_id=f"pattern:{sc.id}",
                )

        return EquivalenceMatch(False)

    def get_overview(self, gd: GameDataStore) -> dict[str, Any]:
        # Count how many of the synced gamedata affixes resolve cleanly to canonical concepts
        mapped_count = 0
        for entry in gd.affix_by_key.values():
            if self.resolve_concept(entry.get("norm", "")):
                mapped_count += 1

        return {
            "season_tag": self.season_tag,
            "concept_count": len(self.concepts),
            "alias_count": len(self.alias_to_concept),
            "rule_count": len(self.equivalence_rules) + 6,  # +6 dynamic pattern rules
            "gamedata_affix_count": len(gd.affix_by_key),
            "mapped_gamedata_count": mapped_count,
            "concepts": [
                {
                    "id": c.id,
                    "name_zh": c.name_zh,
                    "category": c.category,
                    "element": c.element,
                    "bucket": c.bucket,
                    "aliases": c.aliases,
                }
                for c in self.concepts.values()
            ],
            "rules": [
                {
                    "id": r["id"],
                    "type": r["type"],
                    "from_labels": [
                        self.concepts[cid].name_zh if cid in self.concepts else cid
                        for cid in r.get("from_concepts", [])
                    ],
                    "to_labels": [
                        self.concepts[cid].name_zh if cid in self.concepts else cid
                        for cid in r.get("to_concepts", [])
                    ],
                    "slots": r.get("slots", "all_slots"),
                    "weight": r.get("weight", 1.0),
                    "reason_zh": r.get("reason_zh", ""),
                }
                for r in self.equivalence_rules
            ]
            + [
                {
                    "id": "pattern:cdr_all",
                    "type": "pattern_subsumes",
                    "from_labels": ["冷却时间缩减"],
                    "to_labels": ["任意单技能/单系冷却时间缩减（60+条）"],
                    "slots": "all_slots",
                    "weight": 1.0,
                    "reason_zh": "全局冷却缩减完全覆盖任意指定技能冷却缩减",
                },
                {
                    "id": "pattern:as_all",
                    "type": "pattern_subsumes",
                    "from_labels": ["攻击速度"],
                    "to_labels": ["任意单技能/单系攻击速度"],
                    "slots": "all_slots",
                    "weight": 1.0,
                    "reason_zh": "全局攻击速度完全覆盖限定条件攻击速度",
                },
                {
                    "id": "pattern:crit_all",
                    "type": "pattern_subsumes",
                    "from_labels": ["暴击几率"],
                    "to_labels": ["任意元素/单系暴击几率"],
                    "slots": "all_slots",
                    "weight": 1.0,
                    "reason_zh": "全局暴击几率完全覆盖单系暴击几率",
                },
                {
                    "id": "pattern:skill_hierarchy",
                    "type": "skill_subsumes",
                    "from_labels": ["至所有技能 / 至所有核心/掌控/防御/召唤技能"],
                    "to_labels": ["对应分类下的任意具体技能等级"],
                    "slots": "all_slots",
                    "weight": 1.0,
                    "reason_zh": "大类技能等级与全技能等级完全覆盖其下属单个技能",
                },
            ],
        }


knowledge_engine = AffixKnowledgeEngine()
