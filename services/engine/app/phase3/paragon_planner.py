from __future__ import annotations

import json
import sqlite3
import time
from collections import deque
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.config import DB_PATH
from app.schemas import BuildVariantSpec, ParagonBoardSpec, ParagonGlyphSpec, UnifiedBuild

NodeType = Literal["start", "gate", "socket", "legendary", "rare", "magic", "normal"]

GRID_SIZE = 21

# Base priorities for budget pruning
PRIORITY_START = 100
PRIORITY_GATE_VALUABLE = 95
PRIORITY_SOCKET = 92
PRIORITY_LEGENDARY = 90
PRIORITY_RARE = 75
PRIORITY_GATE_PLAIN = 60
PRIORITY_MAGIC = 55
PRIORITY_NORMAL = 25

# Direction offset (child.x - parent.x, child.y - parent.y) -> (parent_gate_rot_rc, child_gate_rot_rc)
GATE_EDGE_MAP: dict[tuple[int, int], tuple[tuple[int, int], tuple[int, int]]] = {
    (0, -1): ((0, 10), (20, 10)),   # Child is ABOVE parent
    (0, 1): ((20, 10), (0, 10)),    # Child is BELOW parent
    (-1, 0): ((10, 0), (10, 20)),   # Child is LEFT of parent
    (1, 0): ((10, 20), (10, 0)),    # Child is RIGHT of parent
}

DIR_LABEL_ZH: dict[tuple[int, int], str] = {
    (0, -1): "上方",
    (0, 1): "下方",
    (-1, 0): "左侧",
    (1, 0): "右侧",
}

MAGIC_SUFFIX_ZH: dict[str, str] = {
    "HPPercent": "最大生命%",
    "Life": "最大生命",
    "LifePercent": "最大生命%",
    "ResistanceAll": "全元素抗性",
    "ResistanceFire": "火焰抗性",
    "ResistanceCold": "冰霜抗性",
    "ResistanceLightning": "闪电抗性",
    "ResistancePoison": "毒素抗性",
    "ResistanceShadow": "暗影抗性",
    "Armor": "护甲值",
    "AttackSpeed": "攻击速度",
    "CriticalDamage": "暴击伤害",
    "CriticalChance": "暴击几率",
    "CritDamage": "暴击伤害",
    "DamageElemental": "元素伤害",
    "DamageFire": "火焰伤害",
    "DamageLightning": "闪电伤害",
    "DamageCold": "冰霜伤害",
    "DamagePhysical": "物理伤害",
    "DamageShadow": "暗影伤害",
    "DamagePoison": "毒素伤害",
    "DamageVulnerable": "易伤伤害",
    "DamageElite": "对精英伤害",
    "DamageNonPhysical": "非物理伤害",
    "DamageOverTime": "持续伤害",
    "DamageClose": "近距伤害",
    "DamageDistant": "远距伤害",
    "DamageHealthy": "健康伤害",
    "DamageInjured": "受伤伤害",
    "DamageCore": "核心伤害",
    "DamageConjuration": "召唤魔法伤害",
    "DamageMastery": "掌控技能伤害",
    "DamagePyromancy": "炽焰伤害",
    "DamageFrost": "寒霜伤害",
    "DamageShock": "电击伤害",
    "DamageReduction": "伤害减免",
    "DamageReductionBurning": "燃烧敌人减伤",
    "DamageReductionChilled": "冰冷敌人减伤",
    "DamageReductionVulnerable": "易伤敌人减伤",
    "DamageReductionElite": "精英减伤",
    "Healing": "治疗加成",
    "Mana": "法力上限",
    "ManaMax": "法力上限",
    "ResourceMax": "资源上限",
    "BarrierGeneration": "屏障生成",
    "LuckyHit": "幸运一击",
    "Int": "智力",
    "Dex": "敏捷",
    "Str": "力量",
    "Will": "意志",
}

NORMAL_STAT_ZH: dict[str, str] = {
    "Int": "智力 +5",
    "Dex": "敏捷 +5",
    "Str": "力量 +5",
    "Will": "意志 +5",
}

# Comprehensive D4 Skill Key -> zhCN mapping (Sorcerer complete + common skills across all classes)
SKILL_KEY_ZH: dict[str, str] = {
    # Sorcerer (巫师)
    "sorcerer_fire_bolt": "火焰弹",
    "sorcerer_frost_bolt": "寒冰弹",
    "sorcerer_spark": "电花",
    "sorcerer_arc_lash": "电弧鞭笞",
    "sorcerer_fireball": "火球",
    "sorcerer_ice_shards": "寒冰碎片",
    "sorcerer_chain_lightning": "连锁闪电",
    "sorcerer_charged_bolts": "充能弹",
    "sorcerer_incinerate": "焚烧",
    "sorcerer_frozen_orb": "冰封球",
    "sorcerer_flame_shield": "火盾",
    "sorcerer_teleport": "传送术",
    "sorcerer_ice_armor": "寒冰甲",
    "sorcerer_frost_nova": "冰霜新星",
    "sorcerer_hydra": "多头蛇",
    "sorcerer_ice_blades": "寒冰之刃",
    "sorcerer_lightning_spear": "闪电长矛",
    "sorcerer_familiar": "魔宠",
    "sorcerer_meteor": "陨石术",
    "sorcerer_blizzard": "暴风雪",
    "sorcerer_firewall": "火墙",
    "sorcerer_ball_lightning": "球状闪电",
    "sorcerer_deep_freeze": "深度冻结",
    "sorcerer_inferno": "炼狱烈焰",
    "sorcerer_unstable_currents": "不稳定电流",
    # Barbarian (野蛮人)
    "barbarian_bash": "猛击",
    "barbarian_flay": "剥皮",
    "barbarian_frenzy": "狂乱",
    "barbarian_lunging_strike": "突刺打击",
    "barbarian_double_swing": "双重横扫",
    "barbarian_hammer_of_the_ancients": "先祖之锤",
    "barbarian_rend": "痛割",
    "barbarian_upheaval": "扬石飞沙",
    "barbarian_whirlwind": "旋风斩",
    "barbarian_challenging_shout": "挑战怒吼",
    "barbarian_ground_stomp": "大地践踏",
    "barbarian_iron_skin": "钢铁之肤",
    "barbarian_rallying_cry": "集结呐喊",
    "barbarian_war_cry": "战吼",
    "barbarian_charge": "冲锋",
    "barbarian_leap": "跃击",
    "barbarian_kick": "踢击",
    "barbarian_steel_grasp": "钢铁之握",
    "barbarian_death_blow": "死亡重击",
    "barbarian_rupture": "割裂",
    "barbarian_mighty_throw": "威猛投掷",
    "barbarian_call_of_the_ancients": "先祖召唤",
    "barbarian_iron_maelstrom": "钢铁漩涡",
    "barbarian_wrath_of_the_berserker": "狂战士之怒",
    # Rogue (游侠)
    "rogue_blade_shift": "刀锋位移",
    "rogue_forceful_arrow": "强力箭",
    "rogue_heartseeker": "觅心箭",
    "rogue_invigorating_strike": "振奋打击",
    "rogue_puncture": "穿刺飞刀",
    "rogue_barrage": "乱射",
    "rogue_flurry": "乱舞",
    "rogue_penetrating_shot": "穿透射击",
    "rogue_rapid_fire": "快速射击",
    "rogue_twisting_blades": "回旋刀锋",
    "rogue_dash": "疾行斩",
    "rogue_shadow_step": "暗影步",
    "rogue_caltrops": "铁蒺藜",
    "rogue_concealment": "隐蔽",
    "rogue_dark_shroud": "黑暗帷幕",
    "rogue_smoke_grenade": "烟雾弹",
    "rogue_poison_trap": "剧毒陷阱",
    "rogue_cold_imbuement": "冰霜灌注",
    "rogue_poison_imbuement": "剧毒灌注",
    "rogue_shadow_imbuement": "暗影灌注",
    "rogue_dance_of_knives": "飞刀之舞",
    "rogue_death_trap": "死亡陷阱",
    "rogue_rain_of_arrows": "箭雨",
    "rogue_shadow_clone": "暗影分身",
    # Necromancer (死灵法师)
    "necromancer_bone_splinters": "白骨碎片",
    "necromancer_decompose": "分解",
    "necromancer_hemorrhage": "出血",
    "necromancer_reap": "收割",
    "necromancer_blight": "枯萎",
    "necromancer_blood_lance": "血枪",
    "necromancer_blood_surge": "血涌",
    "necromancer_bone_spear": "骨矛",
    "necromancer_sever": "遣散",
    "necromancer_blood_mist": "血雾",
    "necromancer_bone_prison": "骨牢",
    "necromancer_corpse_explosion": "邪爆",
    "necromancer_corpse_tendrils": "亡骸卷须",
    "necromancer_decrepify": "衰老",
    "necromancer_iron_maiden": "攻击反噬",
    "necromancer_bone_spirit": "白骨之魂",
    "necromancer_army_of_the_dead": "亡者大军",
    "necromancer_blood_wave": "血浪",
    "necromancer_bone_storm": "白骨风暴",
    "necromancer_soulrift": "灵魂裂隙",
    "necromancer_raise_skeleton": "复生骷髅",
    "necromancer_golem": "傀儡",
    # Druid (德鲁伊)
    "druid_claw": "利爪撕扯",
    "druid_earth_spike": "大地尖刺",
    "druid_maul": "重殴",
    "druid_storm_strike": "风暴打击",
    "druid_wind_shear": "风剪",
    "druid_landslide": "山崩",
    "druid_lightning_storm": "闪电风暴",
    "druid_pulverize": "粉碎",
    "druid_shred": "利爪撕碎",
    "druid_tornado": "龙卷风",
    "druid_blood_howl": "血性狂吼",
    "druid_cyclone_armor": "飓风术",
    "druid_debilitating_roar": "挫志咆哮",
    "druid_earthen_bulwark": "大地壁垒",
    "druid_hurricane": "浩劫飓风",
    "druid_boulder": "巨石",
    "druid_trample": "践踏",
    "druid_poison_creeper": "剧毒藤蔓",
    "druid_ravens": "渡鸦",
    "druid_wolves": "群狼",
    "druid_cataclysm": "灾难",
    "druid_grizzly_rage": "灰熊狂怒",
    "druid_lacerate": "割裂",
    "druid_petrify": "石化",
    # Spiritborn (灵巫)
    "spiritborn_rock_splitter": "裂石打击",
    "spiritborn_thrash": "鞭打",
    "spiritborn_thunderspike": "雷霆尖刺",
    "spiritborn_withering_fist": "枯萎之拳",
    "spiritborn_crushing_hand": "碎裂之手",
    "spiritborn_quill_volley": "飞羽齐射",
    "spiritborn_rake": "爪击",
    "spiritborn_stinger": "毒刺",
    "spiritborn_armored_hide": "装甲兽皮",
    "spiritborn_concussive_stomp": "震荡践踏",
    "spiritborn_counterattack": "反击",
    "spiritborn_scourge": "天灾",
    "spiritborn_ravager": "掠夺者",
    "spiritborn_soar": "翱翔",
    "spiritborn_vortex": "旋涡",
    "spiritborn_touch_of_death": "死亡之触",
    "spiritborn_payback": "报复",
    "spiritborn_the_hunter": "猎手",
    "spiritborn_the_protector": "守护者",
    "spiritborn_the_seeker": "追寻者",
    "spiritborn_the_devourer": "吞噬者",
}

SKILL_MOD_ZH: dict[str, str] = {
    "Cooldown Reduction": "冷却缩减",
    "Damage Bonus": "伤害提升",
    "Movement Speed": "移动速度",
    "Resource Regeneration": "资源恢复",
    "Resource Generation": "资源生成",
    "Duration Bonus": "持续时间延长",
    "Duration Bonus and Barrier": "持续延长与屏障",
    "Seek and Duration Bonus": "追踪与持续延长",
    "Size Bonus": "范围扩大",
    "Multiple Projectiles": "多重投射物",
    "Healing": "治疗效果",
    "Overpower": "压制加成",
    "Ferocity": "凶猛",
    "Permafrost": "永冻",
    "Wormhole": "虫洞",
    "Blaze": "烈焰",
    "Scorch": "灼烧",
    "Orbital": "环绕轨道",
    "Exposure": "暴露",
    "Frigid Hydra": "寒霜多头蛇",
    "Prismatic Familiar": "棱镜魔宠",
    "Lifecoil": "生命缠绕",
    "Inescapable Reach": "无法逃脱",
}


class ParagonNodePlan(BaseModel):
    id: str
    raw: str
    row: int
    col: int
    rot_row: int
    rot_col: int
    node_key: str
    node_type: NodeType
    label: str
    priority: int
    included: bool = True
    step_order: int = 0
    glyph_name: str = ""


class ParagonBoardPlan(BaseModel):
    board_index: int
    board_id: str
    board_name: str
    parent: Optional[str] = None
    rotate: int = 0
    rotate_deg: int = 0
    x: int = 0
    y: int = 0
    total_points: int = 0
    allocated_points: int = 0
    pruned_points: int = 0
    glyph_name: str = ""
    glyph_rank: int = 0
    glyphs: list[ParagonGlyphSpec] = Field(default_factory=list)
    nodes: list[ParagonNodePlan] = Field(default_factory=list)


class ParagonStep(BaseModel):
    step_index: int
    board_index: int
    board_id: str
    board_name: str
    rotate: int
    rotate_deg: int
    node_count: int
    total_board_nodes: int
    pruned_count: int
    glyph_name: str = ""
    glyph_rank: int = 0
    title: str
    summary: str = ""


class ParagonPlanResult(BaseModel):
    bd_id: str
    build_title: str
    variant_index: int
    variant_name: str
    total_bd_points: int
    budget_points: int
    allocated_points: int
    pruned_points: int
    is_pruned: bool
    boards: list[ParagonBoardPlan] = Field(default_factory=list)
    steps: list[ParagonStep] = Field(default_factory=list)


class BoardDiffItem(BaseModel):
    board_id: str
    board_name: str
    status: Literal["unchanged", "modified", "added", "removed", "rotated"]
    from_index: Optional[int] = None
    to_index: Optional[int] = None
    from_rotate_deg: Optional[int] = None
    to_rotate_deg: Optional[int] = None
    rotate_changed: bool = False
    glyph_from: str = ""
    glyph_to: str = ""
    glyph_changed: bool = False
    nodes_to_refund: list[str] = Field(default_factory=list)
    nodes_to_add: list[str] = Field(default_factory=list)
    nodes_to_refund_count: int = 0
    nodes_to_add_count: int = 0


class ParagonDiffResult(BaseModel):
    bd_id: str
    build_title: str
    from_var: int
    from_var_name: str
    to_var: int
    to_var_name: str
    from_total_points: int
    to_total_points: int
    net_point_delta: int
    boards_added: list[str] = Field(default_factory=list)
    boards_removed: list[str] = Field(default_factory=list)
    boards_rotated_changed: list[str] = Field(default_factory=list)
    nodes_to_refund_count: int = 0
    nodes_to_add_count: int = 0
    board_diffs: list[BoardDiffItem] = Field(default_factory=list)
    summary: str = ""


class SkillPlanItem(BaseModel):
    slot_order: int
    key: str
    name_zh: str
    rank: int = 0
    mods: list[str] = Field(default_factory=list)
    mods_zh: list[str] = Field(default_factory=list)


class SkillPlanResult(BaseModel):
    bd_id: str
    build_title: str
    char_class: str
    char_class_zh: str
    variant_index: int
    variant_name: str
    total_skill_ranks: int = 0
    skills: list[SkillPlanItem] = Field(default_factory=list)
    summary: str = ""


class ParagonProgress(BaseModel):
    bd_id: str
    variant_index: int
    completed_boards: list[int] = Field(default_factory=list)
    completed_nodes: list[str] = Field(default_factory=list)
    updated_at: int = 0


def rotate_coord(row: int, col: int, rotate: int, grid_size: int = GRID_SIZE) -> tuple[int, int]:
    """Rotate (row, col) clockwise by `rotate * 90°` on a `grid_size x grid_size` grid."""
    steps = rotate % 4
    m = grid_size - 1
    if steps == 0:
        return row, col
    if steps == 1:
        return col, m - row
    if steps == 2:
        return m - row, m - col
    return m - col, row


def parse_node_str(raw: str) -> tuple[int, int, str, NodeType, str]:
    """
    Parse a d2core paragon node string `"row_col_NodeKey"` into:
    (row, col, node_key, node_type, label).
    """
    parts = raw.split("_", 2)
    if len(parts) == 3:
        try:
            row = int(parts[0])
            col = int(parts[1])
            node_key = parts[2]
        except ValueError:
            row, col, node_key = 0, 0, raw
    else:
        row, col, node_key = 0, 0, raw

    key_lower = node_key.lower()
    if "startnode" in key_lower:
        return row, col, node_key, "start", "起始节点"
    if "gate" in key_lower:
        return row, col, node_key, "gate", "盘面连接门"
    if "socket" in key_lower:
        return row, col, node_key, "socket", "雕文插槽"
    if "legendary" in key_lower:
        return row, col, node_key, "legendary", "传奇节点"
    if "rare" in key_lower:
        return row, col, node_key, "rare", "稀有节点"
    if "magic" in key_lower:
        suffix = node_key.split("_")[-1]
        zh = MAGIC_SUFFIX_ZH.get(suffix)
        label = f"魔法 · {zh}" if zh else "魔法节点"
        return row, col, node_key, "magic", label

    # Normal / other
    suffix = node_key.split("_")[-1]
    zh = NORMAL_STAT_ZH.get(suffix)
    label = zh if zh else "普通节点"
    return row, col, node_key, "normal", label


def _get_variant(build: UnifiedBuild, variant_index: Optional[int]) -> BuildVariantSpec:
    if not build.variants:
        return BuildVariantSpec(index=0, name="默认构筑")
    idx = build.active_variant_index if variant_index is None else variant_index
    idx = max(0, min(idx, len(build.variants) - 1))
    return build.variants[idx]


def _resolve_skill_zh(key: str, fallback: str = "") -> str:
    norm = key.strip().lower()
    if norm in SKILL_KEY_ZH:
        return SKILL_KEY_ZH[norm]
    if fallback and fallback != key:
        return fallback
    return key


def _board_has_valuable_subtree(
    board_id: str,
    children_map: dict[str, list[str]],
    board_has_key: dict[str, bool],
) -> bool:
    stack = [board_id]
    seen: set[str] = set()
    while stack:
        cur = stack.pop()
        if cur in seen:
            continue
        seen.add(cur)
        if board_has_key.get(cur, False):
            return True
        stack.extend(children_map.get(cur, []))
    return False


def build_paragon_plan(
    build: UnifiedBuild,
    variant_index: Optional[int] = None,
    budget: Optional[int] = None,
) -> ParagonPlanResult:
    """
    Build a rotated 21x21 Paragon visual plan with optional connected-tree budget pruning.
    """
    variant = _get_variant(build, variant_index)
    boards = sorted(variant.paragon_boards, key=lambda b: b.index)

    # Unique node ID: f"{board_index}:{raw}"
    node_meta: dict[str, dict] = {}
    coord_to_uid: dict[tuple[int, int, int], str] = {}
    board_by_id: dict[str, ParagonBoardSpec] = {b.board_id: b for b in boards}
    children_map: dict[str, list[str]] = {}
    board_has_key: dict[str, bool] = {}
    start_uid: Optional[str] = None
    board_entry_uid: dict[int, str] = {}

    for b in boards:
        if b.parent:
            children_map.setdefault(b.parent, []).append(b.board_id)
        glyph_by_socket = {g.socket_node: g for g in b.glyphs}
        has_key = False

        for raw in b.nodes:
            r, c, node_key, node_type, label = parse_node_str(raw)
            rot_r, rot_c = rotate_coord(r, c, b.rotate, GRID_SIZE)
            uid = f"{b.index}:{raw}"
            glyph_name = ""
            if node_type == "socket" and raw in glyph_by_socket:
                glyph_name = glyph_by_socket[raw].glyph_name
                if glyph_name:
                    label = f"雕文槽 · {glyph_name}"
            if node_type in ("socket", "legendary"):
                has_key = True
            if node_type == "start":
                start_uid = uid
                board_entry_uid[b.index] = uid

            node_meta[uid] = {
                "id": uid,
                "raw": raw,
                "board_index": b.index,
                "board_id": b.board_id,
                "row": r,
                "col": c,
                "rot_row": rot_r,
                "rot_col": rot_c,
                "node_key": node_key,
                "node_type": node_type,
                "label": label,
                "glyph_name": glyph_name,
                "priority": PRIORITY_NORMAL,
            }
            coord_to_uid[(b.index, rot_r, rot_c)] = uid

        board_has_key[b.board_id] = has_key

    # Build adjacency graph: intra-board 4-neighbor + inter-board gate edges
    adj: dict[str, set[str]] = {uid: set() for uid in node_meta}
    for uid, m in node_meta.items():
        bi, rr, rc = m["board_index"], m["rot_row"], m["rot_col"]
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nb = coord_to_uid.get((bi, rr + dr, rc + dc))
            if nb is not None:
                adj[uid].add(nb)
                adj[nb].add(uid)

    # Track which parent gate leads to a child board with valuable nodes
    valuable_gate_uids: set[str] = set()
    for b in boards:
        if not b.parent or b.parent not in board_by_id:
            continue
        p = board_by_id[b.parent]
        dx = b.x - p.x
        dy = b.y - p.y
        pu: Optional[str] = None
        cu: Optional[str] = None
        if (dx, dy) in GATE_EDGE_MAP:
            (pr, pc), (cr, cc) = GATE_EDGE_MAP[(dx, dy)]
            pu = coord_to_uid.get((p.index, pr, pc))
            cu = coord_to_uid.get((b.index, cr, cc))
        # Defensive fallback for synthetic/incomplete board specs
        if pu is None or cu is None:
            p_gates = [u for u, m in node_meta.items() if m["board_index"] == p.index and m["node_type"] == "gate"]
            c_gates = [u for u, m in node_meta.items() if m["board_index"] == b.index and m["node_type"] == "gate"]
            if p_gates and c_gates:
                pu = pu or p_gates[0]
                cu = cu or c_gates[0]
        if pu is not None and cu is not None:
            adj[pu].add(cu)
            adj[cu].add(pu)
            board_entry_uid[b.index] = cu
            if _board_has_valuable_subtree(b.board_id, children_map, board_has_key):
                valuable_gate_uids.add(pu)
                valuable_gate_uids.add(cu)

    # Assign priorities per node
    for uid, m in node_meta.items():
        nt = m["node_type"]
        if nt == "start":
            m["priority"] = PRIORITY_START
        elif nt == "gate":
            m["priority"] = PRIORITY_GATE_VALUABLE if uid in valuable_gate_uids else PRIORITY_GATE_PLAIN
        elif nt == "socket":
            m["priority"] = PRIORITY_SOCKET
        elif nt == "legendary":
            m["priority"] = PRIORITY_LEGENDARY
        elif nt == "rare":
            m["priority"] = PRIORITY_RARE
        elif nt == "magic":
            m["priority"] = PRIORITY_MAGIC
        else:
            m["priority"] = PRIORITY_NORMAL

    total_bd_points = sum(1 for m in node_meta.values() if m["node_type"] != "start")

    if budget is None or budget >= total_bd_points:
        included_uids: set[str] = set(node_meta.keys())
        effective_budget = total_bd_points
    else:
        effective_budget = max(0, int(budget))
        included_uids = _prune_connected_tree(
            node_meta=node_meta,
            adj=adj,
            start_uid=start_uid,
            valuable_gate_uids=valuable_gate_uids,
            budget=effective_budget,
        )

    # Assign clean board-by-board BFS step_order for included nodes
    step_orders: dict[str, int] = {}
    order_counter = 0
    for b in boards:
        b_included = {u for u, m in node_meta.items() if m["board_index"] == b.index and u in included_uids}
        if not b_included:
            continue
        entry = board_entry_uid.get(b.index)
        if entry not in b_included:
            # Pick lowest (rot_row, rot_col) as deterministic entry
            entry = min(b_included, key=lambda u: (node_meta[u]["rot_row"], node_meta[u]["rot_col"]))

        visited_b: set[str] = set()
        seeds = [entry] + sorted(
            b_included - {entry},
            key=lambda u: (node_meta[u]["rot_row"], node_meta[u]["rot_col"]),
        )
        for seed in seeds:
            if seed in visited_b:
                continue
            q = deque([seed])
            visited_b.add(seed)
            while q:
                cur = q.popleft()
                order_counter += 1
                step_orders[cur] = order_counter
                # Deterministic neighbor order on same board
                nbs = [
                    nb for nb in adj[cur]
                    if nb in b_included and nb not in visited_b
                ]
                nbs.sort(key=lambda u: (-node_meta[u]["priority"], node_meta[u]["rot_row"], node_meta[u]["rot_col"]))
                for nb in nbs:
                    visited_b.add(nb)
                    q.append(nb)

    # Assemble ParagonBoardPlan & ParagonStep lists
    board_plans: list[ParagonBoardPlan] = []
    steps: list[ParagonStep] = []
    allocated_total = 0

    for step_idx, b in enumerate(boards, start=1):
        b_nodes: list[ParagonNodePlan] = []
        b_total_pts = 0
        b_alloc_pts = 0
        b_sockets_inc = 0
        b_legendary_inc = 0

        for raw in b.nodes:
            uid = f"{b.index}:{raw}"
            m = node_meta[uid]
            inc = uid in included_uids
            if m["node_type"] != "start":
                b_total_pts += 1
                if inc:
                    b_alloc_pts += 1
            if inc:
                if m["node_type"] == "socket":
                    b_sockets_inc += 1
                elif m["node_type"] == "legendary":
                    b_legendary_inc += 1

            b_nodes.append(
                ParagonNodePlan(
                    id=uid,
                    raw=raw,
                    row=m["row"],
                    col=m["col"],
                    rot_row=m["rot_row"],
                    rot_col=m["rot_col"],
                    node_key=m["node_key"],
                    node_type=m["node_type"],
                    label=m["label"],
                    priority=m["priority"],
                    included=inc,
                    step_order=step_orders.get(uid, 0),
                    glyph_name=m["glyph_name"],
                )
            )

        b_nodes.sort(key=lambda n: (0 if n.included else 1, n.step_order, n.rot_row, n.rot_col))
        allocated_total += b_alloc_pts
        b_pruned = max(0, b_total_pts - b_alloc_pts)
        rot_deg = (b.rotate % 4) * 90
        primary_glyph = b.glyphs[0].glyph_name if b.glyphs else ""
        primary_rank = b.glyphs[0].rank if b.glyphs else 0

        board_plans.append(
            ParagonBoardPlan(
                board_index=b.index,
                board_id=b.board_id,
                board_name=b.board_name,
                parent=b.parent,
                rotate=b.rotate % 4,
                rotate_deg=rot_deg,
                x=b.x,
                y=b.y,
                total_points=b_total_pts,
                allocated_points=b_alloc_pts,
                pruned_points=b_pruned,
                glyph_name=primary_glyph,
                glyph_rank=primary_rank,
                glyphs=list(b.glyphs),
                nodes=b_nodes,
            )
        )

        rot_text = "不旋转" if rot_deg == 0 else f"顺时针旋转 {rot_deg}°"
        glyph_part = f" · 雕文: {primary_glyph}" if primary_glyph else ""
        title = f"第 {step_idx} 盘 · {b.board_name}（{rot_text} · {b_alloc_pts}点{glyph_part}）"

        summary_parts: list[str] = []
        if b.parent and b.parent in board_by_id:
            p = board_by_id[b.parent]
            dir_zh = DIR_LABEL_ZH.get((b.x - p.x, b.y - p.y), "相邻")
            summary_parts.append(f"接在「{p.board_name}」{dir_zh}")
        else:
            summary_parts.append("初始起始盘")
        if b_legendary_inc:
            summary_parts.append(f"含传奇节点×{b_legendary_inc}")
        if b_sockets_inc:
            summary_parts.append(f"已开雕文槽×{b_sockets_inc}")
        if b_pruned > 0:
            summary_parts.append(f"预算裁剪 {b_pruned} 点")

        steps.append(
            ParagonStep(
                step_index=step_idx,
                board_index=b.index,
                board_id=b.board_id,
                board_name=b.board_name,
                rotate=b.rotate % 4,
                rotate_deg=rot_deg,
                node_count=b_alloc_pts,
                total_board_nodes=b_total_pts,
                pruned_count=b_pruned,
                glyph_name=primary_glyph,
                glyph_rank=primary_rank,
                title=title,
                summary="，".join(summary_parts),
            )
        )

    pruned_total = max(0, total_bd_points - allocated_total)
    return ParagonPlanResult(
        bd_id=build.bd_id,
        build_title=build.title,
        variant_index=variant.index,
        variant_name=variant.name,
        total_bd_points=total_bd_points,
        budget_points=effective_budget,
        allocated_points=allocated_total,
        pruned_points=pruned_total,
        is_pruned=pruned_total > 0,
        boards=board_plans,
        steps=steps,
    )


def _prune_connected_tree(
    node_meta: dict[str, dict],
    adj: dict[str, set[str]],
    start_uid: Optional[str],
    valuable_gate_uids: set[str],
    budget: int,
) -> set[str]:
    """
    Greedily grow a connected tree from StartNode up to `budget` paragon points.
    Priority tiers:
      1. Sockets (92)
      2. Legendary nodes (90)
      3. Valuable gates leading to unvisited key boards (95)
      4. Rare nodes (75)
      5. Magic nodes (55)
      6. Remaining nodes (25, preferring nodes within glyph radius <= 4 of included sockets)
    """
    if start_uid is None:
        if not node_meta:
            return set()
        start_uid = next(iter(node_meta.keys()))

    included: set[str] = {start_uid}
    spent = 0 if node_meta[start_uid]["node_type"] == "start" else 1
    if spent >= budget:
        return included

    def _multi_source_bfs() -> tuple[dict[str, int], dict[str, Optional[str]]]:
        dist: dict[str, int] = {}
        parent: dict[str, Optional[str]] = {}
        q: deque[str] = deque()
        for u in sorted(included):
            dist[u] = 0
            parent[u] = None
            q.append(u)
        while q:
            cur = q.popleft()
            d_cur = dist[cur]
            for nb in sorted(adj[cur]):
                if nb not in dist:
                    cost = 0 if node_meta[nb]["node_type"] == "start" else 1
                    dist[nb] = d_cur + cost
                    parent[nb] = cur
                    q.append(nb)
        return dist, parent

    def _reconstruct_path(target: str, parent: dict[str, Optional[str]]) -> list[str]:
        path: list[str] = []
        cur: Optional[str] = target
        while cur is not None and cur not in included:
            path.append(cur)
            cur = parent.get(cur)
        return path

    def _near_included_socket(uid: str) -> int:
        m = node_meta[uid]
        bi = m["board_index"]
        rr, rc = m["rot_row"], m["rot_col"]
        for su in included:
            sm = node_meta[su]
            if sm["node_type"] == "socket" and sm["board_index"] == bi:
                if abs(sm["rot_row"] - rr) + abs(sm["rot_col"] - rc) <= 4:
                    return 0  # Prefer nodes inside glyph activation radius
        return 1

    # Tier predicates in strict greedy priority order
    tiers = [
        lambda u: node_meta[u]["node_type"] == "socket",
        lambda u: node_meta[u]["node_type"] == "legendary",
        lambda u: u in valuable_gate_uids,
        lambda u: node_meta[u]["node_type"] == "rare",
        lambda u: node_meta[u]["node_type"] == "magic",
        lambda u: True,
    ]

    while spent < budget:
        remaining = budget - spent
        dist, parent = _multi_source_bfs()
        reachable_unincluded = [
            u for u, d in dist.items()
            if u not in included and 0 < d <= remaining
        ]
        if not reachable_unincluded:
            break

        chosen: Optional[str] = None
        for tier_idx, pred in enumerate(tiers):
            cands = [u for u in reachable_unincluded if pred(u)]
            if not cands:
                continue
            if tier_idx <= 2:
                # Key nodes: prefer shortest path, then earlier board, then deterministic coord
                cands.sort(
                    key=lambda u: (
                        dist[u],
                        node_meta[u]["board_index"],
                        node_meta[u]["rot_row"],
                        node_meta[u]["rot_col"],
                    )
                )
            else:
                # Rares / magics / normals: prefer nodes inside included socket radius, then shortest path
                cands.sort(
                    key=lambda u: (
                        _near_included_socket(u),
                        dist[u],
                        node_meta[u]["board_index"],
                        node_meta[u]["rot_row"],
                        node_meta[u]["rot_col"],
                    )
                )
            chosen = cands[0]
            break

        if chosen is None:
            break

        path = _reconstruct_path(chosen, parent)
        for u in path:
            if u not in included:
                included.add(u)
                if node_meta[u]["node_type"] != "start":
                    spent += 1

    return included


def diff_paragon_variants(
    build: UnifiedBuild,
    from_var: int,
    to_var: int,
) -> ParagonDiffResult:
    """
    Compare two variants of the same build (`from_var`, `to_var`, 0-indexed).
    """
    v_from = _get_variant(build, from_var)
    v_to = _get_variant(build, to_var)

    from_boards = {b.board_id: b for b in v_from.paragon_boards}
    to_boards = {b.board_id: b for b in v_to.paragon_boards}

    ordered_ids: list[str] = []
    for b in sorted(v_to.paragon_boards, key=lambda x: x.index):
        if b.board_id not in ordered_ids:
            ordered_ids.append(b.board_id)
    for b in sorted(v_from.paragon_boards, key=lambda x: x.index):
        if b.board_id not in ordered_ids:
            ordered_ids.append(b.board_id)

    boards_added: list[str] = []
    boards_removed: list[str] = []
    boards_rotated_changed: list[str] = []
    board_diffs: list[BoardDiffItem] = []

    total_refund = 0
    total_add = 0
    from_total_pts = 0
    to_total_pts = 0
    glyph_changes = 0

    for bid in ordered_ids:
        bf = from_boards.get(bid)
        bt = to_boards.get(bid)

        sf = {n for n in (bf.nodes if bf else []) if "StartNode" not in n}
        st = {n for n in (bt.nodes if bt else []) if "StartNode" not in n}
        from_total_pts += len(sf)
        to_total_pts += len(st)

        gf = bf.glyphs[0].glyph_name if (bf and bf.glyphs) else ""
        gt = bt.glyphs[0].glyph_name if (bt and bt.glyphs) else ""
        glyph_changed = gf != gt
        if glyph_changed:
            glyph_changes += 1

        if bf is None and bt is not None:
            boards_added.append(bt.board_name)
            add_list = sorted(st)
            total_add += len(add_list)
            board_diffs.append(
                BoardDiffItem(
                    board_id=bid,
                    board_name=bt.board_name,
                    status="added",
                    to_index=bt.index,
                    to_rotate_deg=(bt.rotate % 4) * 90,
                    glyph_to=gt,
                    glyph_changed=bool(gt),
                    nodes_to_add=add_list,
                    nodes_to_add_count=len(add_list),
                )
            )
        elif bf is not None and bt is None:
            boards_removed.append(bf.board_name)
            refund_list = sorted(sf)
            total_refund += len(refund_list)
            board_diffs.append(
                BoardDiffItem(
                    board_id=bid,
                    board_name=bf.board_name,
                    status="removed",
                    from_index=bf.index,
                    from_rotate_deg=(bf.rotate % 4) * 90,
                    glyph_from=gf,
                    glyph_changed=bool(gf),
                    nodes_to_refund=refund_list,
                    nodes_to_refund_count=len(refund_list),
                )
            )
        elif bf is not None and bt is not None:
            f_deg = (bf.rotate % 4) * 90
            t_deg = (bt.rotate % 4) * 90
            rot_changed = f_deg != t_deg
            if rot_changed:
                boards_rotated_changed.append(f"{bt.board_name} ({f_deg}° → {t_deg}°)")
                # Rotating a board in-game requires refunding and re-allocating its points
                refund_list = sorted(sf)
                add_list = sorted(st)
                status: Literal["unchanged", "modified", "added", "removed", "rotated"] = "rotated"
            else:
                refund_list = sorted(sf - st)
                add_list = sorted(st - sf)
                status = "modified" if (refund_list or add_list or glyph_changed) else "unchanged"

            total_refund += len(refund_list)
            total_add += len(add_list)
            board_diffs.append(
                BoardDiffItem(
                    board_id=bid,
                    board_name=bt.board_name,
                    status=status,
                    from_index=bf.index,
                    to_index=bt.index,
                    from_rotate_deg=f_deg,
                    to_rotate_deg=t_deg,
                    rotate_changed=rot_changed,
                    glyph_from=gf,
                    glyph_to=gt,
                    glyph_changed=glyph_changed,
                    nodes_to_refund=refund_list,
                    nodes_to_add=add_list,
                    nodes_to_refund_count=len(refund_list),
                    nodes_to_add_count=len(add_list),
                )
            )

    net_delta = to_total_pts - from_total_pts
    delta_str = f"+{net_delta}" if net_delta > 0 else str(net_delta)
    parts: list[str] = [
        f"从「{v_from.name}」切换至「{v_to.name}」：需洗点 {total_refund} 节点、新点 {total_add} 节点（净变化 {delta_str} 点）"
    ]
    if boards_added:
        parts.append(f"新增盘面：{', '.join(boards_added)}")
    if boards_removed:
        parts.append(f"移除盘面：{', '.join(boards_removed)}")
    if boards_rotated_changed:
        parts.append(f"旋转变更：{', '.join(boards_rotated_changed)}")
    if glyph_changes:
        parts.append(f"雕文调整 {glyph_changes} 处")
    if not boards_added and not boards_removed and not boards_rotated_changed and total_refund == 0 and total_add == 0 and glyph_changes == 0:
        summary = f"「{v_from.name}」与「{v_to.name}」巅峰盘配置完全一致，无需洗点。"
    else:
        summary = "；".join(parts) + "。"

    return ParagonDiffResult(
        bd_id=build.bd_id,
        build_title=build.title,
        from_var=v_from.index,
        from_var_name=v_from.name,
        to_var=v_to.index,
        to_var_name=v_to.name,
        from_total_points=from_total_pts,
        to_total_points=to_total_pts,
        net_point_delta=net_delta,
        boards_added=boards_added,
        boards_removed=boards_removed,
        boards_rotated_changed=boards_rotated_changed,
        nodes_to_refund_count=total_refund,
        nodes_to_add_count=total_add,
        board_diffs=board_diffs,
        summary=summary,
    )


def build_skill_plan(
    build: UnifiedBuild,
    variant_index: Optional[int] = None,
) -> SkillPlanResult:
    """
    Build a readable Chinese skill bar checklist for the specified build variant.
    """
    variant = _get_variant(build, variant_index)
    items: list[SkillPlanItem] = []
    total_ranks = 0

    for idx, sk in enumerate(variant.equip_skills, start=1):
        name_zh = _resolve_skill_zh(sk.key, sk.name_zh)
        mods_zh = [SKILL_MOD_ZH.get(m, m) for m in sk.mods]
        total_ranks += sk.rank
        items.append(
            SkillPlanItem(
                slot_order=idx,
                key=sk.key,
                name_zh=name_zh,
                rank=sk.rank,
                mods=list(sk.mods),
                mods_zh=mods_zh,
            )
        )

    if items:
        skill_names = " / ".join(f"{it.name_zh}({it.rank}级)" if it.rank > 0 else it.name_zh for it in items)
        summary = f"共配置 {len(items)} 个主动技能（累计 {total_ranks} 级）：{skill_names}"
    else:
        summary = "当前变体未配置主动技能栏信息。"

    return SkillPlanResult(
        bd_id=build.bd_id,
        build_title=build.title,
        char_class=build.char_class,
        char_class_zh=build.char_class_zh,
        variant_index=variant.index,
        variant_name=variant.name,
        total_skill_ranks=total_ranks,
        skills=items,
        summary=summary,
    )


class ParagonProgressStore:
    """Lightweight SQLite persistence for checked-off Paragon boards & nodes."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS paragon_progress (
                    bd_id TEXT NOT NULL,
                    variant_index INTEGER NOT NULL,
                    completed_boards_json TEXT NOT NULL DEFAULT '[]',
                    completed_nodes_json TEXT NOT NULL DEFAULT '[]',
                    updated_at INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (bd_id, variant_index)
                )
                """
            )

    def load_progress(self, bd_id: str, variant_index: int) -> ParagonProgress:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT completed_boards_json, completed_nodes_json, updated_at
                FROM paragon_progress
                WHERE bd_id = ? AND variant_index = ?
                """,
                (bd_id, int(variant_index)),
            ).fetchone()
            if not row:
                return ParagonProgress(bd_id=bd_id, variant_index=int(variant_index))
            try:
                boards = [int(x) for x in json.loads(row["completed_boards_json"] or "[]")]
            except Exception:
                boards = []
            try:
                nodes = [str(x) for x in json.loads(row["completed_nodes_json"] or "[]")]
            except Exception:
                nodes = []
            return ParagonProgress(
                bd_id=bd_id,
                variant_index=int(variant_index),
                completed_boards=sorted(set(boards)),
                completed_nodes=list(dict.fromkeys(nodes)),
                updated_at=int(row["updated_at"] or 0),
            )

    def save_progress(
        self,
        bd_id: str,
        variant_index: int,
        completed_boards: list[int],
        completed_nodes: list[str],
    ) -> ParagonProgress:
        clean_boards = sorted({int(x) for x in completed_boards})
        clean_nodes = list(dict.fromkeys(str(x) for x in completed_nodes))
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO paragon_progress (
                    bd_id, variant_index, completed_boards_json, completed_nodes_json, updated_at
                ) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(bd_id, variant_index) DO UPDATE SET
                    completed_boards_json = excluded.completed_boards_json,
                    completed_nodes_json = excluded.completed_nodes_json,
                    updated_at = excluded.updated_at
                """,
                (
                    bd_id,
                    int(variant_index),
                    json.dumps(clean_boards, ensure_ascii=False),
                    json.dumps(clean_nodes, ensure_ascii=False),
                    now,
                ),
            )
        return ParagonProgress(
            bd_id=bd_id,
            variant_index=int(variant_index),
            completed_boards=clean_boards,
            completed_nodes=clean_nodes,
            updated_at=now,
        )
