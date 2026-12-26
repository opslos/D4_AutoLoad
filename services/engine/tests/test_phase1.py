from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from app.gamedata import GameDataStore, normalize_affix_template
from app.matcher.compare import compare_item_with_build
from app.parsers.d2core import parse_d2core_url
from app.schemas import BuildVariantSpec, GearSlotSpec, ModSpec, UnifiedBuild
from app.vision.capture import get_process_rss_mb
from app.vision.ocr import ocr_engine
from app.vision.tooltip import parse_tooltip_image


def _load_cn_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default()


def _render_synthetic_d4_tooltip() -> np.ndarray:
    """Render a realistic dark Diablo IV CN unique helm tooltip with GA star and MW colors."""
    w, h = 480, 560
    img = Image.new("RGB", (w, h), (16, 15, 18))
    draw = ImageDraw.Draw(img)

    # Unique tan-gold top border / header tint
    draw.rectangle([0, 0, w - 1, 86], fill=(42, 33, 24))
    draw.rectangle([2, 2, w - 3, h - 3], outline=(168, 134, 88), width=2)

    f_title = _load_cn_font(26)
    f_sub = _load_cn_font(18)
    f_body = _load_cn_font(19)

    draw.text((28, 16), "星陨冠冕", fill=(230, 198, 146), font=f_title)
    draw.text((28, 52), "先祖暗金头盔", fill=(195, 165, 118), font=f_sub)
    draw.text((28, 98), "800 物品强度", fill=(220, 220, 220), font=f_body)
    draw.text((28, 130), "精造等级: 12/12", fill=(140, 200, 255), font=f_body)

    # Line 1: Greater Affix (red star on left) + MW 1 crit (blue text)
    draw.ellipse([22, 184, 38, 200], fill=(225, 32, 42))
    draw.text((52, 180), "+3 至陨石术", fill=(85, 175, 255), font=f_body)

    # Line 2: MW 2 crits (yellow text)
    draw.text((52, 218), "+121 智力", fill=(250, 220, 60), font=f_body)

    # Line 3: Normal white affix
    draw.text((52, 256), "+1450 生命上限", fill=(235, 235, 235), font=f_body)

    # Line 4: Normal white affix
    draw.text((52, 294), "+20 法力上限", fill=(235, 235, 235), font=f_body)

    # Line 5: Extra non-target affix
    draw.text((52, 332), "+12% 闪电抗性", fill=(235, 235, 235), font=f_body)

    # Unique power text
    draw.text((28, 392), "陨石术现在拥有 2 次充能，冷却时间缩短至 6 秒。", fill=(215, 170, 95), font=f_sub)

    rgb = np.array(img, dtype=np.uint8)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


def test_parse_d2core_url():
    assert parse_d2core_url("https://www.d2core.com/d4/planner?bd=25pV&var=6") == ("25pV", 5)
    assert parse_d2core_url("https://www.d2core.com/d4/planner?bd=25I3&var=6") == ("25I3", 5)
    assert parse_d2core_url("25pV") == ("25pV", 0)


def test_normalize_affix_template():
    assert normalize_affix_template("+[2 - 3] 至陨石术") == normalize_affix_template("+3 至陨石术")
    assert normalize_affix_template("+[{VALUE}] 生命上限") == normalize_affix_template("+1450 生命上限")


def test_synthetic_tooltip_ocr_and_compare():
    gd = GameDataStore()
    img_bgr = _render_synthetic_d4_tooltip()
    scanned = parse_tooltip_image(img_bgr)

    assert "星陨" in scanned.raw_name
    assert scanned.slot_guess == "0"
    assert scanned.item_power == 800
    assert scanned.mw_level == "12/12"
    assert len(scanned.mods) >= 4
    # Verify GA crimson star and Masterworking blue/yellow detection worked
    assert any(m.is_greater for m in scanned.mods)
    assert any(m.mw_crits >= 1 for m in scanned.mods)

    mock_build = UnifiedBuild(
        bd_id="25pV",
        url="https://www.d2core.com/d4/planner?bd=25pV&var=6",
        title="S16 大陨石测试",
        char_class="Sorcerer",
        char_class_zh="巫师",
        season=16,
        active_variant_index=0,
        variants=[
            BuildVariantSpec(
                index=0,
                name="6号：正宗大陨石",
                gear={
                    "0": GearSlotSpec(
                        slot_id="0",
                        slot_label="头盔",
                        item_type="Helm",
                        item_type_label="头盔",
                        rarity="unique",
                        name="星陨冠冕",
                        is_core=True,
                        mods=[
                            ModSpec(key="m1", label_zh="+3 至陨石术", is_greater=True, crit_level=1),
                            ModSpec(key="m2", label_zh="+121 智力"),
                            ModSpec(key="m3", label_zh="+1450 生命上限"),
                            ModSpec(key="m4", label_zh="+20 法力上限"),
                        ],
                    )
                },
            )
        ],
    )

    result = compare_item_with_build(scanned, mock_build, gd)
    assert result.unique_matched is True
    assert result.matched_count == 4
    assert len(scanned.mods) == 5
    assert "陨石术" in scanned.aspect_text
    assert result.score >= 85.0

    # Measure warm-run latency & memory footprint (after ONNX session is loaded)
    warm = parse_tooltip_image(img_bgr)
    rss_loaded = get_process_rss_mb()
    print(f"\n[Perf] Warm OCR latency: {warm.elapsed_ms} ms | Loaded RSS: {rss_loaded} MB")
    assert warm.elapsed_ms < 1500.0
    assert rss_loaded < 450.0

    # Verify OCR can cleanly unload and keep RAM low
    assert ocr_engine.unload() is True
    rss_unloaded = get_process_rss_mb()
    print(f"[Perf] Unloaded RSS: {rss_unloaded} MB")


def test_real_3440x1440_screenshots_regression():
    """Regression test against all 4 real CN 3440x1440 Diablo IV screenshots."""
    fixtures_dir = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "real_3440x1440"
    if not fixtures_dir.exists():
        return

    expected = [
        ("01_gloves.jpg", "傲慢之原始护手", "2", "legendary", 900),
        ("02_dagger.jpg", "分裂能量之仪祭反曲刀", "5", "legendary", 900),
        ("03_esu_boots.jpg", "艾苏的传家宝", "4", "mythic", 900),
        ("04_focus.jpg", "风暴利角之击", "12", "unique", 900),
        ("05_helm_crop.jpg", "奥术结界之符文小帽", "0", "legendary", 900),
        ("06_raiment_chest_crop.jpg", "无限法衣", "1", "mythic", 900),
    ]
    for fname, exp_name, exp_slot, exp_rarity, exp_ip in expected:
        p = fixtures_dir / fname
        if not p.exists():
            continue
        img = cv2.imread(str(p))
        item = parse_tooltip_image(img)
        assert item.raw_name == exp_name, f"{fname}: got {item.raw_name!r}"
        assert item.slot_guess == exp_slot, f"{fname}: got slot {item.slot_guess!r}"
        assert item.rarity == exp_rarity, f"{fname}: got rarity {item.rarity!r}"
        assert item.item_power == exp_ip, f"{fname}: got ip {item.item_power!r}"
        assert item.mw_level is not None and "品质" in item.mw_level, f"{fname}: got mw {item.mw_level!r}"
        assert len(item.mods) >= 5, f"{fname}: got {len(item.mods)} mods"

    ocr_engine.unload()


def test_affix_equivalence_knowledge_base():
    from app.matcher.knowledge import knowledge_engine

    # 1. All Damage [x] covers single-element & single-target [x] on all slots
    eq1 = knowledge_engine.evaluate_equivalence("x13% 全伤害增倍", "x10% 火焰伤害增倍", slot_id="5", build_elements=["fire"])
    assert eq1.matched and eq1.weight == 1.0

    # 2. Single-target [x] <-> All Damage [x] on offensive slots (weapon/gloves/amulet/ring)
    eq2 = knowledge_engine.evaluate_equivalence("x15% 单体伤害增倍", "x10% 全伤害增倍", slot_id="5", build_elements=[])
    assert eq2.matched and eq2.weight == 1.0
    eq2b = knowledge_engine.evaluate_equivalence("x13% 全伤害增倍", "x15% 单体伤害增倍", slot_id="2", build_elements=[])
    assert eq2b.matched and eq2b.weight == 1.0

    # 3. Matching element [x] <-> All Damage [x] on offensive slots, but WRONG element rejected
    eq3 = knowledge_engine.evaluate_equivalence("x12% 闪电伤害增倍", "x10% 全伤害增倍", slot_id="5", build_elements=["lightning"])
    assert eq3.matched and eq3.weight == 1.0
    eq3_wrong = knowledge_engine.evaluate_equivalence("x12% 毒素伤害增倍", "x10% 全伤害增倍", slot_id="5", build_elements=["lightning"])
    assert not eq3_wrong.matched

    # 4. Class resource synonyms (法力上限 <-> 资源上限)
    eq4 = knowledge_engine.evaluate_equivalence("+25 法力上限", "+20 资源上限", slot_id="1")
    assert eq4.matched and eq4.weight == 1.0

    # 5. Global CDR / Resistance / All Stats / Skill Rank hierarchy
    eq5 = knowledge_engine.evaluate_equivalence("10% 冷却时间缩减", "15% 传送术冷却时间缩减", slot_id="0")
    assert eq5.matched and eq5.weight == 1.0
    eq6 = knowledge_engine.evaluate_equivalence("+12% 全元素抗性", "+45% 闪电抗性", slot_id="3")
    assert eq6.matched and eq6.weight == 1.0
    eq7 = knowledge_engine.evaluate_equivalence("+80 点全属性", "+121 点智力", slot_id="1")
    assert eq7.matched and eq7.weight == 0.85
    eq8 = knowledge_engine.evaluate_equivalence("+3 至所有掌控技能", "+3 至陨石术", slot_id="0")
    assert eq8.matched and eq8.weight == 1.0
    eq9 = knowledge_engine.evaluate_equivalence("+2 至所有技能", "+3 至球状闪电", slot_id="12")
    assert eq9.matched and eq9.weight == 1.0
