#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
技术标通用 Word (.docx) 合成引擎（支持 template 原样模式 与 dark-bid 暗标定制模式）。

核心能力：
1. template 模式：100% 字节原样保留模板 styles.xml 与 numbering.xml，仅引用原生 styleId，绝不新建样式或内联覆盖；
2. dark-bid 模式：支持内置预设（strict-dark / cn-standard-dark）及 --config <format.json>，重写样式、1-7级多级列表、页面边距，并清除页眉/页脚/批注/作者元数据、按需全篇去空格与图片黑白灰度化；
3. 支持 <!-- pagebreak --> 显式分页、仅 H1 与附表/附录分页、Markdown 表格（支持 <br> 软换行表头）、常见位图格式自适应居中排版。
"""

import argparse
import io
import json
import os
import re
import sys
import zipfile
from lxml import etree
from PIL import Image

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC_NS = "http://schemas.openxmlformats.org/drawingml/2006/picture"
REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_NS = "http://www.w3.org/XML/1998/namespace"

NS = {"w": W_NS}

HEADING_RE = re.compile(r"^(#{1,7})\s+(.+)$")
IMG_RE = re.compile(r"^!\[(.*?)\]\((.+?)\)$")
TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{0,}:?\s*$")
PAGEBREAK_COMMENT_RE = re.compile(r"^<!--\s*pagebreak\s*-->$", re.IGNORECASE)
BR_SPLIT_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)

_LOCAL_TPL = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "resources", "default-template.docx")
)
_OUTLINE_TPL = os.path.abspath(
    os.path.join(
        os.path.dirname(__file__),
        "..",
        "..",
        "tech-bid-outline",
        "resources",
        "default-template.docx",
    )
)
DEFAULT_TEMPLATE_REL = _LOCAL_TPL if os.path.exists(_LOCAL_TPL) else _OUTLINE_TPL

PRESETS = {
    "strict-dark": {
        "page_width_cm": 21.0,
        "page_height_cm": 29.7,
        "margin_top_cm": 3.0,
        "margin_bottom_cm": 3.0,
        "margin_left_cm": 2.0,
        "margin_right_cm": 2.0,
        "font_family": "宋体",
        "font_size_pt": 14.0,
        "table_font_size_pt": 10.5,
        "color": "000000",
        "line_spacing_pt": 25.0,
        "line_rule": "exact",
        "body_first_line_chars": 200,
        "strip_spaces": True,
        "remove_headers_footers": True,
        "scrub_metadata": True,
        "ensure_bw_images": True,
        "pagebreak_h1": True,
        "pagebreak_appendix": True,
        "levels": [
            {"numFmt": "chineseCountingThousand", "lvlText": "%1、", "suff": "nothing"},
            {"numFmt": "chineseCountingThousand", "lvlText": "（%2）", "suff": "nothing"},
            {"numFmt": "decimal", "lvlText": "%3.", "suff": "nothing"},
            {"numFmt": "decimal", "lvlText": "（%4）", "suff": "nothing"},
            {"numFmt": "decimal", "lvlText": "%5）", "suff": "nothing"},
            {"numFmt": "lowerLetter", "lvlText": "%6.", "suff": "nothing"},
            {"numFmt": "lowerLetter", "lvlText": "%7)", "suff": "nothing"},
        ],
    },
    "cn-standard-dark": {
        "page_width_cm": 21.0,
        "page_height_cm": 29.7,
        "margin_top_cm": 2.54,
        "margin_bottom_cm": 2.54,
        "margin_left_cm": 3.17,
        "margin_right_cm": 3.17,
        "font_family": "宋体",
        "font_size_pt": 14.0,
        "table_font_size_pt": 10.5,
        "color": "000000",
        "line_spacing_pt": 24.0,
        "line_rule": "exact",
        "body_first_line_chars": 200,
        "strip_spaces": False,
        "remove_headers_footers": True,
        "scrub_metadata": True,
        "ensure_bw_images": True,
        "pagebreak_h1": True,
        "pagebreak_appendix": True,
        "levels": [
            {"numFmt": "decimal", "lvlText": "%1.", "suff": "nothing"},
            {"numFmt": "decimal", "lvlText": "%1.%2.", "suff": "nothing"},
            {"numFmt": "decimal", "lvlText": "%1.%2.%3.", "suff": "nothing"},
            {"numFmt": "decimal", "lvlText": "（%4）", "suff": "nothing"},
            {"numFmt": "decimal", "lvlText": "%5）", "suff": "nothing"},
            {"numFmt": "lowerLetter", "lvlText": "%6.", "suff": "nothing"},
            {"numFmt": "lowerLetter", "lvlText": "%7)", "suff": "nothing"},
        ],
    },
}

EXT_MIME = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "bmp": "image/bmp",
    "gif": "image/gif",
}


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def w(tag):
    return f"{{{W_NS}}}{tag}"


def cm_to_dxa(cm):
    return int(round(cm * 567.0))


def cm_to_emu(cm):
    return int(round(cm * 360000.0))


def strip_md_inline(text):
    """剥离正文/标题中残留的轻量 Markdown 语法标记。"""
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    t = re.sub(r"__(.+?)__", r"\1", t)
    t = re.sub(r"`([^`]+)`", r"\1", t)
    return t


def normalize_text(text, strip_spaces=False):
    t = strip_md_inline(text or "")
    if strip_spaces:
        return re.sub(r"[ \t\u3000\xa0]+", "", t).strip()
    return t.strip()


def resolve_styles(styles_xml_bytes):
    """从模板 word/styles.xml 动态解析正文、1-7 级标题、表格与单元格样式 ID。"""
    root = etree.fromstring(styles_xml_bytes)
    level_to_style = {}
    normal_style = None
    table_style = None
    table_cell_pstyle = None

    for st in root.findall("./w:style", NS):
        stype = st.get(w("type"))
        sid = st.get(w("styleId"))
        if not sid:
            continue
        name_el = st.find("./w:name", NS)
        sname = ((name_el.get(w("val")) if name_el is not None else "") or "").strip()
        sname_low = sname.lower()

        if stype == "paragraph":
            if normal_style is None and (
                sname_low == "normal" or sname == "正文" or st.get(w("default")) == "1"
            ):
                normal_style = sid

            if table_cell_pstyle is None and (sname == "表格" or sname_low in ("tabletext", "table text")):
                table_cell_pstyle = sid

            ol_el = st.find(".//w:outlineLvl", NS)
            if ol_el is not None:
                try:
                    lvl = int(ol_el.get(w("val"))) + 1
                    if 1 <= lvl <= 7 and lvl not in level_to_style:
                        level_to_style[lvl] = sid
                except (TypeError, ValueError):
                    pass

            m_en = re.match(r"^heading\s*([1-7])$", sname_low)
            if m_en:
                level_to_style[int(m_en.group(1))] = sid
                continue

            m_zh = re.match(r"^标题\s*([1-7])$", sname)
            if m_zh:
                level_to_style[int(m_zh.group(1))] = sid

        elif stype == "table":
            if sname_low in ("table grid", "网格型") or "grid" in sname_low:
                table_style = sid
            elif table_style is None and st.get(w("default")) != "1":
                table_style = sid

    if not normal_style:
        normal_style = "1"
    return {
        "levels": level_to_style,
        "normal": normal_style,
        "table": table_style,
        "table_cell_pstyle": table_cell_pstyle,
    }


def make_run_rpr(font_family="宋体", sz=28, color="000000"):
    rpr = etree.Element(w("rPr"))
    rf = etree.SubElement(rpr, w("rFonts"))
    for k in ("ascii", "hAnsi", "eastAsia", "cs"):
        rf.set(w(k), font_family)
    col = etree.SubElement(rpr, w("color"))
    col.set(w("val"), color)
    sz_el = etree.SubElement(rpr, w("sz"))
    sz_el.set(w("val"), str(sz))
    szcs_el = etree.SubElement(rpr, w("szCs"))
    szcs_el.set(w("val"), str(sz))
    return rpr


def build_dark_styles(styles_bytes, cfg, style_map):
    """按配置改写 styles.xml 为暗标统一格式，清除所有加粗/斜体/彩色干扰。"""
    root = etree.fromstring(styles_bytes)
    font_family = cfg["font_family"]
    sz = int(round(cfg["font_size_pt"] * 2))
    color = cfg["color"]
    line_twips = int(round(cfg["line_spacing_pt"] * 20))
    line_rule = cfg.get("line_rule", "exact")
    first_line_chars = int(cfg.get("body_first_line_chars", 200))
    first_line_dxa = int(round(sz * 10 * (first_line_chars / 100.0)))  # 1 char ≈ 14pt = 280 dxa

    doc_def = root.find("./w:docDefaults", NS)
    if doc_def is not None:
        rpr_def = doc_def.find("./w:rPrDefault/w:rPr", NS)
        if rpr_def is not None:
            for child in list(rpr_def):
                rpr_def.remove(child)
            for child in make_run_rpr(font_family, sz, color):
                rpr_def.append(child)

    sid_to_lvl = {sid: lvl for lvl, sid in style_map["levels"].items()}
    normal_sid = style_map["normal"]
    target_sids = {normal_sid} | set(sid_to_lvl.keys())

    for st in root.findall("./w:style", NS):
        sid = st.get(w("styleId"))
        if sid not in target_sids:
            continue

        for tag in ("pPr", "rPr"):
            old_el = st.find(f"./w:{tag}", NS)
            if old_el is not None:
                st.remove(old_el)

        ppr = etree.SubElement(st, w("pPr"))
        widow = etree.SubElement(ppr, w("widowControl"))
        widow.set(w("val"), "0")

        if sid == normal_sid:
            sp = etree.SubElement(ppr, w("spacing"))
            sp.set(w("before"), "0")
            sp.set(w("after"), "0")
            sp.set(w("line"), str(line_twips))
            sp.set(w("lineRule"), line_rule)

            ind = etree.SubElement(ppr, w("ind"))
            ind.set(w("firstLine"), str(first_line_dxa))
            ind.set(w("firstLineChars"), str(first_line_chars))

            jc = etree.SubElement(ppr, w("jc"))
            jc.set(w("val"), "left")
        else:
            lvl_num = sid_to_lvl[sid]  # 1..7
            ilvl_idx = lvl_num - 1

            kn = etree.SubElement(ppr, w("keepNext"))
            kn.set(w("val"), "1")
            kl = etree.SubElement(ppr, w("keepLines"))
            kl.set(w("val"), "1")

            num_pr = etree.SubElement(ppr, w("numPr"))
            ilvl = etree.SubElement(num_pr, w("ilvl"))
            ilvl.set(w("val"), str(ilvl_idx))
            nid = etree.SubElement(num_pr, w("numId"))
            nid.set(w("val"), "1")

            sp = etree.SubElement(ppr, w("spacing"))
            sp.set(w("before"), "0")
            sp.set(w("after"), "0")
            sp.set(w("line"), str(line_twips))
            sp.set(w("lineRule"), line_rule)

            ind = etree.SubElement(ppr, w("ind"))
            ind.set(w("left"), "0")
            ind.set(w("firstLine"), "0")
            ind.set(w("firstLineChars"), "0")

            jc = etree.SubElement(ppr, w("jc"))
            jc.set(w("val"), "left")

            ol = etree.SubElement(ppr, w("outlineLvl"))
            ol.set(w("val"), str(ilvl_idx))

        st.append(make_run_rpr(font_family, sz, color))

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")


def build_dark_numbering(cfg, style_map):
    """按 levels 配置生成 numbering.xml，绑定模板真实的标题 styleId。"""
    root = etree.Element(w("numbering"), nsmap={"w": W_NS})
    abs_num = etree.SubElement(root, w("abstractNum"))
    abs_num.set(w("abstractNumId"), "0")
    mlt = etree.SubElement(abs_num, w("multiLevelType"))
    mlt.set(w("val"), "multilevel")

    font_family = cfg["font_family"]
    sz = int(round(cfg["font_size_pt"] * 2))
    color = cfg["color"]

    for idx, spec in enumerate(cfg["levels"][:7]):
        lvl_num = idx + 1
        sid = style_map["levels"].get(lvl_num)
        if not sid:
            continue

        lvl = etree.SubElement(abs_num, w("lvl"))
        lvl.set(w("ilvl"), str(idx))
        start = etree.SubElement(lvl, w("start"))
        start.set(w("val"), "1")
        nf = etree.SubElement(lvl, w("numFmt"))
        nf.set(w("val"), spec["numFmt"])
        ps = etree.SubElement(lvl, w("pStyle"))
        ps.set(w("val"), sid)
        suff = etree.SubElement(lvl, w("suff"))
        suff.set(w("val"), spec.get("suff", "nothing"))
        lt = etree.SubElement(lvl, w("lvlText"))
        lt.set(w("val"), spec["lvlText"])
        ljc = etree.SubElement(lvl, w("lvlJc"))
        ljc.set(w("val"), "left")

        ppr = etree.SubElement(lvl, w("pPr"))
        ind = etree.SubElement(ppr, w("ind"))
        ind.set(w("left"), "0")
        ind.set(w("firstLine"), "0")
        ind.set(w("firstLineChars"), "0")
        lvl.append(make_run_rpr(font_family, sz, color))

    num = etree.SubElement(root, w("num"))
    num.set(w("numId"), "1")
    anid = etree.SubElement(num, w("abstractNumId"))
    anid.set(w("val"), "0")

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")


def set_t_text(t_el, text):
    if text != text.strip():
        t_el.set(f"{{{XML_NS}}}space", "preserve")
    t_el.text = text


def make_heading_p(lvl, text, style_map, page_break=False, strip_spaces=False):
    avail = sorted(style_map["levels"].keys())
    mapped_lvl = lvl if lvl in style_map["levels"] else avail[-1]
    sid = style_map["levels"][mapped_lvl]

    p = etree.Element(w("p"))
    ppr = etree.SubElement(p, w("pPr"))
    ps = etree.SubElement(ppr, w("pStyle"))
    ps.set(w("val"), sid)
    if page_break:
        etree.SubElement(ppr, w("pageBreakBefore"))
    r = etree.SubElement(p, w("r"))
    t = etree.SubElement(r, w("t"))
    set_t_text(t, normalize_text(text, strip_spaces=strip_spaces))
    return p


def make_body_p(text, style_map, page_break=False, strip_spaces=False):
    p = etree.Element(w("p"))
    ppr = etree.SubElement(p, w("pPr"))
    ps = etree.SubElement(ppr, w("pStyle"))
    ps.set(w("val"), style_map["normal"])
    if page_break:
        etree.SubElement(ppr, w("pageBreakBefore"))
    r = etree.SubElement(p, w("r"))
    t = etree.SubElement(r, w("t"))
    set_t_text(t, normalize_text(text, strip_spaces=strip_spaces))
    return p


def make_caption_p(text, style_map, mode="template", strip_spaces=False):
    p = etree.Element(w("p"))
    ppr = etree.SubElement(p, w("pPr"))
    ps = etree.SubElement(ppr, w("pStyle"))
    ps.set(w("val"), style_map["normal"])
    if mode == "dark-bid":
        ind = etree.SubElement(ppr, w("ind"))
        ind.set(w("firstLine"), "0")
        ind.set(w("firstLineChars"), "0")
        jc = etree.SubElement(ppr, w("jc"))
        jc.set(w("val"), "center")
    else:
        jc = etree.SubElement(ppr, w("jc"))
        jc.set(w("val"), "center")
        ind = etree.SubElement(ppr, w("ind"))
        ind.set(w("firstLine"), "0")
        ind.set(w("firstLineChars"), "0")
    r = etree.SubElement(p, w("r"))
    t = etree.SubElement(r, w("t"))
    set_t_text(t, normalize_text(text, strip_spaces=strip_spaces))
    return p


def make_table(rows, style_map, mode="template", cfg=None, table_width_dxa=9638, page_break=False):
    """生成支持表头 <br> 软换行、跨页重复表头与防拆行的居中表格。"""
    tbl = etree.Element(w("tbl"))
    tbl_pr = etree.SubElement(tbl, w("tblPr"))

    if mode == "template" and style_map.get("table"):
        ts = etree.SubElement(tbl_pr, w("tblStyle"))
        ts.set(w("val"), style_map["table"])

    tw = etree.SubElement(tbl_pr, w("tblW"))
    tw.set(w("w"), str(table_width_dxa))
    tw.set(w("type"), "dxa")
    jc = etree.SubElement(tbl_pr, w("jc"))
    jc.set(w("val"), "center")

    if mode == "dark-bid":
        borders = etree.SubElement(tbl_pr, w("tblBorders"))
        border_color = (cfg or {}).get("color", "000000")
        for bname in ("top", "left", "bottom", "right", "insideH", "insideV"):
            b = etree.SubElement(borders, w(bname))
            b.set(w("val"), "single")
            b.set(w("sz"), "4")
            b.set(w("space"), "0")
            b.set(w("color"), border_color)

    tbl_look = etree.SubElement(tbl_pr, w("tblLook"))
    tbl_look.set(w("val"), "04A0")

    ncols = max(len(r) for r in rows)
    col_w = max(800, table_width_dxa // max(1, ncols))
    grid = etree.SubElement(tbl, w("tblGrid"))
    for _ in range(ncols):
        gc = etree.SubElement(grid, w("gridCol"))
        gc.set(w("w"), str(col_w))

    strip_spaces = bool((cfg or {}).get("strip_spaces", False)) if mode == "dark-bid" else False
    font_family = (cfg or {}).get("font_family", "宋体")
    tbl_sz = int(round(((cfg or {}).get("table_font_size_pt", 10.5)) * 2))
    color = (cfg or {}).get("color", "000000")

    for ri, row in enumerate(rows):
        tr = etree.SubElement(tbl, w("tr"))
        tr_pr = etree.SubElement(tr, w("trPr"))
        if ri == 0:
            etree.SubElement(tr_pr, w("tblHeader"))
        etree.SubElement(tr_pr, w("cantSplit"))

        padded = row + [""] * (ncols - len(row))
        for ci, cell_txt in enumerate(padded):
            tc = etree.SubElement(tr, w("tc"))
            tc_pr = etree.SubElement(tc, w("tcPr"))
            tcw = etree.SubElement(tc_pr, w("tcW"))
            tcw.set(w("w"), str(col_w))
            tcw.set(w("type"), "dxa")
            va = etree.SubElement(tc_pr, w("vAlign"))
            va.set(w("val"), "center")

            p = etree.SubElement(tc, w("p"))
            ppr = etree.SubElement(p, w("pPr"))
            if page_break and ri == 0 and ci == 0:
                etree.SubElement(ppr, w("pageBreakBefore"))

            if mode == "template":
                if style_map.get("table_cell_pstyle"):
                    ps = etree.SubElement(ppr, w("pStyle"))
                    ps.set(w("val"), style_map["table_cell_pstyle"])
            else:
                sp = etree.SubElement(ppr, w("spacing"))
                sp.set(w("before"), "0")
                sp.set(w("after"), "0")
                sp.set(w("line"), "300")
                sp.set(w("lineRule"), "auto")
                ind = etree.SubElement(ppr, w("ind"))
                ind.set(w("firstLine"), "0")
                ind.set(w("firstLineChars"), "0")
                pjc = etree.SubElement(ppr, w("jc"))
                pjc.set(w("val"), "center")

            parts = BR_SPLIT_RE.split(cell_txt or "")
            r = etree.SubElement(p, w("r"))
            if mode == "dark-bid":
                r.append(make_run_rpr(font_family, tbl_sz, color))
            for pi, part in enumerate(parts):
                if pi > 0:
                    etree.SubElement(r, w("br"))
                t = etree.SubElement(r, w("t"))
                set_t_text(t, normalize_text(part, strip_spaces=strip_spaces))

    return tbl


def make_image_p(rid, doc_pr_id, name, cx, cy, page_break=False, keep_next=False):
    """生成居中对齐且行距为 auto（防止大图被固定行距裁切）的绘图段落。"""
    p = etree.Element(w("p"))
    ppr = etree.SubElement(p, w("pPr"))
    if page_break:
        etree.SubElement(ppr, w("pageBreakBefore"))
    if keep_next:
        kn = etree.SubElement(ppr, w("keepNext"))
        kn.set(w("val"), "1")

    sp = etree.SubElement(ppr, w("spacing"))
    sp.set(w("before"), "0")
    sp.set(w("after"), "0")
    sp.set(w("line"), "240")
    sp.set(w("lineRule"), "auto")
    ind = etree.SubElement(ppr, w("ind"))
    ind.set(w("firstLine"), "0")
    ind.set(w("firstLineChars"), "0")
    jc = etree.SubElement(ppr, w("jc"))
    jc.set(w("val"), "center")

    r = etree.SubElement(p, w("r"))
    drawing = etree.SubElement(r, w("drawing"))
    inline = etree.SubElement(
        drawing,
        f"{{{WP_NS}}}inline",
        nsmap={"wp": WP_NS, "a": A_NS, "pic": PIC_NS, "r": R_NS},
    )
    for k in ("distT", "distB", "distL", "distR"):
        inline.set(k, "0")

    extent = etree.SubElement(inline, f"{{{WP_NS}}}extent")
    extent.set("cx", str(cx))
    extent.set("cy", str(cy))
    eff = etree.SubElement(inline, f"{{{WP_NS}}}effectExtent")
    for k in ("l", "t", "r", "b"):
        eff.set(k, "0")
    doc_pr = etree.SubElement(inline, f"{{{WP_NS}}}docPr")
    doc_pr.set("id", str(doc_pr_id))
    doc_pr.set("name", name)

    c_nv = etree.SubElement(inline, f"{{{WP_NS}}}cNvGraphicFramePr")
    locks = etree.SubElement(c_nv, f"{{{A_NS}}}graphicFrameLocks")
    locks.set("noChangeAspect", "1")

    graphic = etree.SubElement(inline, f"{{{A_NS}}}graphic")
    gdata = etree.SubElement(graphic, f"{{{A_NS}}}graphicData")
    gdata.set("uri", "http://schemas.openxmlformats.org/drawingml/2006/picture")

    pic = etree.SubElement(gdata, f"{{{PIC_NS}}}pic")
    nv_pic = etree.SubElement(pic, f"{{{PIC_NS}}}nvPicPr")
    c_nv_pr = etree.SubElement(nv_pic, f"{{{PIC_NS}}}cNvPr")
    c_nv_pr.set("id", str(doc_pr_id))
    c_nv_pr.set("name", name)
    etree.SubElement(nv_pic, f"{{{PIC_NS}}}cNvPicPr")

    blip_fill = etree.SubElement(pic, f"{{{PIC_NS}}}blipFill")
    blip = etree.SubElement(blip_fill, f"{{{A_NS}}}blip")
    blip.set(f"{{{R_NS}}}embed", rid)
    stretch = etree.SubElement(blip_fill, f"{{{A_NS}}}stretch")
    etree.SubElement(stretch, f"{{{A_NS}}}fillRect")

    sp_pr = etree.SubElement(pic, f"{{{PIC_NS}}}spPr")
    xfrm = etree.SubElement(sp_pr, f"{{{A_NS}}}xfrm")
    off = etree.SubElement(xfrm, f"{{{A_NS}}}off")
    off.set("x", "0")
    off.set("y", "0")
    ext = etree.SubElement(xfrm, f"{{{A_NS}}}ext")
    ext.set("cx", str(cx))
    ext.set("cy", str(cy))
    prst = etree.SubElement(sp_pr, f"{{{A_NS}}}prstGeom")
    prst.set("prst", "rect")
    etree.SubElement(prst, f"{{{A_NS}}}avLst")

    return p


def parse_table_block(lines, start_idx):
    raw_rows = []
    i = start_idx
    while i < len(lines):
        s = lines[i].strip()
        if not s or "|" not in s:
            break
        raw_rows.append(s)
        i += 1
    rows = []
    for rline in raw_rows:
        if TABLE_SEP_RE.match(rline):
            continue
        cells = [c.strip() for c in rline.strip().strip("|").split("|")]
        rows.append(cells)
    return rows, i


def scrub_metadata_xml(xml_bytes, is_core=True):
    root = etree.fromstring(xml_bytes)
    tags = (
        ("creator", "lastModifiedBy", "title", "subject", "description")
        if is_core
        else ("Company", "Manager")
    )
    for tag in tags:
        for el in root.xpath(f".//*[local-name()='{tag}']"):
            el.text = ""
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")


def prepare_image_bytes(abs_img, ensure_bw=False):
    ext = os.path.splitext(abs_img)[1].lower().lstrip(".")
    with Image.open(abs_img) as pil_im:
        pw, ph = pil_im.size
        if ensure_bw:
            if pil_im.mode not in ("1", "L") or ext not in EXT_MIME:
                gray = pil_im.convert("L")
                buf = io.BytesIO()
                gray.save(buf, format="PNG")
                return buf.getvalue(), "png", pw, ph
        elif ext not in EXT_MIME:
            buf = io.BytesIO()
            pil_im.convert("RGB").save(buf, format="PNG")
            return buf.getvalue(), "png", pw, ph

    with open(abs_img, "rb") as f:
        return f.read(), ext, pw, ph


def load_effective_config(args):
    if args.mode == "dark-bid":
        cfg = dict(PRESETS[args.preset])
        cfg["levels"] = [dict(x) for x in PRESETS[args.preset]["levels"]]
        if args.config:
            with open(args.config, "r", encoding="utf-8-sig") as f:
                user_cfg = json.load(f)
            for k, v in user_cfg.items():
                cfg[k] = v
    else:
        cfg = {
            "page_width_cm": 21.0,
            "page_height_cm": 29.7,
            "margin_top_cm": 2.54,
            "margin_bottom_cm": 2.54,
            "margin_left_cm": 3.17,
            "margin_right_cm": 3.17,
            "strip_spaces": False,
            "remove_headers_footers": False,
            "scrub_metadata": False,
            "ensure_bw_images": False,
            "pagebreak_h1": True,
            "pagebreak_appendix": True,
        }

    for flag in ("pagebreak_h1", "pagebreak_appendix", "ensure_bw_images", "strip_spaces"):
        cli_val = getattr(args, flag, None)
        if cli_val is not None:
            cfg[flag] = cli_val
    return cfg


def resolve_input_files(chapters_dir, input_md):
    if chapters_dir:
        files = [
            os.path.join(chapters_dir, f)
            for f in sorted(os.listdir(chapters_dir))
            if f.endswith(".md") and not f.startswith("_")
        ]
        if not files:
            raise RuntimeError(f"章节目录下未找到 Markdown 文件：{chapters_dir}")
        return files
    if not os.path.exists(input_md):
        raise FileNotFoundError(f"输入 Markdown 文件不存在：{input_md}")
    return [input_md]


def build_docx(args):
    cfg = load_effective_config(args)
    input_files = resolve_input_files(args.chapters_dir, args.input_md)
    tpl_path = args.template or DEFAULT_TEMPLATE_REL
    if not os.path.exists(tpl_path):
        raise FileNotFoundError(f"找不到 Word 模板文件：{tpl_path}（请通过 --template 显式指定模板）")
    if os.path.abspath(tpl_path).lower() == os.path.abspath(args.output).lower():
        raise ValueError("输出路径不能与输入模板路径相同，以免破坏原模板文件。")

    with zipfile.ZipFile(tpl_path, "r") as zin:
        names = set(zin.namelist())
        if "word/document.xml" not in names or "word/styles.xml" not in names:
            raise ValueError("无效 Word 模板：缺少 word/document.xml 或 word/styles.xml")

        orig_styles_bytes = zin.read("word/styles.xml")
        style_map = resolve_styles(orig_styles_bytes)
        if not style_map["levels"]:
            raise ValueError("模板 styles.xml 中未解析出任何标题样式")

        doc_root = etree.fromstring(zin.read("word/document.xml"))
        rels_root = etree.fromstring(zin.read("word/_rels/document.xml.rels"))
        ct_root = etree.fromstring(zin.read("[Content_Types].xml"))

        if args.mode == "dark-bid":
            styles_bytes = build_dark_styles(orig_styles_bytes, cfg, style_map)
            numbering_bytes = build_dark_numbering(cfg, style_map)
        else:
            styles_bytes = None
            numbering_bytes = None

        core_bytes = (
            scrub_metadata_xml(zin.read("docProps/core.xml"), is_core=True)
            if (cfg.get("scrub_metadata") and "docProps/core.xml" in names)
            else None
        )
        app_bytes = (
            scrub_metadata_xml(zin.read("docProps/app.xml"), is_core=False)
            if (cfg.get("scrub_metadata") and "docProps/app.xml" in names)
            else None
        )

        body = doc_root.find("./w:body", NS)
        sect_pr = body.find("./w:sectPr", NS)
        for child in list(body):
            if child is not sect_pr:
                body.remove(child)

        # 配置暗标页面与彻底清除页眉页脚、批注、WPS custom.xml 及 customXml 审查记录
        skip_zip_entries = set()
        root_rels_bytes = None
        need_scrub = bool(cfg.get("scrub_metadata")) or args.mode == "dark-bid"
        if need_scrub:
            for zn in names:
                if zn.startswith("customXml/") or zn == "docProps/custom.xml" or zn.startswith("word/comments"):
                    skip_zip_entries.add(zn)
            for rel in list(rels_root.findall(f"{{{REL_NS}}}Relationship")):
                rt = (rel.get("Target", "") + " " + rel.get("Type", "")).lower()
                if "customxml" in rt or "comments" in rt:
                    rels_root.remove(rel)
            for ov in list(ct_root.findall(f"{{{CT_NS}}}Override")):
                pn = ov.get("PartName", "")
                if pn.startswith("/customXml/") or pn == "/docProps/custom.xml" or pn.startswith("/word/comments"):
                    ct_root.remove(ov)
            if "_rels/.rels" in names:
                rr = etree.fromstring(zin.read("_rels/.rels"))
                for rel in list(rr.findall(f"{{{REL_NS}}}Relationship")):
                    rt = (rel.get("Target", "") + " " + rel.get("Type", "")).lower()
                    if "custom.xml" in rt or "custom-properties" in rt or "customxml" in rt:
                        rr.remove(rel)
                root_rels_bytes = etree.tostring(rr, xml_declaration=True, encoding="UTF-8", standalone="yes")

        if args.mode == "dark-bid":
            if sect_pr is None:
                sect_pr = etree.SubElement(body, w("sectPr"))
            pg_sz = sect_pr.find("./w:pgSz", NS)
            if pg_sz is None:
                pg_sz = etree.SubElement(sect_pr, w("pgSz"))
            pg_sz.set(w("w"), str(cm_to_dxa(cfg["page_width_cm"])))
            pg_sz.set(w("h"), str(cm_to_dxa(cfg["page_height_cm"])))
            pg_mar = sect_pr.find("./w:pgMar", NS)
            if pg_mar is None:
                pg_mar = etree.SubElement(sect_pr, w("pgMar"))
            pg_mar.set(w("top"), str(cm_to_dxa(cfg["margin_top_cm"])))
            pg_mar.set(w("bottom"), str(cm_to_dxa(cfg["margin_bottom_cm"])))
            pg_mar.set(w("left"), str(cm_to_dxa(cfg["margin_left_cm"])))
            pg_mar.set(w("right"), str(cm_to_dxa(cfg["margin_right_cm"])))

            if cfg.get("remove_headers_footers"):
                for href in sect_pr.findall("./w:headerReference", NS) + sect_pr.findall("./w:footerReference", NS):
                    sect_pr.remove(href)
                for rel in list(rels_root.findall(f"{{{REL_NS}}}Relationship")):
                    rtype = rel.get("Type", "")
                    if rtype.endswith("/header") or rtype.endswith("/footer"):
                        rels_root.remove(rel)
                for ov in list(ct_root.findall(f"{{{CT_NS}}}Override")):
                    pn = ov.get("PartName", "")
                    if pn.startswith("/word/header") or pn.startswith("/word/footer"):
                        ct_root.remove(ov)
                for zn in names:
                    if re.match(r"^word/(header|footer).*\.(xml|rels)$", zn) or re.match(
                        r"^word/_rels/(header|footer).*\.rels$", zn
                    ):
                        skip_zip_entries.add(zn)

        # template 模式优先从模板实际 sectPr 读取页面尺寸与页边距，不硬套 A4
        eff_pw = cfg["page_width_cm"]
        eff_ph = cfg["page_height_cm"]
        eff_ml = cfg["margin_left_cm"]
        eff_mr = cfg["margin_right_cm"]
        eff_mt = cfg["margin_top_cm"]
        eff_mb = cfg["margin_bottom_cm"]
        if args.mode == "template" and sect_pr is not None:
            ps_el = sect_pr.find("./w:pgSz", NS)
            pm_el = sect_pr.find("./w:pgMar", NS)
            if ps_el is not None:
                if (ps_el.get(w("w")) or "").isdigit():
                    eff_pw = int(ps_el.get(w("w"))) / 566.929
                if (ps_el.get(w("h")) or "").isdigit():
                    eff_ph = int(ps_el.get(w("h"))) / 566.929
            if pm_el is not None:
                if (pm_el.get(w("left")) or "").isdigit():
                    eff_ml = int(pm_el.get(w("left"))) / 566.929
                if (pm_el.get(w("right")) or "").isdigit():
                    eff_mr = int(pm_el.get(w("right"))) / 566.929
                if (pm_el.get(w("top")) or "").isdigit():
                    eff_mt = int(pm_el.get(w("top"))) / 566.929
                if (pm_el.get(w("bottom")) or "").isdigit():
                    eff_mb = int(pm_el.get(w("bottom"))) / 566.929

        # 确定可用图文版心尺寸
        avail_w_cm = max(8.0, eff_pw - eff_ml - eff_mr - 1.5)
        avail_h_cm = max(10.0, eff_ph - eff_mt - eff_mb - 3.5)
        max_cx = cm_to_emu(avail_w_cm)
        max_cy = cm_to_emu(avail_h_cm)
        table_w_dxa = min(11000, max(7200, cm_to_dxa(eff_pw - eff_ml - eff_mr)))

        existing_rids = {rel.get("Id") for rel in rels_root.findall(f"{{{REL_NS}}}Relationship")}
        rid_counter = 10
        media_files = {}
        existing_img_nums = [
            int(m.group(1))
            for zn in names
            for m in [re.match(r"^word/media/image(\d+)\.", zn, re.I)]
            if m
        ]
        img_counter = max(existing_img_nums, default=0)
        registered_exts = {
            el.get("Extension", "").lower() for el in ct_root.findall(f"{{{CT_NS}}}Default")
        }

        insert_idx = list(body).index(sect_pr) if sect_pr is not None else len(body)
        is_first_h1 = True
        pending_pb = False
        strip_spaces = bool(cfg.get("strip_spaces", False)) if args.mode == "dark-bid" else False
        stats = {
            "H1": 0, "H2": 0, "H3": 0, "H4": 0, "H5": 0, "H6": 0, "H7": 0,
            "body_p": 0, "tables": 0, "images": 0,
        }

        for fpath in input_files:
            base_dir = os.path.dirname(os.path.abspath(fpath))
            with open(fpath, "r", encoding="utf-8-sig") as f:
                lines = f.read().splitlines()

            i = 0
            while i < len(lines):
                s = lines[i].strip()
                if not s or s == "---":
                    i += 1
                    continue

                if PAGEBREAK_COMMENT_RE.match(s):
                    pending_pb = True
                    i += 1
                    continue

                hm = HEADING_RE.match(s)
                if hm:
                    lvl = len(hm.group(1))
                    htxt = hm.group(2).strip()
                    auto_pb = (lvl == 1 and cfg.get("pagebreak_h1", True) and not is_first_h1)
                    appendix_pb = (
                        cfg.get("pagebreak_appendix", True)
                        and re.match(r"^(附表|附录)", htxt) is not None
                        and not is_first_h1
                    )
                    need_pb = pending_pb or auto_pb or appendix_pb
                    if lvl == 1:
                        is_first_h1 = False
                    pending_pb = False
                    body.insert(
                        insert_idx,
                        make_heading_p(lvl, htxt, style_map, page_break=need_pb, strip_spaces=strip_spaces),
                    )
                    insert_idx += 1
                    stats[f"H{lvl}"] += 1
                    i += 1
                    continue

                im = IMG_RE.match(s)
                if im:
                    alt = im.group(1).strip()
                    rel_img = im.group(2).strip()
                    abs_img = os.path.normpath(os.path.join(base_dir, rel_img))
                    if not os.path.exists(abs_img) and args.chapters_dir:
                        abs_img = os.path.normpath(os.path.join(args.chapters_dir, rel_img))
                    if not os.path.exists(abs_img):
                        raise FileNotFoundError(f"插图路径不存在：{rel_img}（基准目录：{base_dir}）")

                    img_counter += 1
                    while f"rId{rid_counter}" in existing_rids:
                        rid_counter += 1
                    rid = f"rId{rid_counter}"
                    existing_rids.add(rid)

                    img_bytes, ext, pw, ph = prepare_image_bytes(
                        abs_img, ensure_bw=bool(cfg.get("ensure_bw_images", False))
                    )
                    if ext not in registered_exts:
                        d_el = etree.SubElement(ct_root, f"{{{CT_NS}}}Default")
                        d_el.set("Extension", ext)
                        d_el.set("ContentType", EXT_MIME[ext])
                        registered_exts.add(ext)

                    media_rel = f"media/image{img_counter}.{ext}"
                    media_files[f"word/{media_rel}"] = img_bytes

                    rel_el = etree.SubElement(rels_root, f"{{{REL_NS}}}Relationship")
                    rel_el.set("Id", rid)
                    rel_el.set(
                        "Type",
                        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image",
                    )
                    rel_el.set("Target", media_rel)

                    cx = max_cx
                    cy = int(max_cx * (ph / max(1, pw)))
                    if cy > max_cy:
                        cy = max_cy
                        cx = int(max_cy * (pw / max(1, ph)))

                    body.insert(
                        insert_idx,
                        make_image_p(
                            rid,
                            img_counter,
                            f"figure_{img_counter}",
                            cx,
                            cy,
                            page_break=pending_pb,
                            keep_next=bool(alt),
                        ),
                    )
                    insert_idx += 1
                    pending_pb = False
                    if alt:
                        body.insert(
                            insert_idx,
                            make_caption_p(alt, style_map, mode=args.mode, strip_spaces=strip_spaces),
                        )
                        insert_idx += 1
                    stats["images"] += 1
                    i += 1
                    continue

                if s.startswith("|") and i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1].strip()):
                    rows, next_i = parse_table_block(lines, i)
                    if rows:
                        body.insert(
                            insert_idx,
                            make_table(
                                rows,
                                style_map,
                                mode=args.mode,
                                cfg=cfg,
                                table_width_dxa=table_w_dxa,
                                page_break=pending_pb,
                            ),
                        )
                        insert_idx += 1
                        pending_pb = False
                        stats["tables"] += 1
                    i = next_i
                    continue

                body.insert(
                    insert_idx,
                    make_body_p(s, style_map, page_break=pending_pb, strip_spaces=strip_spaces),
                )
                insert_idx += 1
                pending_pb = False
                stats["body_p"] += 1
                i += 1

        new_doc_bytes = etree.tostring(doc_root, xml_declaration=True, encoding="UTF-8", standalone="yes")
        new_rels_bytes = etree.tostring(rels_root, xml_declaration=True, encoding="UTF-8", standalone="yes")
        new_ct_bytes = etree.tostring(ct_root, xml_declaration=True, encoding="UTF-8", standalone="yes")

        out_dir = os.path.dirname(os.path.abspath(args.output))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        tmp_out = args.output + ".tmp_build"
        try:
            with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    fn_zip = item.filename
                    if fn_zip in skip_zip_entries:
                        continue
                    if fn_zip == "word/document.xml":
                        zout.writestr(item, new_doc_bytes)
                    elif fn_zip == "word/styles.xml" and styles_bytes is not None:
                        zout.writestr(item, styles_bytes)
                    elif fn_zip == "word/numbering.xml" and numbering_bytes is not None:
                        zout.writestr(item, numbering_bytes)
                    elif fn_zip == "word/_rels/document.xml.rels":
                        zout.writestr(item, new_rels_bytes)
                    elif fn_zip == "_rels/.rels" and root_rels_bytes is not None:
                        zout.writestr(item, root_rels_bytes)
                    elif fn_zip == "[Content_Types].xml":
                        zout.writestr(item, new_ct_bytes)
                    elif fn_zip == "docProps/core.xml" and core_bytes is not None:
                        zout.writestr(item, core_bytes)
                    elif fn_zip == "docProps/app.xml" and app_bytes is not None:
                        zout.writestr(item, app_bytes)
                    else:
                        zout.writestr(item, zin.read(fn_zip))

                for mzip, mbytes in media_files.items():
                    zout.writestr(mzip, mbytes)
            os.replace(tmp_out, args.output)
        except Exception:
            if os.path.exists(tmp_out):
                try:
                    os.remove(tmp_out)
                except OSError:
                    pass
            raise

    print(f"BUILT_DOCX: {args.output}")
    print(f"MODE: {args.mode} | PRESET: {args.preset if args.mode == 'dark-bid' else 'template-native'}")
    print(f"STYLE_MAP: {style_map}")
    print(f"STATS: {stats}")


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(
        description="将技术标 Markdown（分章目录或单文件）合成规范 Word (.docx) 文档。"
    )
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--chapters-dir", help="分章 Markdown 目录路径（如 05_chapters）")
    grp.add_argument("--input-md", help="单个合并 Markdown 文件路径")
    parser.add_argument("-o", "--output", required=True, help="输出 .docx 文件路径")
    parser.add_argument(
        "--mode",
        choices=("template", "dark-bid"),
        default="template",
        help="template=原样保留模板样式；dark-bid=按暗标预设/配置重写样式（默认 template）",
    )
    parser.add_argument(
        "--template",
        default=None,
        help=f"基础 Word 模板路径（默认：{DEFAULT_TEMPLATE_REL}）",
    )
    parser.add_argument(
        "--preset",
        choices=tuple(PRESETS.keys()),
        default="strict-dark",
        help="dark-bid 模式下的内置预设（默认 strict-dark）",
    )
    parser.add_argument("--config", default=None, help="自定义 JSON 格式配置文件路径")
    parser.add_argument(
        "--pagebreak-h1", dest="pagebreak_h1", action="store_true", default=None, help="除首章外一级标题前分页"
    )
    parser.add_argument(
        "--no-pagebreak-h1", dest="pagebreak_h1", action="store_false", help="禁用一级标题自动分页"
    )
    parser.add_argument(
        "--pagebreak-appendix",
        dest="pagebreak_appendix",
        action="store_true",
        default=None,
        help="附表/附录标题前自动分页",
    )
    parser.add_argument(
        "--no-pagebreak-appendix",
        dest="pagebreak_appendix",
        action="store_false",
        help="禁用附表/附录标题自动分页",
    )
    parser.add_argument(
        "--ensure-bw-images",
        dest="ensure_bw_images",
        action="store_true",
        default=None,
        help="自动将彩色插图转为纯黑灰度图",
    )
    parser.add_argument(
        "--no-ensure-bw-images",
        dest="ensure_bw_images",
        action="store_false",
        help="保留插图原始色彩",
    )
    parser.add_argument(
        "--strip-spaces",
        dest="strip_spaces",
        action="store_true",
        default=None,
        help="dark-bid 模式下清除正文与标题全部空格",
    )
    parser.add_argument(
        "--no-strip-spaces",
        dest="strip_spaces",
        action="store_false",
        help="dark-bid 模式下保留空格",
    )

    args = parser.parse_args()
    build_docx(args)


if __name__ == "__main__":
    main()
