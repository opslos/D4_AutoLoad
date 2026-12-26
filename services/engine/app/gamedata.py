from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

import httpx

from app.config import D2CORE_CDN_BASE, D2CORE_VERSIONS, GAMEDATA_DIR

PLACEHOLDER_RE = re.compile(
    r"\[?\{[vV][aA][lL][uU][eE]\d*\}(?:\s*([*/])\s*(\d+(?:\.\d+)?))?(?:\|([^|\]]*)\|)?\]?%?"
)
NUMBER_RE = re.compile(r"[+\-]?\s*\d+(?:[.,]\d+)?%?")
WHITESPACE_RE = re.compile(r"\s+")

CLASS_ZH = {
    "Sorcerer": "巫师",
    "Barbarian": "野蛮人",
    "Druid": "德鲁伊",
    "Rogue": "游侠",
    "Necromancer": "死灵法师",
    "Spiritborn": "灵巫",
    "Paladin": "圣骑士",
    "Warlock": "术士",
}

SLOT_LABEL_ZH = {
    "0": "头盔",
    "1": "胸甲",
    "2": "手套",
    "3": "裤子",
    "4": "靴子",
    "5": "主手武器",
    "6": "双手钝击",
    "7": "双手挥砍",
    "8": "护符",
    "9": "戒指 1",
    "10": "戒指 2",
    "11": "远程武器",
    "12": "副手 / 法器",
}

ITEM_TYPE_ZH = {
    "Helm": "头盔",
    "ChestArmor": "胸甲",
    "Gloves": "手套",
    "Legs": "裤子",
    "Boots": "靴子",
    "Amulet": "护符",
    "Ring": "戒指",
    "Dagger": "匕首",
    "Wand": "魔杖",
    "Staff": "法杖",
    "Focus": "法器",
    "Totem": "图腾",
    "Shield": "盾牌",
    "Sword": "单手剑",
    "Sword2H": "双手剑",
    "Axe": "单手斧",
    "Axe2H": "双手斧",
    "Mace": "单手锤",
    "Mace2H": "双手锤",
    "Polearm": "长柄武器",
    "Bow": "弓",
    "Crossbow": "弩",
    "Scythe": "单手镰刀",
    "Scythe2H": "双手镰刀",
    "Glaive": "战刃",
    "Quarterstaff": "长棍",
}


def normalize_affix_template(text: str) -> str:
    """Normalize a zhCN affix template or OCR line (including advanced [min - max] ranges)."""
    t = PLACEHOLDER_RE.sub("", text)
    # Strip advanced tooltip roll ranges like +[150 - 180], [6.5 - 8.5]%, [1,226 - 1,450]
    t = re.sub(r"[+\-]?\s*\[[^\]]*\]\s*%?", "", t)
    t = re.sub(r"[+\-xX×]\s*\d+(?:[.,]\d+)?\s*%?", "", t)
    t = NUMBER_RE.sub("", t)
    t = t.replace("＋", "+").replace("－", "-").replace("：", ":").replace("％", "%")
    t = WHITESPACE_RE.sub("", t)
    # Remove leading bullets/OCR dots/punctuation
    t = re.sub(r"^[*•·。°.,:+\-#%xX×]+", "", t)
    t = re.sub(r"[.,:%]+$", "", t)
    return t.strip()


def format_affix_label(desc_tpl: str, desc_fallback: str, value: Any = None) -> str:
    tpl = desc_tpl or desc_fallback or ""
    if not tpl:
        return ""

    def _repl(m: re.Match) -> str:
        op = m.group(1)
        factor_s = m.group(2)
        fmt_spec = m.group(3) or ""
        is_pct = "%" in fmt_spec or m.group(0).endswith("%")
        has_plus = "~" in fmt_spec

        if value is None:
            return "X%" if is_pct else "X"

        try:
            num = float(value)
        except (TypeError, ValueError):
            return str(value)

        if op == "*" and factor_s:
            num *= float(factor_s)
        elif op == "/" and factor_s and float(factor_s) != 0:
            num /= float(factor_s)
        elif is_pct and 0 < abs(num) < 1 and not op:
            num *= 100.0

        # Format decimal places based on fmt_spec (e.g. '1%' -> 1 decimal)
        dec_m = re.search(r"(\d+)", fmt_spec)
        if dec_m:
            decimals = int(dec_m.group(1))
            num_s = f"{round(num, decimals):.{decimals}f}".rstrip("0").rstrip(".")
        else:
            num_s = f"{round(num, 1):g}"

        prefix = "+" if (has_plus and num >= 0) else ""
        suffix = "%" if is_pct else ""
        return f"{prefix}{num_s}{suffix}"

    rendered = PLACEHOLDER_RE.sub(_repl, tpl)
    # Clean any stray duplicate signs like '++121' or 'x+50%'
    rendered = re.sub(r"\+\+", "+", rendered)
    rendered = re.sub(r"x\+", "x", rendered)
    return rendered.strip()


class GameDataStore:
    """
    Compact, low-RAM zhCN game dictionary manager.
    Stores only lean lookup maps in memory (<5MB) instead of raw multi-MB game tables.
    """

    def __init__(self, base_dir: Path = GAMEDATA_DIR) -> None:
        self.base_dir = base_dir
        self.zh_dir = base_dir / "zhCN"
        self.zh_dir.mkdir(parents=True, exist_ok=True)
        # Compact in-memory maps (per channel)
        self.affix_by_key: dict[str, dict[str, Any]] = {}
        self.affix_norm_to_keys: dict[str, list[str]] = {}
        self.unique_by_key: dict[str, str] = {}
        self.legendary_by_key: dict[str, str] = {}
        self.paragon_boards: dict[str, str] = {}
        self.paragon_glyphs: dict[str, str] = {}
        self.runes_by_key: dict[str, str] = {}
        self.gems_by_key: dict[str, str] = {}
        self.loaded_channel: Optional[str] = None
        self._load_compact_cache()

    def _compact_cache_path(self) -> Path:
        return self.zh_dir / "compact_index.json"

    def _load_compact_cache(self) -> None:
        p = self._compact_cache_path()
        if not p.exists():
            return
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            self.affix_by_key = data.get("affix_by_key", {})
            self.unique_by_key = data.get("unique_by_key", {})
            self.legendary_by_key = data.get("legendary_by_key", {})
            self.paragon_boards = data.get("paragon_boards", {})
            self.paragon_glyphs = data.get("paragon_glyphs", {})
            self.runes_by_key = data.get("runes_by_key", {})
            self.gems_by_key = data.get("gems_by_key", {})
            self.loaded_channel = data.get("channel")
            self._rebuild_norm_index()
        except Exception:
            pass

    def _rebuild_norm_index(self) -> None:
        idx: dict[str, list[str]] = {}
        for key, entry in self.affix_by_key.items():
            # Always recompute norm from tpl/desc using latest normalizer
            tpl = entry.get("tpl") or entry.get("desc") or ""
            norm = normalize_affix_template(tpl) if tpl else entry.get("norm", "")
            entry["norm"] = norm
            if norm:
                idx.setdefault(norm, []).append(key)
        self.affix_norm_to_keys = idx

    async def sync_from_d2core(self, channel: str = "ptr") -> dict[str, int]:
        ver = D2CORE_VERSIONS.get(channel, D2CORE_VERSIONS["prod"])
        files = ["affix", "uniqueItem", "legendary", "paragon", "rune", "gem"]

        affix_map: dict[str, dict[str, Any]] = {}
        unique_map: dict[str, str] = {}
        legendary_map: dict[str, str] = {}
        board_map: dict[str, str] = {}
        glyph_map: dict[str, str] = {}
        rune_map: dict[str, str] = {}
        gem_map: dict[str, str] = {}

        async with httpx.AsyncClient(
            timeout=25.0,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                "Referer": "https://www.d2core.com/",
            },
        ) as client:
            for name in files:
                url = f"{D2CORE_CDN_BASE}/{ver}/{name}_zhCN.json"
                resp = await client.get(url)
                if resp.status_code != 200:
                    continue
                payload = resp.json()

                if name == "affix":
                    entries = payload.get("affix", []) if isinstance(payload, dict) else payload
                    for item in entries:
                        k = item.get("key")
                        if not k:
                            continue
                        tpl = item.get("descTpl") or item.get("desc") or ""
                        desc = item.get("desc") or tpl
                        eff = item.get("effectList") or []
                        top_eff = eff[0] if eff else {}
                        affix_map[k] = {
                            "tpl": tpl,
                            "desc": desc,
                            "norm": normalize_affix_template(tpl or desc),
                            "tempered": bool(item.get("tempered")),
                            "transfigured": bool(item.get("transfigured")),
                            "min": top_eff.get("min"),
                            "max": top_eff.get("max"),
                        }
                elif name == "uniqueItem":
                    entries = payload if isinstance(payload, list) else payload.get("uniqueItem", [])
                    for item in entries:
                        k = item.get("key")
                        if k and item.get("name"):
                            unique_map[k] = item["name"]
                elif name == "legendary":
                    entries = payload if isinstance(payload, list) else payload.get("legendary", [])
                    for item in entries:
                        k = item.get("key")
                        if k and item.get("name"):
                            legendary_map[k] = item["name"]
                elif name == "paragon" and isinstance(payload, dict):
                    for cls_key, cls_val in payload.items():
                        if not isinstance(cls_val, dict):
                            continue
                        boards = cls_val.get("board") or {}
                        for b_key, b_val in boards.items():
                            if isinstance(b_val, dict) and b_val.get("name"):
                                board_map[b_key] = b_val["name"]
                        glyphs = cls_val.get("glyph") or {}
                        for g_key, g_val in glyphs.items():
                            if isinstance(g_val, dict) and g_val.get("name"):
                                glyph_map[g_key] = g_val["name"]
                elif name == "rune":
                    entries = payload if isinstance(payload, list) else payload.get("rune", [])
                    for item in entries:
                        k = item.get("key")
                        if k and item.get("name"):
                            rune_map[k] = item["name"]
                elif name == "gem":
                    entries = payload if isinstance(payload, list) else payload.get("gem", [])
                    for item in entries:
                        k = item.get("key")
                        if k and item.get("name"):
                            gem_map[k] = item["name"]

        self.affix_by_key.update(affix_map)
        self.unique_by_key.update(unique_map)
        self.legendary_by_key.update(legendary_map)
        self.paragon_boards.update(board_map)
        self.paragon_glyphs.update(glyph_map)
        self.runes_by_key.update(rune_map)
        self.gems_by_key.update(gem_map)
        self.loaded_channel = channel
        self._rebuild_norm_index()

        compact = {
            "channel": channel,
            "version": ver,
            "affix_by_key": self.affix_by_key,
            "unique_by_key": self.unique_by_key,
            "legendary_by_key": self.legendary_by_key,
            "paragon_boards": self.paragon_boards,
            "paragon_glyphs": self.paragon_glyphs,
            "runes_by_key": self.runes_by_key,
            "gems_by_key": self.gems_by_key,
        }
        self._compact_cache_path().write_text(
            json.dumps(compact, ensure_ascii=False), encoding="utf-8"
        )
        manifest = {
            "schema_version": 1,
            "channel": channel,
            "d2core_version": ver,
            "counts": {
                "affixes": len(self.affix_by_key),
                "uniques": len(self.unique_by_key),
                "legendaries": len(self.legendary_by_key),
                "paragon_boards": len(self.paragon_boards),
                "paragon_glyphs": len(self.paragon_glyphs),
                "runes": len(self.runes_by_key),
                "gems": len(self.gems_by_key),
            },
        }
        (self.base_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return manifest["counts"]

    def resolve_affix(self, key: str, value: Any = None) -> tuple[str, str]:
        """Return (rendered_zh_label, category)."""
        entry = self.affix_by_key.get(key)
        category = "native"
        if key.startswith("Tempered_") or (entry and entry.get("tempered")):
            category = "tempered"
        elif "Transfiguration" in key or (entry and entry.get("transfigured")):
            category = "transfigured"
        elif "Blood" in key:
            category = "blood"

        if entry:
            label = format_affix_label(entry.get("tpl", ""), entry.get("desc", ""), value)
            return label, category

        # Clean fallback if a tempered/special key wasn't in affix_zhCN.json
        readable = self._humanize_fallback_key(key, value)
        return readable, category

    def _humanize_fallback_key(self, key: str, value: Any) -> str:
        fallback_map = {
            "LifeMax": "生命上限",
            "Life": "生命上限",
            "Intelligence": "智力",
            "Strength": "力量",
            "Dexterity": "敏捷",
            "Willpower": "意志",
            "AttackSpeed": "攻击速度",
            "CritChance": "暴击几率",
            "CritDamage": "暴击伤害",
            "CooldownReduction": "冷却时间缩减",
            "ResourceCostReduction": "资源消耗缩减",
            "Resource_Max": "资源上限",
            "Armor": "护甲值",
            "ResistanceAll": "全元素抗性",
            "MovementSpeed": "移动速度",
            "DamageOverTime": "持续伤害",
            "Vulnerable": "易伤伤害",
            "Overpower": "压制伤害",
        }
        for token, zh in fallback_map.items():
            if token in key:
                if value is not None:
                    v = f"{round(value * 100, 1):g}%" if isinstance(value, float) and 0 < abs(value) < 1 else f"{value:g}" if isinstance(value, float) else str(value)
                    return f"+{v} {zh}"
                return zh
        return key

    def resolve_socket(self, key: str, socket_type: str) -> str:
        if socket_type == "rune" and key in self.runes_by_key:
            return self.runes_by_key[key]
        if key in self.gems_by_key:
            return self.gems_by_key[key]
        return key

    def resolve_board(self, board_id: str) -> str:
        return self.paragon_boards.get(board_id, board_id)

    def resolve_glyph(self, glyph_key: str) -> str:
        return self.paragon_glyphs.get(glyph_key, glyph_key)

    def status(self) -> dict[str, Any]:
        return {
            "loaded": bool(self.affix_by_key),
            "channel": self.loaded_channel,
            "affixes": len(self.affix_by_key),
            "uniques": len(self.unique_by_key),
            "legendaries": len(self.legendary_by_key),
            "paragon_boards": len(self.paragon_boards),
            "paragon_glyphs": len(self.paragon_glyphs),
            "runes": len(self.runes_by_key),
        }


gamedata = GameDataStore()
