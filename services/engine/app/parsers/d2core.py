from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

from app.config import D2CORE_ENV, D2CORE_TCB_URL
from app.gamedata import CLASS_ZH, ITEM_TYPE_ZH, SLOT_LABEL_ZH, GameDataStore
from app.schemas import (
    BuildVariantSpec,
    EquipSkillSpec,
    GearSlotSpec,
    ModSpec,
    ParagonBoardSpec,
    ParagonGlyphSpec,
    SocketSpec,
    UnifiedBuild,
)

BD_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,20}$")


def parse_d2core_url(raw_input: str) -> tuple[str, int]:
    """Extract (bd_id, variant_index) from a d2core URL or bare BD id."""
    text = raw_input.strip()
    if BD_ID_RE.match(text):
        return text, 0

    parsed = urlparse(text)
    qs = parse_qs(parsed.query)
    bd_list = qs.get("bd")
    if not bd_list or not bd_list[0]:
        raise ValueError(f"无法从链接中识别暗黑核 bd 参数: {raw_input}")
    bd_id = bd_list[0].strip()

    var_idx = 0
    if "var" in qs and qs["var"]:
        try:
            # d2core URL query ?var=N is 1-indexed (see cz(e,t): a < 1 ? 0 : a - 1)
            raw_var = int(qs["var"][0])
            var_idx = max(0, raw_var - 1) if raw_var >= 1 else 0
        except ValueError:
            var_idx = 0
    return bd_id, var_idx


async def fetch_d2core_raw_build(bd_id: str) -> dict[str, Any]:
    payload = {
        "action": "functions.invokeFunction",
        "dataVersion": "2020-01-10",
        "env": D2CORE_ENV,
        "function_name": "function-planner-queryplandetail",
        "request_data": json.dumps(
            {
                "bd": bd_id,
                "enableVariant": True,
                "viewMode": "auto",
                "token": "",
            }
        ),
    }
    headers = {
        "Content-Type": "application/json;charset=UTF-8",
        "Origin": "https://www.d2core.com",
        "Referer": "https://www.d2core.com/",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(D2CORE_TCB_URL, json=payload, headers=headers)
        resp.raise_for_status()
        body = resp.json()

    resp_data_str = body.get("data", {}).get("response_data")
    if not resp_data_str:
        raise RuntimeError(f"暗黑核接口未返回有效数据: {str(body)[:240]}")

    inner = json.loads(resp_data_str)
    if inner.get("errMsg") or inner.get("errmsg"):
        raise RuntimeError(f"暗黑核返回错误: {inner.get('errMsg') or inner.get('errmsg')}")
    data = inner.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("暗黑核 BD 数据结构异常")
    return data


def _convert_gear(raw_gear: dict[str, Any], gd: GameDataStore) -> dict[str, GearSlotSpec]:
    slots: dict[str, GearSlotSpec] = {}
    for slot_id, g in raw_gear.items():
        if not isinstance(g, dict):
            continue
        item_type = str(g.get("itemType") or "")
        raw_type = str(g.get("type") or "legendary")
        is_mythic = bool(g.get("mythic"))
        if raw_type == "uniqueItem":
            rarity = "mythic" if is_mythic else "unique"
        elif raw_type == "rare":
            rarity = "rare"
        else:
            rarity = "legendary"

        mods: list[ModSpec] = []
        for m in g.get("mods") or []:
            if not isinstance(m, dict) or not m.get("name"):
                continue
            m_key = str(m["name"])
            m_val = m.get("value")
            label_zh, category = gd.resolve_affix(m_key, m_val)
            mods.append(
                ModSpec(
                    key=m_key,
                    label_zh=label_zh,
                    value=m_val,
                    is_greater=bool(m.get("greater")),
                    crit_level=int(m.get("critLevel") or 0),
                    category=category,  # type: ignore[arg-type]
                )
            )

        sockets: list[SocketSpec] = []
        for s in g.get("sockets") or []:
            if not isinstance(s, dict) or not s.get("key"):
                continue
            s_key = str(s["key"])
            s_type = str(s.get("type") or "gem")
            sockets.append(
                SocketSpec(
                    key=s_key,
                    label_zh=gd.resolve_socket(s_key, s_type),
                    type=s_type,
                )
            )

        item_key = str(g.get("key") or "")
        name = str(g.get("name") or "")
        if not name and item_key:
            name = gd.unique_by_key.get(item_key) or gd.legendary_by_key.get(item_key) or item_key

        aspect_name = name if rarity == "legendary" else str(g.get("transfiguredAspectName") or "")

        slots[str(slot_id)] = GearSlotSpec(
            slot_id=str(slot_id),
            slot_label=SLOT_LABEL_ZH.get(str(slot_id), f"槽位 {slot_id}"),
            item_type=item_type,
            item_type_label=ITEM_TYPE_ZH.get(item_type, item_type),
            rarity=rarity,  # type: ignore[arg-type]
            key=item_key,
            name=name,
            aspect_name=aspect_name,
            is_core=bool(g.get("core")),
            is_mythic=is_mythic,
            item_power=int(g.get("itemPower") or 0),
            quality=int(g.get("quality") or 0),
            mods=mods,
            sockets=sockets,
        )
    return slots


def _convert_paragon(raw_paragon: dict[str, Any], gd: GameDataStore) -> tuple[list[ParagonBoardSpec], int]:
    boards: list[ParagonBoardSpec] = []
    total_pts = 0
    if not isinstance(raw_paragon, dict):
        return boards, 0

    for b_id, b_data in raw_paragon.items():
        if not isinstance(b_data, dict) or b_data.get("deleted"):
            continue
        nodes = [str(n) for n in (b_data.get("data") or [])]
        glyphs_raw = b_data.get("glyph") or {}
        ranks_raw = b_data.get("glyphRank") or {}
        glyphs: list[ParagonGlyphSpec] = []
        for socket_node, glyph_key in glyphs_raw.items():
            if not glyph_key:
                continue
            glyphs.append(
                ParagonGlyphSpec(
                    socket_node=str(socket_node),
                    glyph_key=str(glyph_key),
                    glyph_name=gd.resolve_glyph(str(glyph_key)),
                    rank=int(ranks_raw.get(socket_node) or 0),
                )
            )
        # Start node does not consume a paragon point
        pts = sum(1 for n in nodes if "StartNode" not in n)
        total_pts += pts
        boards.append(
            ParagonBoardSpec(
                board_id=str(b_id),
                board_name=gd.resolve_board(str(b_id)),
                index=int(b_data.get("index") or 0),
                parent=b_data.get("parent"),
                rotate=int(b_data.get("rotate") or 0),
                x=int(b_data.get("x") or 0),
                y=int(b_data.get("y") or 0),
                node_count=pts,
                glyphs=glyphs,
                nodes=nodes,
            )
        )
    boards.sort(key=lambda b: b.index)
    return boards, total_pts


def _convert_equip_skills(raw_skills: Any) -> list[EquipSkillSpec]:
    out: list[EquipSkillSpec] = []
    if not isinstance(raw_skills, list):
        return out
    for sk in raw_skills:
        if not isinstance(sk, dict) or not sk.get("key"):
            continue
        key = str(sk["key"])
        out.append(
            EquipSkillSpec(
                key=key,
                name_zh=key,
                rank=int(sk.get("rank") or 0),
                mods=[str(m) for m in (sk.get("mods") or [])],
            )
        )
    return out


async def import_d2core_build(raw_url: str, gd: GameDataStore) -> UnifiedBuild:
    bd_id, var_idx = parse_d2core_url(raw_url)
    raw = await fetch_d2core_raw_build(bd_id)

    channel = str(raw.get("d4DataChannel") or "prod")
    if not gd.affix_by_key or gd.loaded_channel != channel:
        try:
            await gd.sync_from_d2core(channel)
        except Exception:
            # Allow offline/partial fallback even if CDN sync fails
            pass

    raw_variants = raw.get("variants") or []
    variants: list[BuildVariantSpec] = []
    if raw_variants:
        for i, v in enumerate(raw_variants):
            if not isinstance(v, dict):
                continue
            gear = _convert_gear(v.get("gear") or {}, gd)
            boards, total_pts = _convert_paragon(v.get("paragon") or {}, gd)
            equip_skills = _convert_equip_skills(v.get("equipSkills"))
            variants.append(
                BuildVariantSpec(
                    index=i,
                    name=str(v.get("name") or f"变体 {i + 1}"),
                    gear=gear,
                    paragon_boards=boards,
                    paragon_total_points=total_pts,
                    equip_skills=equip_skills,
                )
            )
    else:
        gear = _convert_gear(raw.get("gear") or {}, gd)
        boards, total_pts = _convert_paragon(raw.get("paragon") or {}, gd)
        equip_skills = _convert_equip_skills(raw.get("equipSkills"))
        variants.append(
            BuildVariantSpec(
                index=0,
                name="默认构筑",
                gear=gear,
                paragon_boards=boards,
                paragon_total_points=total_pts,
                equip_skills=equip_skills,
            )
        )

    char_class = str(raw.get("char") or "Unknown")
    clamped_var = max(0, min(var_idx, max(0, len(variants) - 1)))
    canonical_url = (
        f"https://www.d2core.com/d4/planner?bd={bd_id}&var={clamped_var + 1}"
        if clamped_var > 0
        else f"https://www.d2core.com/d4/planner?bd={bd_id}"
    )

    return UnifiedBuild(
        source="d2core",
        bd_id=bd_id,
        url=canonical_url,
        title=str(raw.get("title") or f"暗黑核 BD {bd_id}"),
        char_class=char_class,
        char_class_zh=CLASS_ZH.get(char_class, char_class),
        season=int(raw.get("season") or 0),
        data_channel=channel,
        owner_nick=str(raw.get("owner_nick") or ""),
        updated_at=int(raw.get("_updateTime") or 0),
        active_variant_index=clamped_var,
        variants=variants,
    )
