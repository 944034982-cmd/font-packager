#!/usr/bin/env python3
# -*- coding: utf-8 -*-
from __future__ import annotations

import glob
import io
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import streamlit as st
from PIL import Image, ImageDraw, ImageFont

import app as base


class DummyUpload(io.BytesIO):
    def __init__(self, name: str, data: bytes):
        super().__init__(data)
        self.name = name

    def getvalue(self):
        return super().getvalue()


@st.cache_data
def build_en_font_previews() -> dict[str, bytes]:
    """预先渲染每款英文字体的 200x60 缩略图，返回 label→PNG bytes"""
    previews = {}
    for label, path in base.BUILTIN_EN_FONTS.items():
        try:
            fnt = ImageFont.truetype(str(path), 36)
            img = Image.new("RGB", (280, 56), (26, 26, 26))
            draw = ImageDraw.Draw(img)
            sample = "AaBb 123"
            draw.text((12, 10), sample, font=fnt, fill=(230, 230, 230))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            previews[label] = buf.getvalue()
        except Exception:
            pass
    return previews


@st.cache_data
def build_preview_subset(source_signature, _source_uploads) -> tuple[list[DummyUpload], list[str]]:
    items = base.collect_png_uploads(_source_uploads)
    selected_uploads: list[DummyUpload] = []
    selected_chars: list[str] = []
    seen: set[int] = set()
    for name, data in items:
        cp = base.detect_codepoint(Path(name))
        if cp is None or cp in seen:
            continue
        if (0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or (0x20000 <= cp <= 0x2A6DF) or (0xF900 <= cp <= 0xFAFF):
            seen.add(cp)
            selected_chars.append(chr(cp))
            selected_uploads.append(DummyUpload(name, data))
        if len(selected_chars) >= 12:
            break

    if not selected_chars:
        return [], ["当前预览未识别到汉字素材"]

    lines: list[str] = []
    if selected_chars[:4]:
        lines.append("".join(selected_chars[:4]) + " abc 123")
    if selected_chars[4:8]:
        lines.append("".join(selected_chars[4:8]) + " ABC XYZ")
    if selected_chars[8:12]:
        lines.append("".join(selected_chars[8:12]) + " ，。！？")
    return selected_uploads, lines


def render_preview_lines(ttf_path: Path, lines: list[str]) -> Optional[Image.Image]:
    fnt = ImageFont.truetype(str(ttf_path), 56)
    lh, px, pt = 72, 28, 18
    h = pt * 2 + len(lines) * lh
    img = Image.new("RGB", (600, h), (20, 20, 20))
    draw = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        draw.text((px, pt + i * lh), line, font=fnt, fill=(235, 235, 235))
    return img


def build_fontforge_script(layers, output_ttf, font_name, family_name, full_name, postscript_name, ascent, descent, skip_simplify=False):
    layer_code = ""
    for i, (svg_dir, adv, shift_y, align_bottom, target_bottom, scale_ratio, proportional) in enumerate(layers):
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
        except Exception:
            pass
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


def run_pipeline_scaled(png_uploads, font_name, en_source, custom_en_bytes, 
                        cn_adv, cn_scale_ratio, en_adv, en_scale_ratio, punct_adv, punct_scale_ratio,
                        ascent, descent, en_shift_y, progress_cb, skip_simplify=False, trace_max_px=128):
    log: List[str] = []
    workdir = Path(tempfile.mkdtemp(prefix="font_pkg_scaled_"))
    try:
        progress_cb(5, "整理 PNG…")
        zip_dir = workdir / "zip"
        zip_dir.mkdir()
        base.materialize_png_uploads(base.collect_png_uploads(png_uploads), zip_dir)

        all_pngs = list(zip_dir.rglob("*.png"))
        log.append(f"找到 {len(all_pngs)} 个 PNG")

        progress_cb(12, "识别字符…")
        cn_pngs: Dict[int, Path] = {}
        for png in all_pngs:
            cp = base.detect_codepoint(png)
            if cp is not None and ((0x4E00 <= cp <= 0x9FFF) or (0x3400 <= cp <= 0x4DBF) or \
               (0x20000 <= cp <= 0x2A6DF) or (0xF900 <= cp <= 0xFAFF) or cp > 0x2E7F):
                cn_pngs[cp] = png

        progress_cb(20, "矢量化…")
        svg_cn = workdir / "svg_cn"
        svg_cn.mkdir()
        cn_svgs: Dict[int, Path] = {}
        total = len(cn_pngs)
        for i, (cp, png) in enumerate(cn_pngs.items()):
            if i % 20 == 0:
                progress_cb(20 + int(30 * i / max(total, 1)), f"矢量化 {i}/{total}…")
            svg = svg_cn / f"{cp:04X}.svg"
            if base.png_to_svg(png, svg, log, max_px=trace_max_px):
                cn_svgs[cp] = svg

        progress_cb(52, "提取英数字符…")
        if en_source == "custom" and custom_en_bytes:
            custom_en_path = workdir / "custom_en.ttf"
            custom_en_path.write_bytes(custom_en_bytes)
            en_font = custom_en_path
            log.append("英数: 自定义字体")
        else:
            en_font = base.BUILTIN_THIN if en_source == "thin" else base.BUILTIN_BOLD
            log.append(f"英数: {'细体' if en_source == 'thin' else '粗体'}内置")

        svg_en = workdir / "svg_en"
        en_map = base.render_font_chars_to_svg(en_font, base.ASCII_EN_RANGE, svg_en, log)
        log.append(f"英数注入 {len(en_map)} 个")

        punct_groups = base.build_punct_group_specs(punct_adv)
        punct_layers = []
        extra_patches: Dict[int, int] = {}
        for spec in punct_groups:
            svg_dir = workdir / f"svg_pt_{spec['key']}"
            group_codepoints = list(spec["codepoints"])
            remap = {cp: base.HIGH_RISK_PUNCT_PUA_MAP[cp] for cp in group_codepoints if cp in base.HIGH_RISK_PUNCT_PUA_MAP}
            group_map = base.render_font_chars_to_svg(
                base.BUILTIN_THIN,
                group_codepoints,
                svg_dir,
                log,
                canvas_size=int(spec.get("canvas_size", 512)),
                baseline_ratio=float(spec["baseline_ratio"]),
                font_px=int(spec.get("font_px", 420)),
                codepoint_remap=remap,
            )
            punct_layers.append((svg_dir, int(spec["adv"]), int(spec["shift_y"]), bool(spec.get("align_bottom", False)), int(spec.get("target_bottom", base.TARGET_BOTTOM_Y)), punct_scale_ratio, False))
            extra_patches.update({cp: remap[cp] for cp in group_map if cp in remap})

        progress_cb(62, "合并字体…")
        safe = re.sub(r"[^\w]", "", font_name) or "MyFont"
        raw_ttf = workdir / "raw.ttf"
        intermediate_ttf = workdir / "intermediate.ttf"
        final_ttf = workdir / f"{safe}.ttf"
        postscript_name = base.make_postscript_name(font_name)

        layers = [
            (svg_cn if cn_svgs else None, cn_adv, 0, False, 0, cn_scale_ratio, False),
            (svg_en, en_adv, 0, True, base.TARGET_BOTTOM_Y, en_scale_ratio, True),
            *punct_layers,
        ]
        ff = build_fontforge_script(layers, raw_ttf, safe, font_name, font_name, postscript_name, ascent, descent, skip_simplify=skip_simplify)
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write(ff)
            ffp = Path(f.name)
        try:
            r = subprocess.run(["fontforge", "-lang=py", "-script", str(ffp)], capture_output=True, text=True, timeout=2400)
            if r.returncode != 0:
                log.append(f"❌ FontForge 错误:\n{r.stderr[-300:]}")
                return None, log
        finally:
            ffp.unlink(missing_ok=True)

        progress_cb(88, "修复编码…")
        base.patch_cmap(raw_ttf, intermediate_ttf, log, extra_patches)
        base.patch_font_metadata(intermediate_ttf, final_ttf, font_name, log)
        data = final_ttf.read_bytes()
        return data, log
    except Exception as e:
        import traceback
        log.append(f"❌ {e}\n{traceback.format_exc()}")
        return None, log
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def main():
    st.set_page_config(page_title="字体封装", page_icon="✏️", layout="wide")
    # 初始化 session_state
    for _k in ("result_ttf_data", "result_poster_data", "result_icon_data",
               "result_safe_name", "result_poster_img", "result_icon_img", "result_log"):
        if _k not in st.session_state:
            st.session_state[_k] = None
    st.markdown("""
    <style>
    .block-container { padding: 3rem 1.5rem 0rem; max-width: 1400px; }
    h3 { margin-top: 0 !important; margin-bottom: 0.15rem !important; font-size: 1.15rem !important; }
    .stFileUploader label p { margin-bottom: 0; }
    .stSlider { padding-bottom: 0; margin-bottom: -8px; }
    div[data-testid="stExpander"] { margin-top: 0; }
    </style>
    """, unsafe_allow_html=True)

    st.title("✏️ 字体封装工具")
    left, right = st.columns([1, 1.2], gap="large")

    en_source = "thin"
    custom_en_bytes = None
    en_adv = 540
    en_scale = 100
    punct_adv = 420
    punct_scale = 100
    en_shift_y = -481
    ascent = 880
    descent = 120

    with left:
        st.subheader("基础设置")
        font_name = st.text_input("字体名称", value="", placeholder="请先输入字体名称", label_visibility="collapsed")
        font_name_ok = bool(font_name.strip())
        source_uploads = st.file_uploader(
            "上传 zip 素材包",
            type=["zip"],
            accept_multiple_files=False,
            label_visibility="collapsed",
            disabled=(not font_name_ok),
        )
        if not font_name_ok:
            st.caption("↑ 先填写字体名称，再上传素材")
        has_uploads = source_uploads is not None
        if has_uploads:
            with st.spinner("正在读取上传文件…"):
                source_signature = ((source_uploads.name, len(source_uploads.getvalue())),)
        else:
            source_signature = ()

        control_tabs = st.tabs(["基础调整", "高级参数"])
        with control_tabs[0]:
            roughness = st.slider("粗糙度", 64, 512, 128, 16, help="越低越平滑，越高保留原始噪点边缘")
            cn_scale = st.slider("字宽", 50, 150, 100, 1, help="调字本身的宽窄和大小")
            cn_adv = st.slider("间距", 400, 1000, 700, 10, help="调字和字之间的距离")

        with control_tabs[1]:
            # ── 英文字体：图片选择 ──
            _builtin_opts = list(base.BUILTIN_EN_FONTS.keys())
            _en_mode = st.radio(
                "英文/数字 字体来源",
                options=["内置细体", "内置粗体", "内置英文字体库", "自定义上传"],
                horizontal=True,
            )
            if _en_mode == "内置英文字体库":
                if _builtin_opts:
                    if "en_font_selected" not in st.session_state:
                        st.session_state["en_font_selected"] = _builtin_opts[0]
                    _selected_label = st.session_state["en_font_selected"]
                    st.caption(f"已选：{_selected_label}")
                    with st.expander("展开选择字体样式"):
                        _en_previews = build_en_font_previews()
                        _cols_per_row = 2
                        _rows = [_builtin_opts[i:i+_cols_per_row] for i in range(0, len(_builtin_opts), _cols_per_row)]
                        for _row_labels in _rows:
                            _cols = st.columns(len(_row_labels))
                            for _col, _lbl in zip(_cols, _row_labels):
                                with _col:
                                    if _lbl in _en_previews:
                                        st.image(_en_previews[_lbl], use_container_width=True)
                                    if st.button(_lbl.split("·")[0].strip(), key=f"en_btn_{_lbl}", use_container_width=True):
                                        st.session_state["en_font_selected"] = _lbl
                        _selected_label = st.session_state["en_font_selected"]
                    custom_en_bytes = base.BUILTIN_EN_FONTS[_selected_label].read_bytes()
                    en_source = "custom"
                else:
                    st.warning("未找到内置字体，请先检查 assets/fonts/ 目录")
                    custom_en_bytes = None
                    en_source = "thin"
            elif _en_mode == "自定义上传":
                custom_file = st.file_uploader("上传英文字体（TTF / OTF）", type=["ttf", "otf"])
                custom_en_bytes = custom_file.read() if custom_file else None
                en_source = "custom"
            else:
                en_source = "thin" if "细" in _en_mode else "bold"
                custom_en_bytes = None

            en_adv = st.slider("英文/数字间距", 300, 800, 540, 10)
            en_scale = st.slider("英文/数字大小", 50, 150, 100, 1, help="缩放英文字母和数字的字形大小")
            punct_adv = st.slider("标点间距", 200, 700, 420, 10)
            punct_scale = st.slider("标点大小", 50, 150, 100, 1, help="缩放标点符号的字形大小")
            en_shift_y = st.slider("英数上下偏移", -800, 100, -480, 10)
            c1, c2 = st.columns(2)
            ascent = c1.number_input("顶部边界", value=880, step=10)
            descent = c2.number_input("底部边界", value=120, step=10)

        package_btn = st.button("🚀 满意后点此封装完整字体", type="primary", disabled=(not has_uploads), use_container_width=True)

    with right:
        st.subheader("实时混排预览")
        result_area = st.empty()

        if has_uploads and not package_btn:
            with result_area.container():
                progress = st.progress(0, text="正在生成预览...")

                def preview_cb(pct, msg):
                    progress.progress(max(5, min(95, pct)), text=f"[预览] {msg}")

                subset_uploads, preview_lines = build_preview_subset(source_signature, source_uploads)
                en_key = en_source if en_source in ("thin", "bold", "custom") else "thin"

                data, log = run_pipeline_scaled(
                    png_uploads=subset_uploads,
                    font_name=font_name.strip() or "MyFont",
                    en_source=en_key,
                    custom_en_bytes=custom_en_bytes,
                    cn_adv=cn_adv,
                    cn_scale_ratio=cn_scale / 100.0,
                    en_adv=en_adv,
                    en_scale_ratio=en_scale / 100.0,
                    punct_adv=punct_adv,
                    punct_scale_ratio=punct_scale / 100.0,
                    ascent=int(ascent),
                    descent=int(descent),
                    en_shift_y=en_shift_y,
                    progress_cb=preview_cb,
                    skip_simplify=True,
                    trace_max_px=roughness,
                )
                progress.empty()

                if data:
                    with tempfile.NamedTemporaryFile(suffix=".ttf", delete=False) as f:
                        f.write(data)
                        tmp = Path(f.name)
                    try:
                        mixed_img = render_preview_lines(tmp, preview_lines)
                        if mixed_img:
                            st.image(mixed_img, use_container_width=True)
                    finally:
                        tmp.unlink(missing_ok=True)
                else:
                    st.error("预览生成失败，请检查日志")

        elif package_btn and has_uploads:
            with result_area.container():
                progress = st.progress(0, text="正在封装完整字体...")

                def cb(pct, msg):
                    progress.progress(pct, text=f"[完整封装] {msg}")

                en_key = en_source if en_source in ("thin", "bold", "custom") else "thin"
                data, log = run_pipeline_scaled(
                    png_uploads=source_uploads,
                    font_name=font_name.strip() or "MyFont",
                    en_source=en_key,
                    custom_en_bytes=custom_en_bytes,
                    cn_adv=cn_adv,
                    cn_scale_ratio=cn_scale / 100.0,
                    en_adv=en_adv,
                    en_scale_ratio=en_scale / 100.0,
                    punct_adv=punct_adv,
                    punct_scale_ratio=punct_scale / 100.0,
                    ascent=int(ascent),
                    descent=int(descent),
                    en_shift_y=en_shift_y,
                    progress_cb=cb,
                    skip_simplify=True,
                    trace_max_px=roughness,
                )
                progress.empty()

                if data:
                    # 英文字体路径传给海报
                    if en_key == "custom" and custom_en_bytes:
                        # 把 bytes 写成临时文件给 PIL 用
                        import tempfile as _tf
                        _en_tmp = Path(_tf.mktemp(suffix=".ttf"))
                        _en_tmp.write_bytes(custom_en_bytes)
                        _en_ttf_for_poster = _en_tmp
                    elif en_key == "thin":
                        _en_ttf_for_poster = base.BUILTIN_THIN
                        _en_tmp = None
                    else:
                        _en_ttf_for_poster = base.BUILTIN_BOLD
                        _en_tmp = None

                    with tempfile.NamedTemporaryFile(suffix=".ttf", delete=False) as f:
                        f.write(data)
                        tmp = Path(f.name)
                    try:
                        _fname = font_name.strip() or "MyFont"
                        poster_img = base.render_showcase_poster(tmp, _fname, _en_ttf_for_poster)
                        icon_img   = base.render_font_icon(tmp, _fname)
                    finally:
                        tmp.unlink(missing_ok=True)
                        if en_key == "custom" and custom_en_bytes and _en_tmp:
                            _en_tmp.unlink(missing_ok=True)

                    # 将结果存入 session_state，下载按钮不会触发重算
                    import io as _io
                    safe = re.sub(r"[^\w\u4e00-\u9fff]", "_", font_name.strip()) or "MyFont"
                    poster_buf = _io.BytesIO()
                    poster_img.save(poster_buf, format="PNG")
                    icon_buf = _io.BytesIO()
                    icon_img.save(icon_buf, format="PNG")

                    st.session_state["result_ttf_data"]    = data
                    st.session_state["result_poster_data"] = poster_buf.getvalue()
                    st.session_state["result_icon_data"]   = icon_buf.getvalue()
                    st.session_state["result_safe_name"]   = safe
                    st.session_state["result_poster_img"]  = poster_img
                    st.session_state["result_icon_img"]    = icon_img
                    st.session_state["result_log"]         = log
                else:
                    st.error("❌ 封装失败")
                    err_lines = [l for l in log if "❌" in l or "Error" in l or "error" in l or "Traceback" in l]
                    if err_lines:
                        st.code("\n".join(err_lines[-10:]))
                with st.expander("查看完整处理日志"):
                    st.code("\n".join(log))

                # 封装刚完成，直接渲染结果
                if st.session_state.get("result_ttf_data"):
                    _safe   = st.session_state["result_safe_name"]
                    _poster = st.session_state["result_poster_img"]
                    _icon   = st.session_state["result_icon_img"]
                    st.success("✅ 封装成功")
                    col_poster, col_icon = st.columns([2, 1])
                    with col_poster:
                        if _poster:
                            st.image(_poster, caption="展示海报", use_container_width=True)
                    with col_icon:
                        if _icon:
                            st.image(_icon, caption="字体 Icon", use_container_width=True)
                    # 打包成 ZIP 一次下载，避免多次点击触发 rerun
                    import io as _io2, zipfile as _zf
                    _zip_buf = _io2.BytesIO()
                    with _zf.ZipFile(_zip_buf, "w", _zf.ZIP_DEFLATED) as _z:
                        _z.writestr(f"{_safe}.ttf", st.session_state["result_ttf_data"])
                        _z.writestr(f"{_safe}_poster.png", st.session_state["result_poster_data"])
                        _z.writestr(f"{_safe}_icon.png", st.session_state["result_icon_data"])
                    st.download_button(
                        f"⬇️ 一键下载全部（TTF + 海报 + Icon）",
                        data=_zip_buf.getvalue(),
                        file_name=f"{_safe}_fonts.zip",
                        mime="application/zip",
                        use_container_width=True,
                        type="primary",
                        key="dl_all_now",
                    )

        # ── 下载后页面 rerun，从 session_state 恢复显示 ──
        elif not package_btn and st.session_state.get("result_ttf_data"):
            with result_area.container():
                _safe  = st.session_state["result_safe_name"]
                _poster = st.session_state["result_poster_img"]
                _icon   = st.session_state["result_icon_img"]
                st.success("✅ 封装成功")
                col_poster, col_icon = st.columns([2, 1])
                with col_poster:
                    if _poster:
                        st.image(_poster, caption="展示海报", use_container_width=True)
                with col_icon:
                    if _icon:
                        st.image(_icon, caption="字体 Icon", use_container_width=True)
                import io as _io3, zipfile as _zf3
                _zip_buf2 = _io3.BytesIO()
                with _zf3.ZipFile(_zip_buf2, "w", _zf3.ZIP_DEFLATED) as _z2:
                    _z2.writestr(f"{_safe}.ttf", st.session_state["result_ttf_data"])
                    _z2.writestr(f"{_safe}_poster.png", st.session_state["result_poster_data"])
                    _z2.writestr(f"{_safe}_icon.png", st.session_state["result_icon_data"])
                st.download_button(
                    f"⬇️ 一键下载全部（TTF + 海报 + Icon）",
                    data=_zip_buf2.getvalue(),
                    file_name=f"{_safe}_fonts.zip",
                    mime="application/zip",
                    use_container_width=True,
                    type="primary",
                    key="dl_all",
                )
        else:
            with result_area.container():
                st.info("← 请先上传素材，这里会自动出现预览。")


if __name__ == "__main__":
    main()
