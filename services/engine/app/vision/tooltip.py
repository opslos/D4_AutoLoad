from __future__ import annotations

import re
import time
from typing import Literal, Optional

import cv2
import numpy as np

from app.config import MAX_TOOLTIP_HEIGHT, MAX_TOOLTIP_WIDTH
from app.schemas import ScannedItem, ScannedMod
from app.vision.ocr import OcrLine, ocr_engine

# Chinese item type keywords -> normalized D4 slot_id
SLOT_KEYWORDS: list[tuple[str, str]] = [
    ("头盔", "0"),
    ("胸甲", "1"),
    ("手套", "2"),
    ("护手", "2"),
    ("裤子", "3"),
    ("靴子", "4"),
    ("护符", "8"),
    ("项链", "8"),
    ("戒指", "9"),
    ("聚能器", "12"),
    ("法器", "12"),
    ("副手", "12"),
    ("盾牌", "12"),
    ("图腾", "12"),
    ("匕首", "5"),
    ("魔杖", "5"),
    ("单手剑", "5"),
    ("单手斧", "5"),
    ("单手锤", "5"),
    ("单手镰刀", "5"),
    ("双手剑", "5"),
    ("双手斧", "5"),
    ("双手锤", "5"),
    ("双手镰刀", "5"),
    ("长柄武器", "5"),
    ("法杖", "5"),
    ("长弓", "5"),
    ("弩", "5"),
    ("战刃", "5"),
    ("长棍", "5"),
]

# Top bar / UI chrome words outside the actual item title
UI_CHROME_SKIP = (
    "角色",
    "已装备",
    "槽位幻化",
    "未选择头衔",
    "选择头衔",
    "属性与材料",
    "手部",
    "脚部",
    "头部",
    "胸部",
    "腿部",
    "主手",
    "副手",
    "颈部",
    "手指",
)

RARITY_SUBTITLE_RE = re.compile(r"(先祖|神圣)?.*(神话暗金|暗金|传奇|稀有)")
ITEM_POWER_RE = re.compile(r"(\d{3,4})\s*物品强度|物品强度\s*[:：]?\s*(\d{3,4})")
QUALITY_MW_RE = re.compile(
    r"(\d{1,2}\s*[（(][*+＋\s]*\d{1,2}[)）]\s*品质)|精造(?:等级)?\s*[:：]?\s*(\d{1,2}\s*/\s*\d{1,2})|(\d{1,2}\s*/\s*12)"
)
BASE_STAT_RE = re.compile(r"^[\d,]+\s*(护甲值?|每秒伤害)|^(每次命中伤害|每秒攻击次数)")
AFFIX_START_RE = re.compile(r"^[•·。°*]*\s*([+＋xX×]\s*\d|\d+(?:\.\d+)?%)")
NUM_VALUE_RE = re.compile(r"[+＋\-xX×]?\s*(\d+(?:,\d{3})*(?:\.\d+)?)")
STOP_SECTION_KEYWORDS = (
    "需要等级",
    "账号绑定",
    "出售价值",
    "出售价格",
    "耐久度",
    "不可交易",
    "无法修改",
    "卸除装备",
    "标记为收藏",
    "取消标记",
    "按住",
    "属性对比",
    "装备唯一",
    "仅限",
)


def locate_tooltip_crop(
    image_bgr: np.ndarray,
    cursor_rel_x: Optional[int] = None,
    cursor_rel_y: Optional[int] = None,
) -> np.ndarray:
    """
    Resolution-invariant, fast (~15ms) Diablo IV tooltip box locator.
    Works across 1080p, 2K, 3440x1440 ultrawide, 4K, and resized screenshots.
    If the image is already tightly cropped to a tooltip, returns it directly.
    """
    h, w = image_bgr.shape[:2]
    if w <= MAX_TOOLTIP_WIDTH and h <= MAX_TOOLTIP_HEIGHT and (w / max(h, 1)) < 1.15:
        return image_bgr

    # Downsample to <= 480px height for ultra-low CPU box localization
    scale = min(1.0, 480.0 / float(h))
    if scale < 1.0:
        small = cv2.resize(image_bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    else:
        small = image_bgr
    sh, sw = small.shape[:2]

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)

    # Strong vertical tooltip borders via Sobel-X
    gx = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    col_edge = (gx > 22).mean(axis=0)
    raw_peaks = np.where(col_edge > 0.28)[0]

    # Cluster nearby vertical edge peaks (keep strongest within 4px)
    peaks: list[int] = []
    for x in raw_peaks:
        ix = int(x)
        if not peaks or ix - peaks[-1] > 4:
            peaks.append(ix)
        elif col_edge[ix] > col_edge[peaks[-1]]:
            peaks[-1] = ix

    # D4 tooltip width is consistently ~34% to ~42% of monitor height regardless of aspect ratio
    min_tw = int(0.33 * sh)
    max_tw = int(0.425 * sh)
    k_close = np.ones((max(9, int(0.04 * sh)), 1), dtype=np.uint8)

    best_rect: Optional[tuple[int, int, int, int]] = None
    best_score = -999.0

    for i, x1 in enumerate(peaks):
        for x2 in peaks[i + 1 :]:
            tw = x2 - x1
            if tw < min_tw:
                continue
            if tw > max_tw:
                break

            strip_gray = gray[:, x1 + 4 : x2 - 4]
            row_dark = ((strip_gray < 78).mean(axis=1) > 0.55).astype(np.uint8).reshape(-1, 1)
            row_closed = cv2.morphologyEx(row_dark, cv2.MORPH_CLOSE, k_close).ravel().astype(bool)

            padded = np.concatenate(([False], row_closed, [False]))
            diffs = np.diff(padded.astype(np.int8))
            starts = np.where(diffs == 1)[0]
            ends = np.where(diffs == -1)[0]
            if len(starts) == 0:
                continue

            lens = ends - starts
            idx = int(np.argmax(lens))
            y1, y2, rh = int(starts[idx]), int(ends[idx]), int(lens[idx])
            if rh < int(0.42 * sh):
                continue

            # Expand slightly upward to include bright rarity header banner
            y1_exp = max(0, y1 - int(0.09 * sh))
            banner = hsv[y1_exp : min(y2, y1_exp + int(0.24 * sh)), x1 + 4 : x2 - 4]
            sat_score = float(((banner[:, :, 1] > 55) & (banner[:, :, 2] > 50)).mean())

            text_frac = float((strip_gray[y1:y2] > 110).mean())
            text_score = 1.0 if 0.03 <= text_frac <= 0.32 else 0.0
            dark_score = float((strip_gray[y1:y2] < 60).mean())
            edge_score = float(col_edge[x1] + col_edge[x2])
            right_pen = -0.6 if x2 > 0.96 * sw else 0.0

            dist_pen = 0.0
            if cursor_rel_x is not None and cursor_rel_y is not None:
                cx_s = (x1 + x2) / 2.0
                cy_s = (y1_exp + y2) / 2.0
                dx = cx_s - cursor_rel_x * scale
                dy = cy_s - cursor_rel_y * scale
                dist_pen = ((dx * dx + dy * dy) ** 0.5) / (sh * 2.5)

            score = (
                dark_score * 2.0
                + edge_score * 1.4
                + (rh / sh) * 1.2
                + min(sat_score * 2.5, 0.7)
                + text_score * 0.5
                + right_pen
                - dist_pen
            )
            if score > best_score:
                best_score = score
                best_rect = (
                    max(0, int(x1 / scale) - 4),
                    max(0, int(y1_exp / scale) - 4),
                    min(w, int(x2 / scale) + 4),
                    min(h, int(y2 / scale) + 4),
                )

    if best_rect is None:
        return image_bgr

    bx1, by1, bx2, by2 = best_rect
    return image_bgr[by1:by2, bx1:bx2].copy()


def detect_rarity_from_header(
    tooltip_bgr: np.ndarray,
) -> Literal["mythic", "unique", "legendary", "rare", "unknown"]:
    h, _ = tooltip_bgr.shape[:2]
    header = tooltip_bgr[0 : max(24, int(h * 0.18)), :]
    hsv = cv2.cvtColor(header, cv2.COLOR_BGR2HSV)
    sat_mask = (hsv[:, :, 1] > 70) & (hsv[:, :, 2] > 60)
    if int(np.count_nonzero(sat_mask)) < 40:
        return "unknown"

    hues = hsv[:, :, 0][sat_mask]
    sats = hsv[:, :, 1][sat_mask]

    purple_ratio = float(np.mean((hues >= 125) & (hues <= 165)))
    teal_ratio = float(np.mean((hues >= 70) & (hues <= 105)))  # Horadric Legendary banner
    orange_ratio = float(np.mean((hues >= 7) & (hues <= 20) & (sats >= 120)))
    unique_ratio = float(np.mean((hues >= 14) & (hues <= 27) & (sats < 135)))
    yellow_ratio = float(np.mean((hues >= 23) & (hues <= 38) & (sats >= 120)))

    scores = {
        "mythic": purple_ratio,
        "legendary": max(orange_ratio, teal_ratio),
        "unique": unique_ratio,
        "rare": yellow_ratio,
    }
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] >= 0.16 else "unknown"  # type: ignore[return-value]


def _detect_line_visual_flags(tooltip_bgr: np.ndarray, line: OcrLine) -> tuple[bool, bool, int]:
    """
    Pure CV feature detection per affix line (calibrated for S16 CN SDR 3440x1440):
    - is_greater: crimson/red or bright magenta-purple GA star icon on left of text
    - is_tempered: bright white/silver diamond or bluish anvil icon on left
    - mw_crits: text color tint (1=blue/purple MW boost, 2=yellow, 3=orange/red GA-MW)
    """
    h, w = tooltip_bgr.shape[:2]
    y1 = max(0, line.y1 - 2)
    y2 = min(h, line.y2 + 2)
    margin = max(20, int(w * 0.095))
    # Include leftmost ~4% of text box in case RapidOCR's det box absorbed the leading GA star
    overlap = max(4, int(w * 0.045))
    lx1 = max(0, line.x1 - margin)
    lx2 = min(w, line.x1 + overlap)

    is_greater = False
    is_tempered = False
    if lx2 - lx1 >= 6 and y2 - y1 >= 6:
        left_patch = tooltip_bgr[y1:y2, lx1:lx2]
        hsv_l = cv2.cvtColor(left_patch, cv2.COLOR_BGR2HSV)
        # Crimson/red/orange-red GA star OR bright violet-magenta GA/MW star
        red_star = (
            ((hsv_l[:, :, 0] <= 14) | (hsv_l[:, :, 0] >= 160))
            & (hsv_l[:, :, 1] >= 90)
            & (hsv_l[:, :, 2] >= 95)
        )
        purple_star = (
            (hsv_l[:, :, 0] >= 126)
            & (hsv_l[:, :, 0] <= 160)
            & (hsv_l[:, :, 1] >= 80)
            & (hsv_l[:, :, 2] >= 110)
        )
        if int(np.count_nonzero(red_star)) >= 8 or int(np.count_nonzero(purple_star)) >= 8:
            is_greater = True
        else:
            # Tempering anvil/ring icon (distinct bright silver-cyan or bluish badge)
            cyan_icon = (
                (hsv_l[:, :, 0] >= 90)
                & (hsv_l[:, :, 0] <= 124)
                & (hsv_l[:, :, 1] >= 75)
                & (hsv_l[:, :, 2] >= 105)
            )
            if int(np.count_nonzero(cyan_icon)) >= 8:
                is_tempered = True

    # Text color tint for Masterworking / GA highlight (skip leftmost 5% where star icon may sit)
    tx1 = min(w - 1, max(0, line.x1 + overlap))
    tx2 = min(w, line.x2)
    mw_crits = 0
    if tx2 - tx1 >= 14 and y2 - y1 >= 6:
        text_patch = tooltip_bgr[y1:y2, tx1:tx2]
        hsv_t = cv2.cvtColor(text_patch, cv2.COLOR_BGR2HSV)
        fg_vivid = (hsv_t[:, :, 2] >= 135) & (hsv_t[:, :, 1] >= 115)
        fg_count = int(np.count_nonzero(fg_vivid))
        if fg_count >= 18:
            hues = hsv_t[:, :, 0][fg_vivid]
            sats = hsv_t[:, :, 1][fg_vivid]
            purple_r = float(np.mean((hues >= 126) & (hues <= 165)))
            orange_r = float(np.mean((hues >= 4) & (hues <= 18) & (sats >= 140)))
            yellow_r = float(np.mean((hues >= 22) & (hues <= 36) & (sats >= 165)))
            blue_r = float(np.mean((hues >= 96) & (hues <= 122) & (sats >= 160)))
            if purple_r >= 0.35:
                mw_crits = 1
                is_greater = True
            elif orange_r >= 0.45:
                mw_crits = 3
            elif yellow_r >= 0.48:
                mw_crits = 2
            elif blue_r >= 0.48:
                mw_crits = 1

    return is_greater, is_tempered, mw_crits


def _extract_numeric_value(text: str) -> Optional[float]:
    m = NUM_VALUE_RE.search(text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _clean_ocr_line(txt: str) -> str:
    txt = txt.replace("（", "(").replace("）", ")").replace("：", ":").replace("×", "x")
    # Strip leading bullet dot OCR noise like '。+151点智力' -> '+151点智力'
    txt = re.sub(r"^[。•·°*]+\s*(?=[+＋xX\-0-9])", "", txt)
    return txt.strip()


def _guess_slot(text_block: str) -> tuple[Optional[str], str]:
    for kw, slot_id in SLOT_KEYWORDS:
        if kw in text_block:
            return slot_id, kw
    return None, ""


def _merge_wrapped_lines(ocr_lines: list[OcrLine]) -> list[OcrLine]:
    """Merge short wrapped continuation fragments like '- 30.0]%' back onto the previous affix line."""
    merged: list[OcrLine] = []
    for line in ocr_lines:
        txt = _clean_ocr_line(line.text)
        if not txt:
            continue
        cur = OcrLine(txt, line.score, line.x1, line.y1, line.x2, line.y2)
        if merged:
            prev = merged[-1]
            # Continuation of bracketed range e.g. prev ends with '[20.0' and cur starts with '- 30.0]%'
            if ("[" in prev.text and "]" not in prev.text) and ("]" in cur.text or cur.text.startswith("-")):
                prev.text = f"{prev.text} {cur.text}"
                prev.x2 = max(prev.x2, cur.x2)
                prev.y2 = max(prev.y2, cur.y2)
                continue
        merged.append(cur)
    return merged


def parse_tooltip_image(
    image_bgr: np.ndarray,
    cursor_rel_x: Optional[int] = None,
    cursor_rel_y: Optional[int] = None,
) -> ScannedItem:
    t0 = time.perf_counter()
    crop = locate_tooltip_crop(image_bgr, cursor_rel_x, cursor_rel_y)
    rarity = detect_rarity_from_header(crop)
    raw_ocr_lines = ocr_engine.run(crop)
    ocr_lines = _merge_wrapped_lines(raw_ocr_lines)
    raw_texts = [l.text for l in ocr_lines]

    # Locate the rarity subtitle line (e.g. '先祖赫拉迪姆传奇手套', '先祖神话暗金靴子', '先祖暗金聚能器')
    subtitle_idx = -1
    for i, l in enumerate(ocr_lines[:10]):
        if RARITY_SUBTITLE_RE.search(l.text):
            subtitle_idx = i
            if "神话" in l.text:
                rarity = "mythic"
            elif "暗金" in l.text:
                rarity = "unique"
            elif "传奇" in l.text:
                rarity = "legendary"
            elif "稀有" in l.text:
                rarity = "rare"
            break

    # Extract item name from lines immediately above subtitle (keep single CJK chars like '帽')
    title_parts: list[str] = []
    if subtitle_idx > 0:
        for l in ocr_lines[:subtitle_idx]:
            if any(ch in l.text for ch in UI_CHROME_SKIP):
                continue
            if len(l.text) <= 1 and not ("\u4e00" <= l.text <= "\u9fff"):
                continue
            title_parts.append(l.text)
    elif ocr_lines:
        for l in ocr_lines[:3]:
            if not any(ch in l.text for ch in UI_CHROME_SKIP):
                title_parts.append(l.text)
                break

    raw_name = re.sub(r"[¥￥*•·★☆\s]+$", "", "".join(title_parts)).strip()
    header_text = " ".join(raw_texts[: max(5, subtitle_idx + 2)])
    slot_guess, item_type_text = _guess_slot(header_text)

    item_power: Optional[int] = None
    mw_level: Optional[str] = None
    mods: list[ScannedMod] = []
    aspect_parts: list[str] = []

    start_idx = subtitle_idx + 1 if subtitle_idx >= 0 else 1
    in_aspect_section = False

    for line in ocr_lines[start_idx:]:
        txt = line.text
        if any(stop in txt for stop in STOP_SECTION_KEYWORDS):
            break
        if any(ch in txt for ch in UI_CHROME_SKIP):
            continue

        m_ip = ITEM_POWER_RE.search(txt)
        if m_ip:
            item_power = int(m_ip.group(1) or m_ip.group(2))
            continue

        m_mw = QUALITY_MW_RE.search(txt)
        if m_mw:
            mw_level = (m_mw.group(1) or m_mw.group(2) or m_mw.group(3) or "").replace(" ", "")
            continue

        if txt in ("已嬗变", "已变", "已嬉变") or "嬗变" in txt:
            continue

        if BASE_STAT_RE.search(txt):
            continue

        # Detect start of Aspect / Horadric Power / Unique Power section
        if (
            txt.startswith("已刻印")
            or txt.startswith("当前加成")
            or (txt.endswith(":") and not AFFIX_START_RE.match(txt))
            or (
                not AFFIX_START_RE.match(txt)
                and (len(txt) >= 14 or "。" in txt or "，" in txt or "你的" in txt or "伤害提高" in txt)
            )
        ):
            in_aspect_section = True
            aspect_parts.append(txt)
            continue

        if in_aspect_section:
            # Sockets appear below aspect (e.g. 'x28% 闪电伤害增倍'), skip flavor quotes
            if txt.startswith("“") or txt.startswith('"') or txt.startswith("-"):
                break
            aspect_parts.append(txt)
            continue

        # Only accept lines that look like real affixes (+ / x / number%)
        if not AFFIX_START_RE.match(txt):
            continue

        is_ga, is_tempered, mw_crits = _detect_line_visual_flags(crop, line)
        val = _extract_numeric_value(txt)
        mods.append(
            ScannedMod(
                raw_text=txt,
                value=val,
                is_greater=is_ga,
                is_tempered=is_tempered,
                mw_crits=mw_crits,
            )
        )

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    return ScannedItem(
        raw_name=raw_name,
        item_type_text=item_type_text,
        slot_guess=slot_guess,
        rarity=rarity,
        item_power=item_power,
        mw_level=mw_level,
        mods=mods,
        aspect_text=" ".join(aspect_parts),
        raw_lines=raw_texts,
        elapsed_ms=elapsed_ms,
    )
