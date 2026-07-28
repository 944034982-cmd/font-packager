#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import glob
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from copy import deepcopy
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import streamlit as st
from PIL import Image, ImageDraw, ImageFont

ASSETS_DIR = Path(__file__).parent / "assets"
BUILTIN_THIN = ASSETS_DIR / "SourceHanSansCN-Light.otf"
BUILTIN_BOLD = ASSETS_DIR / "SourceHanSansCN-Heavy.ttf"

# ─── 内置英文字体库 ───────────────────────────────────────────────
_FONTS_DIR = ASSETS_DIR / "fonts"
_BUNDLED_EN_FONT_SPECS = [
    ("Roboto · 现代无衬线",     "Roboto-Regular.ttf"),
    ("Montserrat · 几何圆润",   "Montserrat-Regular.ttf"),
    ("Lato · 人文无衬线",       "Lato-Regular.ttf"),
    ("Nunito · 圆润友好",       "Nunito-Regular.ttf"),
    ("Work Sans · 简洁商务",    "WorkSans-Regular.ttf"),
    ("Barlow · 窄体工业",       "Barlow-Regular.ttf"),
    ("Oswald · 拉伸黑体",       "Oswald-Regular.ttf"),
    ("Bebas Neue · 全大写海报", "BebasNeue-Regular.ttf"),
    ("Quicksand · 轻盈几何",    "Quicksand-Regular.ttf"),
    ("Merriweather · 正文衬线", "Merriweather-Regular.ttf"),
    ("Cormorant · 高雅细衬线",  "Cormorant-Regular.ttf"),
    ("Pacifico · 圆体手写",     "Pacifico-Regular.ttf"),
    ("Dancing Script · 草书",   "DancingScript-Regular.ttf"),
    ("Caveat · 手写潦草",       "Caveat-Regular.ttf"),
    ("Source Code Pro · 等宽",  "SourceCodePro-Regular.ttf"),
    ("Space Mono · 复古等宽",   "SpaceMono-Regular.ttf"),
]
BUILTIN_EN_FONTS: Dict[str, Path] = {
    label: _FONTS_DIR / fname
    for label, fname in _BUNDLED_EN_FONT_SPECS
    if (_FONTS_DIR / fname).exists()
}

BUILTIN_PUNCT_CODEPOINTS = [
    0x0020, 0x0021, 0x0022, 0x0027, 0x0028, 0x0029, 0x002C, 0x002D, 0x002E,
    0x003A, 0x003B, 0x003F, 0x0060, 0x00B4, 0x00B7,
    0x2014, 0x2018, 0x2019, 0x201C, 0x201D, 0x2026,
    0x3001, 0x3002, 0x300A, 0x300B, 0x3010, 0x3011,
    0xFF01, 0xFF08, 0xFF09, 0xFF0C, 0xFF1A, 0xFF1B, 0xFF1F,
]
# 英数只含字母和数字，标点由 PUNCT_GROUP_SPECS 单独处理
ASCII_EN_RANGE = (
    list(range(0x0030, 0x003A))   # 0-9
    + list(range(0x0041, 0x005B)) # A-Z
    + list(range(0x0061, 0x007B)) # a-z
)
HIGH_RISK_PUNCT_PUA_MAP = {
    0x2018: 0xE101,
    0x2019: 0xE102,
    0x201C: 0xE103,
    0x201D: 0xE104,
    0x2014: 0xE105,
    0x2026: 0xE106,
    0xFF01: 0xE107,
    0xFF08: 0xE108,
    0xFF09: 0xE109,
    0xFF0C: 0xE10A,
    0xFF1A: 0xE10B,
    0xFF1B: 0xE10C,
    0xFF1F: 0xE10D,
}
PUNCT_GROUP_SPECS = [
    {
        "key": "ascii_sentence",
        "label": "西文句读",
        "codepoints": [0x0021, 0x002C, 0x002E, 0x003A, 0x003B, 0x003F, 0x00B7],
        "baseline_ratio": 0.80,
        "shift_y": 0,
        "adv_delta": -20,
        "min_adv": 360,
        "font_px": 700,
        "canvas_size": 1024,
        "align_bottom": True,
    },
    {
        "key": "cjk_sentence",
        "label": "中文句读",
        "codepoints": [0x3001, 0x3002, 0xFF01, 0xFF0C, 0xFF1A, 0xFF1B, 0xFF1F],
        "baseline_ratio": 0.80,
        "shift_y": 0,
        "adv_delta": 0,
        "min_adv": 420,
        "font_px": 760,
        "canvas_size": 1024,
        "align_bottom": True,
    },
    {
        "key": "ascii_bracket",
        "label": "西文括号",
        "codepoints": [0x0028, 0x0029],
        "baseline_ratio": 0.78,
        "shift_y": 0,
        "adv_delta": -20,
        "min_adv": 360,
        "font_px": 620,
        "canvas_size": 1024,
        "align_bottom": True,
    },
    {
        "key": "cjk_bracket",
        "label": "中文括号",
        "codepoints": [0x300A, 0x300B, 0x3010, 0x3011, 0xFF08, 0xFF09],
        "baseline_ratio": 0.78,
        "shift_y": 0,
        "adv_delta": 20,
        "min_adv": 440,
        "font_px": 680,
        "canvas_size": 1024,
        "align_bottom": True,
    },
    {
        "key": "ascii_quote",
        "label": "西文引号",
        "codepoints": [0x0022, 0x0027, 0x0060, 0x00B4],
        "baseline_ratio": 0.62,
        "shift_y": -243,
        "adv_delta": -50,
        "min_adv": 340,
        "font_px": 540,
        "canvas_size": 1024,
        "align_bottom": False,
    },
    {
        "key": "cjk_quote",
        "label": "中文引号",
        "codepoints": [0x2018, 0x2019, 0x201C, 0x201D],
        "baseline_ratio": 0.62,
        "shift_y": -243,
        "adv_delta": 0,
        "min_adv": 400,
        "font_px": 620,
        "canvas_size": 1024,
        "align_bottom": False,
    },
    {
        "key": "hyphen",
        "label": "连字符",
        "codepoints": [0x002D],
        "baseline_ratio": 0.76,
        "shift_y": 0,
        "adv_delta": -40,
        "min_adv": 360,
        "font_px": 600,
        "canvas_size": 1024,
        "align_bottom": True,
    },
    {
        "key": "long",
        "label": "长标点",
        "codepoints": [0x2014, 0x2026],
        "baseline_ratio": 0.76,
        "shift_y": 0,
        "adv_delta": 100,
        "min_adv": 520,
        "font_px": 700,
        "canvas_size": 1024,
        "align_bottom": True,
    },
]

TARGET_BOTTOM_Y = 90

PREVIEW_MIXED_LINES = [
    "陌生人，abc 123！",
    "愿你有一个（测试）",
    "愿你有情人《完》",
    "终成眷属：好；吗？",
    "‘引号’“测试”",
    "破折号—省略号…",
]
PREVIEW_AUDIT_LINES = [
    "abcjpqy 0123456789",
    "!?.,;:  ，。：；！？、·",
    "()（） 《》 【】",
    "''\"\"  ‘’“”",
    "- — …",
]
PREVIEW_EN_LINES = ["AaBbCcDdEe FfGg", "HhIiJjKkLlMm Nn", "0123456789 !?.,;:"]


def detect_codepoint(path: Path) -> Optional[int]:
    stem = path.stem.strip()
    for pat in [r"^[Uu]([0-9A-Fa-f]{4,6})$",
                r"^[Uu][Nn][Ii]([0-9A-Fa-f]{4,6})$",
                r"^([0-9A-Fa-f]{4,6})$"]:
        m = re.match(pat, stem)
        if m:
            return int(m.group(1), 16)
    for pat in [r"^(?:ascii|cjk|punct|cp)_([0-9A-Fa-f]{4,6})$",
                r"^digit_(\d)$", r"^(?:upper|lower)_([A-Za-z])$"]:
        m = re.match(pat, stem)
        if m:
            return ord(m.group(1)) if len(m.group(1)) == 1 else int(m.group(1), 16)
    if len(stem) == 1:
        return ord(stem)
    for ch in stem:
        if ord(ch) > 127:
            return ord(ch)
    return None


TRACE_MAX_PX = 128

def png_to_svg(png_path: Path, svg_path: Path, log: List[str], max_px: int = TRACE_MAX_PX,
               potrace_opts: Optional[List[str]] = None) -> bool:
    _ = svg_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(suffix=".bmp", delete=False) as f:
        bmp = Path(f.name)
    try:
        img = Image.open(png_path).convert("1")
        w, h = img.size
        if max(w, h) > max_px:
            ratio = max_px / max(w, h)
            img = img.resize((int(w * ratio), int(h * ratio)), Image.LANCZOS)
            img = img.point(lambda p: 0 if p < 200 else 255, mode="1")
        _ = img.save(bmp)
        extra = potrace_opts or ["-O", "5"]
        r = subprocess.run(["potrace", str(bmp), "-s", "-o", str(svg_path)] + extra,
                           capture_output=True, text=True)
        if r.returncode != 0:
            log.append(f"  [potrace 错误] {png_path.name}: {r.stderr[:100]}")
            return False
        return True
    except Exception as e:
        log.append(f"  [失败] {png_path.name}: {e}")
        return False
    finally:
        if bmp.exists():
            bmp.unlink()


def extract_svgs_from_font(font_path: Path, codepoints: List[int],
                            svg_dir: Path, log: List[str]) -> Dict[int, Path]:
    _ = svg_dir.mkdir(parents=True, exist_ok=True)
    cps_json = json.dumps([f"{cp:04X}" for cp in codepoints])
    script = f"""
import fontforge, json, os
font = fontforge.open({str(font_path)!r})
for cp_hex in json.loads({cps_json!r}):
    cp = int(cp_hex, 16)
    try:
        font[cp].export(os.path.join({str(svg_dir)!r}, cp_hex + '.svg'))
    except Exception:
        pass
font.close()
"""
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        _ = f.write(script)
        tmp = Path(f.name)
    try:
        _ = subprocess.run(["fontforge", "-lang=py", "-script", str(tmp)],
                       capture_output=True, text=True)
    except Exception as e:
        log.append(f"  [extract_svgs 失败] {e}")
    finally:
        _ = tmp.unlink(missing_ok=True)
    return {cp: (svg_dir / f"{cp:04X}.svg")
            for cp in codepoints
            if (svg_dir / f"{cp:04X}.svg").exists() and
               (svg_dir / f"{cp:04X}.svg").stat().st_size > 50}


def render_font_chars_to_svg(
    font_path: Path,
    codepoints: List[int],
    svg_dir: Path,
    log: List[str],
    *,
    canvas_size: int = 512,
    font_px: int = 420,
    baseline_ratio: float = 0.78,
    codepoint_remap: Optional[Dict[int, int]] = None,
) -> Dict[int, Path]:
    _ = svg_dir.mkdir(parents=True, exist_ok=True)
    codepoint_remap = codepoint_remap or {}
    try:
        preview_font = ImageFont.truetype(str(font_path), font_px)
    except Exception as e:
        log.append(f"  [字体渲染失败] {font_path.name}: {e}")
        return {}

    mapping: Dict[int, Path] = {}
    baseline_y = int(canvas_size * baseline_ratio)

    for cp in codepoints:
        ch = chr(cp)
        try:
            img = Image.new("L", (canvas_size, canvas_size), 255)
            draw = ImageDraw.Draw(img)
            bbox = draw.textbbox((0, baseline_y), ch, font=preview_font, anchor="ls")
            if not bbox:
                continue
            w = bbox[2] - bbox[0]
            h = bbox[3] - bbox[1]
            if w <= 0 or h <= 0:
                continue
            x = (canvas_size - w) / 2 - bbox[0]
            _ = draw.text((x, baseline_y), ch, font=preview_font, fill=0, anchor="ls")
            bmp_png = svg_dir / f"{cp:04X}.png"
            out_cp = codepoint_remap.get(cp, cp)
            svg_path = svg_dir / f"{out_cp:04X}.svg"
            img = img.point(lambda p: 0 if p < 200 else 255, mode="1")
            img.save(bmp_png)
            if png_to_svg(bmp_png, svg_path, log):
                mapping[cp] = svg_path
            _ = bmp_png.unlink(missing_ok=True)
        except Exception as e:
            log.append(f"  [字符渲染失败] U+{cp:04X}: {e}")
    return mapping


def export_font_svgs_with_remap(
    font_path: Path,
    codepoints: List[int],
    svg_dir: Path,
    log: List[str],
    codepoint_remap: Optional[Dict[int, int]] = None,
) -> Dict[int, Path]:
    codepoint_remap = codepoint_remap or {}
    raw_dir = svg_dir / "_raw"
    raw_map = extract_svgs_from_font(font_path, codepoints, raw_dir, log)
    _ = svg_dir.mkdir(parents=True, exist_ok=True)
    mapping: Dict[int, Path] = {}
    for cp, src in raw_map.items():
        out_cp = codepoint_remap.get(cp, cp)
        dst = svg_dir / f"{out_cp:04X}.svg"
        try:
            _ = shutil.copy2(src, dst)
            mapping[cp] = dst
        except Exception as e:
            log.append(f"  [SVG 复制失败] U+{cp:04X}: {e}")
    _ = shutil.rmtree(raw_dir, ignore_errors=True)
    return mapping


def build_punct_group_specs(base_adv: int) -> List[Dict[str, object]]:
    groups: List[Dict[str, object]] = []
    for spec in PUNCT_GROUP_SPECS:
        adv = max(int(base_adv) + int(spec["adv_delta"]), int(spec["min_adv"]))
        groups.append({**spec, "adv": adv, "target_bottom": TARGET_BOTTOM_Y})
    return groups


def make_postscript_name(font_name: str) -> str:
    try:
        from pypinyin import lazy_pinyin, Style
        pinyin_list = lazy_pinyin(font_name, style=Style.NORMAL)
        safe_name = "".join(word.capitalize() for word in pinyin_list)
        safe_name = re.sub(r"[^A-Za-z0-9-]", "", safe_name)
    except ImportError:
        ascii_only = re.sub(r"[^A-Za-z0-9-]", "", font_name)
        if ascii_only:
            return ascii_only[:63]
        pieces: List[str] = []
        for ch in font_name.strip():
            if re.match(r"[A-Za-z0-9-]", ch):
                pieces.append(ch)
            elif ch.isspace():
                continue
            else:
                pieces.append(f"U{ord(ch):04X}")
        safe_name = "".join(pieces)

    postscript_name = safe_name or "FontPackagerRegular"
    if not postscript_name[0].isalpha():
        postscript_name = f"Font{postscript_name}"
    return postscript_name[:63]


def build_fontforge_script(layers, output_ttf, font_name, family_name, full_name, postscript_name, ascent, descent, skip_simplify=False):
    layer_code = ""
    for i, layer in enumerate(layers):
        if len(layer) == 7:
            svg_dir, adv, shift_y, align_bottom, target_bottom, scale_ratio, proportional = layer
        else:
            svg_dir, adv, shift_y, align_bottom, target_bottom, proportional = layer
            scale_ratio = 1.0
        if not svg_dir:
            continue
        layer_code += f"""
def _layer_{i}():
    for svg in sorted(glob.glob(os.path.join({str(svg_dir)!r}, '*.svg'))):
        try:
            cp = int(os.path.basename(svg).replace('.svg',''), 16)
            g = font.createChar(cp)
            g.importOutlines(svg)
            if {scale_ratio} != 1.0:
                bb = g.boundingBox()
                cx = (bb[0] + bb[2]) / 2
                cy = (bb[1] + bb[3]) / 2
                g.transform([1, 0, 0, 1, -cx, -cy])
                g.transform([{scale_ratio}, 0, 0, {scale_ratio}, 0, 0])
                g.transform([1, 0, 0, 1, cx, cy])
            bb = g.boundingBox()
            if bb[2] > bb[0]:
                if {align_bottom}:
                    g.transform([1,0,0,1,0,{target_bottom}-bb[1]+({shift_y})])
                elif {shift_y}:
                    g.transform([1,0,0,1,0,{shift_y}])
                bb2 = g.boundingBox()
                width = {adv}
                if {proportional}:
                    glyph_w = bb2[2] - bb2[0]
                    side_pad = max(36, int({adv} * 0.12))
                    width = int(max(min({adv} * 1.15, glyph_w + side_pad * 2), {adv} * 0.35))
                g.transform([1,0,0,1,width/2-(bb2[0]+bb2[2])/2,0])
                g.width = width
            else:
                g.width = {adv}
            if not {skip_simplify}: g.simplify(); g.removeOverlap(); g.round()
        except Exception: pass
_layer_{i}()
"""
    return f"""import fontforge, os, glob
font = fontforge.font()
font.fontname = {postscript_name!r}
font.familyname = {family_name!r}
font.fullname = {full_name!r}
font.em = 1000
font.ascent = {ascent}
font.descent = {descent}

{layer_code}
font.createChar(0x20,'space').width = 500
font.generate({str(output_ttf)!r})
"""


def patch_font_metadata(font_path: Path, output_path: Path, family_name: str, log: List[str]) -> None:
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        _ = shutil.copy2(font_path, output_path)
        return

    safe_ps = make_postscript_name(family_name)
    safe_family = family_name
    full_name = family_name
    safe_full_name = family_name
    style_name = "Regular"
    unique_name = f"FontPackager: {family_name}: 2026"
    safe_unique_name = f"FontPackager: {safe_ps}: 2026"

    try:
        font = TTFont(font_path)
        name_table = font["name"]
        name_table.names = []

        def _set_name(name_id: int, value: str):
            # platformID=3 (Windows) Unicode — 完整支持中文，macOS/PS 均可识别
            name_table.setName(value, name_id, 3, 1, 0x409)
            name_table.setName(value, name_id, 3, 1, 0x804)

        def _set_ascii_name(name_id: int, value: str):
            # platformID=1 (Mac) 只写纯 ASCII，避免 Mac Roman 编码乱码
            name_table.setName(value, name_id, 1, 0, 0)
            name_table.setName(value, name_id, 3, 1, 0x409)
            name_table.setName(value, name_id, 3, 1, 0x804)

        _set_name(1, family_name)           # Family Name（中文）
        _set_ascii_name(2, style_name)      # Subfamily (Regular)
        _set_name(3, unique_name)           # Unique ID
        _set_name(4, full_name)             # Full Name（中文）
        _set_ascii_name(6, safe_ps)         # PostScript Name（纯ASCII，必须）
        _set_name(16, family_name)          # Preferred Family（中文）
        _set_ascii_name(17, style_name)     # Preferred Subfamily

        font.save(output_path)
        log.append(f"  metadata 修复: family={family_name} ps={safe_ps}")
    except Exception as e:
        log.append(f"  metadata 修复失败: {e}")
        _ = shutil.copy2(font_path, output_path)


def patch_cmap(font_path: Path, output_path: Path, log: List[str], extra_sources: Optional[Dict[int, int]] = None) -> None:
    try:
        from fontTools.ttLib import TTFont
    except ImportError:
        _ = shutil.copy2(font_path, output_path)
        return
    pairs = [
        (0x2018,0x0027), (0x2019,0x0027),
        (0x201C,0x0022), (0x201D,0x0022),
        (0x2014,0x002D), (0x2026,0x002E),
        (0xFF0C,0x002C), (0xFF01,0x0021), (0xFF08,0x0028),
        (0xFF09,0x0029), (0xFF1A,0x003A), (0xFF1B,0x003B), (0xFF1F,0x003F)
    ]
    extra_sources = extra_sources or {}
    try:
        font = TTFont(font_path)
        cmaps = [t for t in font["cmap"].tables if t.isUnicode()]
        go = list(font.getGlyphOrder())
        glyf = font.get("glyf")
        hmtx = font["hmtx"].metrics
        n = 0
        for fcp, acp in pairs:
            source_cp = extra_sources.get(fcp, acp)
            ag = next((t.cmap[source_cp] for t in cmaps if source_cp in t.cmap), None)
            if not ag: continue
            fg = next((t.cmap[fcp] for t in cmaps if fcp in t.cmap), None)
            if fg and fg != ag: continue
            nn = f"uni{fcp:04X}_copy"
            if glyf and ag in glyf: glyf[nn] = deepcopy(glyf[ag])
            hmtx[nn] = hmtx.get(ag, (500, 0))
            if nn not in go: go.append(nn)
            for t in cmaps: t.cmap[fcp] = nn
            n += 1
        _ = font.setGlyphOrder(go)
        if "maxp" in font: font["maxp"].numGlyphs = len(go)
        _ = font.save(output_path)
        log.append(f"  cmap 修复 {n} 个全角标点")
    except Exception as e:
        log.append(f"  cmap patch 失败: {e}")
        _ = shutil.copy2(font_path, output_path)


def render_preview(ttf_path: Path) -> Tuple[Optional[Image.Image], Optional[Image.Image], Optional[Image.Image]]:
    fnt = ImageFont.truetype(str(ttf_path), 56)
    lh, px, pt = 72, 28, 18

    def make_img(lines):
        h = pt * 2 + len(lines) * lh
        img = Image.new("RGB", (600, h), (20, 20, 20))
        draw = ImageDraw.Draw(img)
        for i, line in enumerate(lines):
            _ = draw.text((px, pt + i * lh), line, font=fnt, fill=(235, 235, 235))
        return img

    return make_img(PREVIEW_MIXED_LINES), make_img(PREVIEW_AUDIT_LINES), make_img(PREVIEW_EN_LINES)


def render_showcase_poster(ttf_path: Path, font_name: str,
                           en_ttf_path: Optional[Path] = None) -> Image.Image:
    """生成 1080×1440 竖版字体展示海报：再别康桥前4句 + 1句英文 + 字体名"""
    W, H = 1080, 1440
    BG = (8, 8, 8)
    FG = (240, 240, 240)
    DIM = (120, 120, 120)

    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    base = W / 1080
    pad = int(90 * base)

    try:
        f_poem = ImageFont.truetype(str(ttf_path), int(80 * base))
        f_name = ImageFont.truetype(str(ttf_path), int(88 * base))
    except Exception:
        f_poem = f_name = ImageFont.load_default()

    _en_src = str(en_ttf_path) if en_ttf_path and Path(en_ttf_path).exists() else str(BUILTIN_THIN)
    try:
        f_en = ImageFont.truetype(_en_src, int(44 * base))
    except Exception:
        f_en = ImageFont.load_default()

    # 四句诗
    poem = [
        "轻轻的我走了，",
        "正如我轻轻的来；",
        "我轻轻的招手，",
        "作别西天的云彩。",
    ]
    line_h = int(116 * base)
    y = int(H * 0.10)
    for line in poem:
        draw.text((pad, y), line, font=f_poem, fill=FG)
        y += line_h

    # 英文一句
    y += int(60 * base)
    draw.text((pad, y), "Softly I take my leave,", font=f_en, fill=DIM)

    # 分割线
    line_y = int(H * 0.72)
    draw.line([(pad, line_y), (W - pad, line_y)], fill=(55, 55, 55), width=1)

    # 字体名（用字体本身渲染）
    name_y = line_y + int(56 * base)
    draw.text((pad, name_y), font_name, font=f_name, fill=FG)

    return img


def render_font_icon(ttf_path: Path, font_name: str,
                    font_size: int = 110, padding: int = 16) -> Image.Image:
    """生成 456×216 圆角透明 PNG 字体 icon，背景 #1A1A1A"""
    W, H, R = 456, 216, 35
    BG = (26, 26, 26)
    FG = (240, 240, 240)

    # 透明底图 + 圆角矩形
    img  = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rect = Image.new("RGBA", (W, H), (*BG, 255))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], radius=R, fill=255)
    img.paste(rect, mask=mask)

    draw = ImageDraw.Draw(img)
    try:
        fnt = ImageFont.truetype(str(ttf_path), font_size)
    except Exception:
        fnt = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), font_name, font=fnt)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    # 内边距限制：字过宽时等比缩小
    max_w = W - padding * 2
    max_h = H - padding * 2
    if tw > max_w or th > max_h:
        scale = min(max_w / max(tw, 1), max_h / max(th, 1))
        new_size = max(8, int(font_size * scale))
        try:
            fnt = ImageFont.truetype(str(ttf_path), new_size)
        except Exception:
            pass
        bbox = draw.textbbox((0, 0), font_name, font=fnt)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
    draw.text(((W - tw) / 2 - bbox[0], (H - th) / 2 - bbox[1]), font_name, font=fnt, fill=FG)

    return img


def collect_png_uploads(uploads) -> List[Tuple[str, bytes]]:
    items: List[Tuple[str, bytes]] = []
    if uploads is None:
        normalized_uploads = []
    elif hasattr(uploads, "getvalue"):
        normalized_uploads = [uploads]
    else:
        normalized_uploads = uploads

    for uploaded_file in normalized_uploads:
        if not uploaded_file or not hasattr(uploaded_file, "getvalue"):
            continue
        name = getattr(uploaded_file, "name", "") or "upload"
        lower_name = name.lower()
        data = uploaded_file.getvalue()
        if lower_name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                for info in zf.infolist():
                    raw = info.filename
                    if not (info.flag_bits & 0x800):
                        try:
                            raw = info.filename.encode("cp437").decode("utf-8")
                        except Exception:
                            try:
                                raw = info.filename.encode("cp437").decode("gbk")
                            except Exception:
                                pass
                    # 跳过 macOS __MACOSX 目录和 ._ 前缀的元数据文件
                    if "__MACOSX" in raw or Path(raw).name.startswith("._"):
                        continue
                    fname = Path(raw).name
                    if fname.lower().endswith(".png"):
                        items.append((fname, zf.read(info)))
        elif lower_name.endswith(".png"):
            items.append((name, data))
    return items


def materialize_png_uploads(png_uploads: List[Tuple[str, bytes]], target_dir: Path) -> List[Path]:
    written: List[Path] = []
    for raw_name, data in png_uploads:
        normalized = str(raw_name).replace("\\", "/")
        parts = [Path(part).name for part in Path(normalized).parts if part not in ("", ".", "..")]
        if not parts:
            parts = ["upload.png"]
        target = target_dir.joinpath(*parts)
        target = target.with_name(target.name or "upload.png")
        stem = target.stem or "upload"
        suffix = target.suffix or ".png"
        index = 2
        while target.exists():
            target = target.with_name(f"{stem}_{index}{suffix}")
            index += 1
        _ = target.parent.mkdir(parents=True, exist_ok=True)
        _ = target.write_bytes(data)
        written.append(target)
    return written


def run_pipeline(png_uploads, font_name, en_source, custom_en_bytes, cn_adv, en_adv, punct_adv,
                 ascent, descent, en_shift_y, progress_cb):
    log: List[str] = []
    workdir = Path(tempfile.mkdtemp(prefix="font_pkg_"))
    try:
        zip_dir = workdir / "zip"
        _ = zip_dir.mkdir()
        _ = progress_cb(5, "整理 PNG…")
        _ = materialize_png_uploads(collect_png_uploads(png_uploads), zip_dir)

        all_pngs = list(zip_dir.rglob("*.png"))
        _ = log.append(f"找到 {len(all_pngs)} 个 PNG")

        _ = progress_cb(12, "识别字符…")
        cn_pngs: Dict[int, Path] = {}
        skip: List[str] = []
        for png in all_pngs:
            cp = detect_codepoint(png)
            if cp is None:
                _ = skip.append(png.name)
                continue
            if (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or \
               (0x20000 <= cp <= 0x2A6DF) or (0xF900 <= cp <= 0xFAFF) or cp > 0x2E7F:
                cn_pngs[cp] = png

        _ = log.append(f"汉字 {len(cn_pngs)} 个" + (f" | 跳过 {len(skip)} 个" if skip else ""))
        if skip:
            _ = log.append(f"⚠️ 无法识别: {', '.join(skip[:10])}")

        _ = progress_cb(20, "矢量化…")
        svg_cn = workdir / "svg_cn"
        _ = svg_cn.mkdir()
        cn_svgs: Dict[int, Path] = {}
        failed = []
        total = len(cn_pngs)
        for i, (cp, png) in enumerate(cn_pngs.items()):
            if i % 20 == 0:
                _ = progress_cb(20 + int(30 * i / max(total, 1)), f"矢量化 {i}/{total}…")
            svg = svg_cn / f"{cp:04X}.svg"
            if png_to_svg(png, svg, log):
                cn_svgs[cp] = svg
            else:
                _ = failed.append(chr(cp) if cp < 0x10000 else f"U+{cp:04X}")

        _ = log.append(f"SVG 成功 {len(cn_svgs)} | 失败 {len(failed)}")
        if failed:
            _ = log.append(f"❌ 失败: {', '.join(failed[:20])}")

        _ = progress_cb(52, "提取英数字符…")
        if en_source == "custom" and custom_en_bytes:
            custom_en_path = workdir / "custom_en.ttf"
            _ = custom_en_path.write_bytes(custom_en_bytes)
            en_font = custom_en_path
            _ = log.append("英数: 自定义字体")
        else:
            en_font = BUILTIN_THIN if en_source == "thin" else BUILTIN_BOLD
            _ = log.append(f"英数: {'细体' if en_source == 'thin' else '粗体'}内置")

        svg_en = workdir / "svg_en"
        en_map = render_font_chars_to_svg(en_font, ASCII_EN_RANGE, svg_en, log)
        _ = log.append(f"英数注入 {len(en_map)} 个")
        en_layer = (svg_en, en_adv, 0, True, TARGET_BOTTOM_Y)

        punct_groups = build_punct_group_specs(punct_adv)
        punct_layers = []
        extra_patches: Dict[int, int] = {}
        total_punct = 0
        for spec in punct_groups:
            svg_dir = workdir / f"svg_pt_{spec['key']}"
            group_codepoints = list(spec["codepoints"])
            remap = {cp: HIGH_RISK_PUNCT_PUA_MAP[cp] for cp in group_codepoints if cp in HIGH_RISK_PUNCT_PUA_MAP}
            group_map = render_font_chars_to_svg(
                BUILTIN_THIN,
                group_codepoints,
                svg_dir,
                log,
                canvas_size=int(spec.get("canvas_size", 512)),
                baseline_ratio=float(spec["baseline_ratio"]),
                font_px=int(spec.get("font_px", 420)),
                codepoint_remap=remap,
            )
            total_punct += len(group_map)
            punct_layers.append((svg_dir, int(spec["adv"]), int(spec["shift_y"]), bool(spec.get("align_bottom", False)), int(spec.get("target_bottom", TARGET_BOTTOM_Y))))
            extra_patches.update({cp: remap[cp] for cp in group_map if cp in remap})
            _ = log.append(f"标点[{spec['label']}] {len(group_map)} 个 adv={spec['adv']} shift={spec['shift_y']}")
        _ = log.append(f"标点注入 {total_punct} 个")

        _ = progress_cb(62, "合并字体…")
        safe = re.sub(r"[^\w]", "", font_name) or "MyFont"
        raw_ttf = workdir / "raw.ttf"
        intermediate_ttf = workdir / "intermediate.ttf"
        final_ttf = workdir / f"{safe}.ttf"

        postscript_name = make_postscript_name(font_name)

        layers = [
            (svg_cn if cn_svgs else None, cn_adv, 0, False, 0),
            en_layer,
            *punct_layers,
        ]
        ff = build_fontforge_script(
            layers, raw_ttf, safe, font_name, font_name, postscript_name, ascent, descent
        )
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            _ = f.write(ff)
            ffp = Path(f.name)
        try:
            r = subprocess.run(["fontforge", "-lang=py", "-script", str(ffp)],
                               capture_output=True, text=True, timeout=900)
            if r.returncode != 0:
                _ = log.append(f"❌ FontForge 错误:\n{r.stderr[-300:]}")
                return None, log
            _ = log.append("FontForge 完成")
        finally:
            _ = ffp.unlink(missing_ok=True)

        _ = progress_cb(88, "修复编码…")
        _ = patch_cmap(raw_ttf, intermediate_ttf, log, extra_patches)
        _ = patch_font_metadata(intermediate_ttf, final_ttf, font_name, log)

        data = final_ttf.read_bytes()
        _ = log.append(f"✅ 完成  {len(data)//1024} KB")
        return data, log
    except Exception as e:
        import traceback
        _ = log.append(f"❌ {e}\n{traceback.format_exc()}")
        return None, log
    finally:
        _ = shutil.rmtree(workdir, ignore_errors=True)


# ─────────── UI ───────────

def main():
    _ = st.set_page_config(page_title="字体封装", page_icon="✏️", layout="wide")

    _ = st.markdown("""
    <style>
    /* 收窄侧边距，让内容更紧凑 */
    .block-container { padding: 1.5rem 2rem 1rem; max-width: 1100px; }
    /* section 标题间距 */
    h3 { margin-top: 0 !important; margin-bottom: 0.3rem !important; }
    /* 隐藏 file_uploader 的大段说明文字 */
    .stFileUploader label p { margin-bottom: 0; }
    </style>
    """, unsafe_allow_html=True)

    _ = st.title("✏️ 字体封装工具")

    # ─── 主区：左右两栏 ───
    left, right = st.columns([1, 1], gap="large")

    with left:
        _ = st.subheader("设置")

        font_name = st.text_input("字体名称", value="我的字体", label_visibility="visible")

        source_uploads = st.file_uploader(
            "上传 zip 素材包",
            type=["zip"],
            accept_multiple_files=False,
            key="source_uploads",
            help="只支持上传 zip 包，请先把所有 PNG 打包成一个 zip",
        )
        has_uploads = source_uploads is not None
        if has_uploads:
            _ = st.caption(f"已选择：{source_uploads.name}")


        en_source = st.radio(
            "英文 / 数字",
            options=["内置细体", "内置粗体", "自定义字体"],
            horizontal=True,
        )
        if en_source == "自定义字体":
            custom_file = st.file_uploader(
                "上传英文字体（TTF / OTF）",
                type=["ttf", "otf"],
                key="custom_en",
                help="请确认字体为开源免费可商用授权，如 Inter、Roboto、Noto Sans 等",
            )
            _ = st.caption("⚠️ 请使用开源免费可商用字体，如 Inter / Roboto / Noto Sans")
            custom_en_bytes = custom_file.read() if custom_file else None
        else:
            custom_en_bytes = None

        with st.expander("高级参数"):
            c1, c2, c3 = st.columns(3)
            cn_adv    = c1.number_input("汉字字宽",   value=700, step=10)
            en_adv    = c2.number_input("英数字宽",   value=540, step=10)
            punct_adv = c3.number_input("标点字宽",   value=420, step=10)
            c4, c5, c6 = st.columns(3)
            ascent    = c4.number_input("上升线",     value=880, step=10)
            descent   = c5.number_input("下降线",     value=120, step=10)
            en_shift_y= c6.number_input("英数垂直偏移", value=-481, step=10)

        go = st.button("🚀  开始封装", type="primary",
                       disabled=(not has_uploads), use_container_width=True)
        if not has_uploads:
            _ = st.caption("↑ 可上传 zip、多选 PNG，或直接上传文件夹")

    with right:
        _ = st.subheader("结果")
        result_area = st.empty()

        if go and has_uploads:
            with result_area.container():
                progress = st.progress(0, text="准备中…")

                def cb(pct, msg):
                    _ = progress.progress(pct, text=msg)

                en_key = "thin" if "细" in en_source else ("bold" if "粗" in en_source else "custom")
                data, log = run_pipeline(
                    png_uploads=source_uploads,
                    font_name=font_name.strip() or "MyFont",
                    en_source=en_key,
                    custom_en_bytes=custom_en_bytes,
                    cn_adv=int(cn_adv), en_adv=int(en_adv), punct_adv=int(punct_adv),
                    ascent=int(ascent), descent=int(descent), en_shift_y=int(en_shift_y),
                    progress_cb=cb,
                )
                _ = progress.progress(100, text="完成")

                if data:
                    _ = st.success("✅ 封装成功")

                    with tempfile.NamedTemporaryFile(suffix=".ttf", delete=False) as f:
                        f.write(data)
                        tmp = Path(f.name)
                    mixed_img, audit_img, en_img = None, None, None
                    try:
                        mixed_img, audit_img, en_img = render_preview(tmp)
                    except Exception as _e:
                        _ = st.caption(f"预览渲染失败: {_e}")
                    finally:
                        tmp.unlink(missing_ok=True)

                    if mixed_img or audit_img or en_img:
                        t1, t2, t3 = st.tabs(["混排预览", "符号审查", "英数预览"])
                        with t1:
                            if mixed_img:
                                _ = st.image(mixed_img, use_container_width=True)
                        with t2:
                            if audit_img:
                                _ = st.image(audit_img, use_container_width=True)
                        with t3:
                            if en_img:
                                _ = st.image(en_img, use_container_width=True)

                    safe = re.sub(r"[^\w\u4e00-\u9fff]", "_", font_name.strip()) or "MyFont"
                    _ = st.download_button(
                        f"⬇️  下载 {safe}.ttf",
                        data=data, file_name=f"{safe}.ttf",
                        mime="font/ttf", use_container_width=True, type="primary",
                    )
                else:
                    _ = st.error("❌ 封装失败")

                with st.expander("处理日志", expanded=not data):
                    _ = st.code("\n".join(log), language="")

        else:
            with result_area.container():
                _ = st.info("封装完成后，预览和下载将在这里显示")


if __name__ == "__main__":
    main()
