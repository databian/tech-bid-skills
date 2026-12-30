#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将纯净 Markdown 技术标框架大纲套用 Word 模板原生标题样式并输出为 .docx。
设计原则：
1. 原样保留模板的 styles.xml、numbering.xml、theme、settings 等全部部件；
2. 标题段落仅引用模板原生 styleId（不新建样式、不写内联字体/间距/缩进直设属性、不手打序号）；
3. 默认忽略引用说明行（> ）与分隔线（---），确保输出结构纯净可直接用于编写或审阅。
"""

import argparse
import os
import re
import sys
import zipfile
from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_NS = "http://www.w3.org/XML/1998/namespace"
NS = {"w": W_NS}

HEADING_LINE_RE = re.compile(r"^(#{1,6})\s+(.+)$")


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def w_tag(name):
    return f"{{{W_NS}}}{name}"


def resolve_style_ids(styles_xml_bytes):
    """
    从模板 word/styles.xml 动态解析：
    - level_to_style: {1: styleId, ..., 6: styleId}
    - normal_style: styleId
    """
    root = etree.fromstring(styles_xml_bytes)
    level_to_style = {}
    normal_style = None

    for st in root.findall("./w:style", NS):
        if st.get(w_tag("type")) != "paragraph":
            continue
        sid = st.get(w_tag("styleId"))
        if not sid:
            continue
        name_el = st.find("./w:name", NS)
        sname = (name_el.get(w_tag("val")) if name_el is not None else "") or ""
        sname_low = sname.strip().lower()

        if normal_style is None and (
            sname_low == "normal"
            or sname.strip() == "正文"
            or st.get(w_tag("default")) == "1"
        ):
            normal_style = sid

        ol_el = st.find(".//w:outlineLvl", NS)
        if ol_el is not None:
            try:
                lvl = int(ol_el.get(w_tag("val"))) + 1
                if 1 <= lvl <= 6 and lvl not in level_to_style:
                    level_to_style[lvl] = sid
            except (TypeError, ValueError):
                pass

        m_en = re.match(r"^heading\s*([1-6])$", sname_low)
        if m_en:
            lvl = int(m_en.group(1))
            level_to_style[lvl] = sid
            continue

        m_zh = re.match(r"^标题\s*([1-6])$", sname.strip())
        if m_zh:
            lvl = int(m_zh.group(1))
            level_to_style[lvl] = sid

    if not normal_style:
        normal_style = "Normal"
    return level_to_style, normal_style


def parse_outline_markdown(md_text, include_notes=False):
    """
    解析 Markdown 大纲为条目列表：[('heading', level, text), ('note', 0, text), ...]
    若开头存在“总标题 + 说明 + 首个 ---”元信息头，则自动跳过首个 --- 之前的内容，
    保证首个真实章节标题成为 Word 的第 1 个一级标题。
    """
    lines = md_text.splitlines()
    start_idx = 0
    for idx, line in enumerate(lines[:60]):
        if line.strip() == "---":
            pre = [l.strip() for l in lines[:idx] if l.strip()]
            # 仅当 --- 之前不含任何二级及以上子标题，且包含元信息特征（> 引用或 - **键值）才视为文档元信息头跳过，防止吞掉真实第一章
            has_sub_heading = any(re.match(r"^#{2,6}\s+", l) for l in pre)
            h1_count = sum(1 for l in pre if re.match(r"^#\s+", l))
            has_meta_clue = any(l.startswith(">") or l.startswith("- **") or "大纲" in l or "框架" in l for l in pre)
            if pre and not has_sub_heading and h1_count <= 1 and has_meta_clue:
                start_idx = idx + 1
            break

    items = []
    for raw in lines[start_idx:]:
        s = raw.strip()
        if not s or s == "---":
            continue
        m = HEADING_LINE_RE.match(s)
        if m:
            lvl = len(m.group(1))
            txt = m.group(2).strip()
            if txt:
                items.append(("heading", lvl, txt))
            continue
        if include_notes:
            if s.startswith(">"):
                note_txt = re.sub(r"^>+\s*", "", s)
                note_txt = re.sub(r"\*\*(.+?)\*\*", r"\1", note_txt)
                note_txt = re.sub(r"`(.+?)`", r"\1", note_txt).strip()
                if note_txt:
                    items.append(("note", 0, note_txt))
            else:
                plain = re.sub(r"^[-*]\s+", "", s).strip()
                if plain:
                    items.append(("note", 0, plain))
    return items


def build_paragraph(style_id, text):
    """构造仅引用样式 ID 的纯净 <w:p> 节点，绝不附加任何内联段落或字符格式。"""
    p = etree.Element(w_tag("p"))
    p_pr = etree.SubElement(p, w_tag("pPr"))
    p_style = etree.SubElement(p_pr, w_tag("pStyle"))
    p_style.set(w_tag("val"), style_id)

    r = etree.SubElement(p, w_tag("r"))
    t = etree.SubElement(r, w_tag("t"))
    if text != text.strip():
        t.set(f"{{{XML_NS}}}space", "preserve")
    t.text = text
    return p


def render_docx(outline_md_path, template_docx_path, output_docx_path, include_notes=False):
    if not os.path.exists(outline_md_path):
        raise FileNotFoundError(f"找不到大纲 Markdown 文件：{outline_md_path}")
    if not os.path.exists(template_docx_path):
        raise FileNotFoundError(f"找不到 Word 模板文件：{template_docx_path}")
    if os.path.abspath(template_docx_path).lower() == os.path.abspath(output_docx_path).lower():
        raise ValueError("输出路径不能与输入模板路径相同，以免破坏原模板文件。")

    with open(outline_md_path, "r", encoding="utf-8-sig") as f:
        md_text = f.read()

    items = parse_outline_markdown(md_text, include_notes=include_notes)
    if not items:
        raise ValueError("未从大纲 Markdown 中解析出有效标题内容。")

    with zipfile.ZipFile(template_docx_path, "r") as zin:
        if "word/document.xml" not in zin.namelist() or "word/styles.xml" not in zin.namelist():
            raise ValueError("无效的 Word 模板：缺少 word/document.xml 或 word/styles.xml")

        styles_bytes = zin.read("word/styles.xml")
        level_to_style, normal_style = resolve_style_ids(styles_bytes)

        missing_levels = sorted(
            {lvl for kind, lvl, _ in items if kind == "heading" and lvl not in level_to_style}
        )
        if missing_levels:
            raise ValueError(f"模板中缺少以下级别的标题样式：{missing_levels}")

        doc_root = etree.fromstring(zin.read("word/document.xml"))
        body = doc_root.find("./w:body", NS)
        if body is None:
            raise ValueError("模板 word/document.xml 中缺少 w:body")

        sect_pr = body.find("./w:sectPr", NS)
        for child in list(body):
            if child is not sect_pr:
                body.remove(child)

        insert_pos = list(body).index(sect_pr) if sect_pr is not None else len(body)
        for kind, lvl, txt in items:
            sid = level_to_style[lvl] if kind == "heading" else normal_style
            p_elem = build_paragraph(sid, txt)
            body.insert(insert_pos, p_elem)
            insert_pos += 1

        new_doc_bytes = etree.tostring(
            doc_root, xml_declaration=True, encoding="UTF-8", standalone="yes"
        )

        out_dir = os.path.dirname(os.path.abspath(output_docx_path))
        if out_dir and not os.path.exists(out_dir):
            os.makedirs(out_dir, exist_ok=True)

        tmp_out = output_docx_path + ".tmp_outline"
        try:
            with zipfile.ZipFile(tmp_out, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    fn = item.filename
                    if fn.startswith("customXml/") or fn == "docProps/custom.xml":
                        continue
                    if fn == "word/document.xml":
                        zout.writestr(item, new_doc_bytes)
                    else:
                        zout.writestr(item, zin.read(fn))
            os.replace(tmp_out, output_docx_path)
        except Exception:
            if os.path.exists(tmp_out):
                try:
                    os.remove(tmp_out)
                except OSError:
                    pass
            raise

    counts = {}
    for kind, lvl, _ in items:
        key = f"H{lvl}" if kind == "heading" else "Normal"
        counts[key] = counts.get(key, 0) + 1
    return counts, level_to_style, normal_style


def main():
    configure_stdio()
    default_tpl = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "resources", "default-template.docx")
    )
    parser = argparse.ArgumentParser(
        description="将技术标框架大纲 Markdown 套用 Word 模板原生标题样式输出为 .docx。"
    )
    parser.add_argument("outline_md", help="输入的《技术标框架大纲.md》路径")
    parser.add_argument("-o", "--output", required=True, help="输出的 .docx 文件路径")
    parser.add_argument(
        "--template",
        default=default_tpl,
        help=f"Word 样式模板路径（默认：{default_tpl}）",
    )
    parser.add_argument(
        "--include-notes",
        action="store_true",
        help="同时将大纲中的 > 引用说明按模板正文样式输出（默认仅输出纯净标题树）",
    )
    args = parser.parse_args()

    counts, level_map, normal_id = render_docx(
        args.outline_md,
        args.template,
        args.output,
        include_notes=args.include_notes,
    )
    print(f"已生成 Word 框架大纲：{args.output}")
    print(f"样式映射：headings={level_map}, normal={normal_id}")
    print(f"段落统计：{counts}")


if __name__ == "__main__":
    main()
