from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.gamedata import gamedata
from app.parsers.d2core import import_d2core_build
from app.storage import LocalStore


async def main() -> None:
    url = sys.argv[1] if len(sys.argv) > 1 else "https://www.d2core.com/d4/planner?bd=25pV&var=6"
    print(f"[1/2] Importing d2core BD: {url}")
    build = await import_d2core_build(url, gamedata)
    store = LocalStore()
    store.save_build(build, set_active=True)

    v = build.variants[build.active_variant_index]
    print(f"[2/2] Saved build: {build.title}")
    print(f"      Class: {build.char_class_zh} | Season: S{build.season} | Channel: {build.data_channel}")
    print(f"      Active Variant [{v.index}]: {v.name}")
    print(f"      GameData counts: {gamedata.status()}")
    print(f"      Gear slots ({len(v.gear)}):")
    for sid, g in sorted(v.gear.items(), key=lambda kv: int(kv[0])):
        mods_preview = ", ".join(m.label_zh for m in g.mods[:3])
        print(f"        - [{g.slot_label}] {g.name or g.item_type_label} ({g.rarity}) -> {mods_preview}")
    print(f"      Paragon boards ({len(v.paragon_boards)}, {v.paragon_total_points} pts):")
    for b in v.paragon_boards:
        glyphs = ", ".join(f"{gl.glyph_name}(Lv.{gl.rank})" for gl in b.glyphs)
        print(f"        - #{b.index + 1} {b.board_name} ({b.node_count} pts, rot {b.rotate * 90}°) | {glyphs}")


if __name__ == "__main__":
    asyncio.run(main())
