from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ModSpec(BaseModel):
    key: str
    label_zh: str
    value: Optional[float | int | str] = None
    is_greater: bool = False
    crit_level: int = 0
    category: Literal["native", "tempered", "transfigured", "blood"] = "native"


class SocketSpec(BaseModel):
    key: str
    label_zh: str
    type: str = "gem"


class GearSlotSpec(BaseModel):
    slot_id: str
    slot_label: str
    item_type: str
    item_type_label: str
    rarity: Literal["mythic", "unique", "legendary", "rare", "unknown"] = "legendary"
    key: str = ""
    name: str = ""
    aspect_name: str = ""
    is_core: bool = False
    is_mythic: bool = False
    item_power: int = 0
    quality: int = 0
    mods: list[ModSpec] = Field(default_factory=list)
    sockets: list[SocketSpec] = Field(default_factory=list)


class ParagonGlyphSpec(BaseModel):
    socket_node: str
    glyph_key: str
    glyph_name: str
    rank: int = 0


class ParagonBoardSpec(BaseModel):
    board_id: str
    board_name: str
    index: int = 0
    parent: Optional[str] = None
    rotate: int = 0
    x: int = 0
    y: int = 0
    node_count: int = 0
    glyphs: list[ParagonGlyphSpec] = Field(default_factory=list)
    nodes: list[str] = Field(default_factory=list)


class EquipSkillSpec(BaseModel):
    key: str
    name_zh: str
    rank: int = 0
    mods: list[str] = Field(default_factory=list)


class BuildVariantSpec(BaseModel):
    index: int
    name: str
    gear: dict[str, GearSlotSpec] = Field(default_factory=dict)
    paragon_boards: list[ParagonBoardSpec] = Field(default_factory=list)
    paragon_total_points: int = 0
    equip_skills: list[EquipSkillSpec] = Field(default_factory=list)


class UnifiedBuild(BaseModel):
    source: str = "d2core"
    bd_id: str
    url: str
    title: str
    char_class: str
    char_class_zh: str
    season: int = 0
    data_channel: str = "prod"
    owner_nick: str = ""
    updated_at: int = 0
    active_variant_index: int = 0
    variants: list[BuildVariantSpec] = Field(default_factory=list)


class BuildSummary(BaseModel):
    bd_id: str
    title: str
    char_class: str
    char_class_zh: str
    season: int
    owner_nick: str
    variant_count: int
    active_variant_index: int
    is_active: bool = False


class ScannedMod(BaseModel):
    raw_text: str
    normalized_text: str = ""
    matched_key: Optional[str] = None
    matched_label: Optional[str] = None
    value: Optional[float] = None
    is_greater: bool = False
    is_tempered: bool = False
    mw_crits: int = 0
    match_confidence: float = 0.0


class ScannedItem(BaseModel):
    raw_name: str = ""
    item_type_text: str = ""
    slot_guess: Optional[str] = None
    rarity: Literal["mythic", "unique", "legendary", "rare", "unknown"] = "unknown"
    item_power: Optional[int] = None
    mw_level: Optional[str] = None
    mods: list[ScannedMod] = Field(default_factory=list)
    aspect_text: str = ""
    raw_lines: list[str] = Field(default_factory=list)
    elapsed_ms: float = 0.0


class ModCompareResult(BaseModel):
    raw_text: str
    status: Literal["core_ga", "core_hit", "equiv_hit", "tempered_hit", "transfigured_hit", "extra"] = "extra"
    target_label: Optional[str] = None
    is_greater: bool = False
    mw_crits: int = 0
    equiv_weight: float = 1.0
    equiv_reason: str = ""
    note: str = ""


class CompareResult(BaseModel):
    bd_id: Optional[str] = None
    build_title: str = ""
    variant_index: int = 0
    variant_name: str = ""
    build_elements: list[str] = Field(default_factory=list)
    slot_id: Optional[str] = None
    slot_label: str = ""
    target_item_name: str = ""
    target_rarity: str = ""
    unique_matched: Optional[bool] = None
    score: float = 0.0
    grade: Literal["S", "A", "B", "C", "D"] = "C"
    matched_count: int = 0
    equiv_count: int = 0
    target_count: int = 0
    ga_hits: int = 0
    mw_crit_hits: int = 0
    mod_results: list[ModCompareResult] = Field(default_factory=list)
    missing_mods: list[str] = Field(default_factory=list)
    summary: str = ""
    scanned_item: ScannedItem
    cursor_x: int = 0
    cursor_y: int = 0
    elapsed_ms: float = 0.0
