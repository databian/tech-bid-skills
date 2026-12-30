#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""技术标审核：统一抽取 docx / pdf / xlsx / txt / md 文本、标题层级、元数据和隐藏信息。

仅依赖标准库；pdf 优先使用 pymupdf（缺失时尝试 pdftotext）。
支持：
- 解析 word/styles.xml 映射数字 styleId -> Heading 样式名与 outlineLvl（兼容 Word/WPS 中文模板）；
- 兼容阿拉伯数字编号（1 / 1.1 / 1.1.1）与中文暗标章节号（一、 / （一） / （1））；
- 抽取 docProps/core.xml、docProps/app.xml 与 WPS/Office 自定义属性 docProps/custom.xml。

用法：
    python extract_bid.py --out extracted.json 技术标.docx 招标文件.pdf 资信标.docx
    python extract_bid.py --dir ./bid_files --out extracted.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
CP_NS = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
DC_NS = "http://purl.org/dc/elements/1.1/"
EP_NS = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

ROLE_HINTS = [
    ("技术标", ["技术标", "施工组织设计", "施工组织", "暗标", "施工方案", "技术文件"]),
    ("招标文件", ["招标文件", "招标书", "评标办法", "评审标准", "招标须知", "投标人须知", "白皮书"]),
    ("资信标", ["资信标", "资信文件", "资格审查", "商务标", "投标函", "人员配备", "拟派人员"]),
    ("工程量清单", ["工程量清单", "清单", "BOQ", "招标控制价", "计价"]),
    ("施工图纸", ["施工图", "图纸", "设计图", "建施", "结施"]),
]

HEADING_NUM_RE = re.compile(
    r"^\s*(\d{1,2})(?:[\.、](\d{1,2}))?(?:[\.、](\d{1,2}))?\s*[\.、\s]?\s*(\S.{0,80})$"
)
CN_H1_RE = re.compile(r"^\s*(?:第[一二三四五六七八九十百0-9]+章|[一二三四五六七八九十]+、)\s*\S")
CN_H2_RE = re.compile(r"^\s*[（(][一二三四五六七八九十]+[）)]\s*\S")
CN_H4_RE = re.compile(r"^\s*[（(]\d{1,2}[）)]\s*\S")
STYLE_HEADING_RE = re.compile(r"^(?:heading|标题)\s*(\d)$", re.I)


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def guess_role(name: str) -> str:
    for role, hints in ROLE_HINTS:
        if any(h.lower() in name.lower() for h in hints):
            return role
    return "未知"


def _infer_heading_level_from_text(text: str) -> int | None:
    s = text.strip()
    if not s or len(s) > 65 or s.endswith(("。", "；", ";")):
        return None
    if CN_H1_RE.match(s):
        return 1
    if CN_H2_RE.match(s):
        return 2
    hm = HEADING_NUM_RE.match(s)
    if hm:
        return 3 if hm.group(3) else (2 if hm.group(2) else 1)
    if CN_H4_RE.match(s):
        return 4
    return None


def _text_of_xml(xml_bytes: bytes) -> str:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return ""
    parts = []
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "t" and el.text:
            parts.append(el.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag in ("br", "cr"):
            parts.append("\n")
    return "".join(parts).strip()


def _ooxml_props(z: zipfile.ZipFile) -> dict:
    meta: dict[str, str] = {}
    names = set(z.namelist())
    if "docProps/core.xml" in names:
        try:
            root = ET.fromstring(z.read("docProps/core.xml"))
            for key, tag in [
                ("creator", f"{{{DC_NS}}}creator"),
                ("lastModifiedBy", f"{{{CP_NS}}}lastModifiedBy"),
                ("title", f"{{{DC_NS}}}title"),
                ("subject", f"{{{DC_NS}}}subject"),
                ("keywords", f"{{{CP_NS}}}keywords"),
                ("category", f"{{{CP_NS}}}category"),
                ("description", f"{{{CP_NS}}}description"),
            ]:
                el = root.find(tag)
                if el is not None and el.text and el.text.strip():
                    meta[key] = el.text.strip()
        except ET.ParseError:
            pass
    if "docProps/app.xml" in names:
        try:
            root = ET.fromstring(z.read("docProps/app.xml"))
            for key, tag in [("Company", f"{{{EP_NS}}}Company"), ("Manager", f"{{{EP_NS}}}Manager")]:
                el = root.find(tag)
                if el is not None and el.text and el.text.strip():
                    meta[key] = el.text.strip()
        except ET.ParseError:
            pass
    if "docProps/custom.xml" in names:
        try:
            root = ET.fromstring(z.read("docProps/custom.xml"))
            for prop in root:
                if prop.tag.split("}")[-1] != "property":
                    continue
                pname = (prop.get("name") or "").strip()
                if not pname:
                    continue
                val = "".join(x.text or "" for x in prop.iter()).strip()
                if val:
                    meta[f"custom:{pname}"] = val
        except ET.ParseError:
            pass
    return meta


def _load_style_map(z: zipfile.ZipFile) -> dict[str, tuple[str, int | None]]:
    """解析 word/styles.xml，返回 styleId -> (styleName, outlineLevel[1-based])。"""
    smap: dict[str, tuple[str, int | None]] = {}
    if "word/styles.xml" not in z.namelist():
        return smap
    try:
        root = ET.fromstring(z.read("word/styles.xml"))
    except ET.ParseError:
        return smap
    for st in root.findall(f"{{{W_NS}}}style"):
        if st.get(f"{{{W_NS}}}type") not in ("paragraph", None):
            continue
        sid = st.get(f"{{{W_NS}}}styleId", "")
        if not sid:
            continue
        name_el = st.find(f"{{{W_NS}}}name")
        sname = name_el.get(f"{{{W_NS}}}val", "") if name_el is not None else ""
        lvl: int | None = None
        ppr = st.find(f"{{{W_NS}}}pPr")
        if ppr is not None:
            ol = ppr.find(f"{{{W_NS}}}outlineLvl")
            if ol is not None and ol.get(f"{{{W_NS}}}val", "").isdigit():
                v = int(ol.get(f"{{{W_NS}}}val", "9"))
                if 0 <= v <= 8:
                    lvl = v + 1
        if lvl is None and sname:
            m = STYLE_HEADING_RE.match(sname.strip())
            if m:
                lvl = int(m.group(1))
        smap[sid] = (sname, lvl)
    return smap


def _p_style_and_level(
    p: ET.Element, style_map: dict[str, tuple[str, int | None]]
) -> tuple[str, int | None, str | None]:
    ppr = p.find(f"{{{W_NS}}}pPr")
    style_id, style_name, level, num = "", "", None, None
    ilvl_val: int | None = None
    if ppr is not None:
        ps = ppr.find(f"{{{W_NS}}}pStyle")
        if ps is not None:
            style_id = ps.get(f"{{{W_NS}}}val", "")
        np = ppr.find(f"{{{W_NS}}}numPr")
        if np is not None:
            ilvl = np.find(f"{{{W_NS}}}ilvl")
            nid = np.find(f"{{{W_NS}}}numId")
            num = nid.get(f"{{{W_NS}}}val") if nid is not None else None
            if ilvl is not None and ilvl.get(f"{{{W_NS}}}val", "").isdigit():
                ilvl_val = int(ilvl.get(f"{{{W_NS}}}val")) + 1
        outline = ppr.find(f"{{{W_NS}}}outlineLvl")
        if outline is not None and outline.get(f"{{{W_NS}}}val", "").isdigit():
            ov = int(outline.get(f"{{{W_NS}}}val", "9"))
            if 0 <= ov <= 8:
                level = ov + 1

    mapped_lvl = None
    if style_id in style_map:
        style_name, mapped_lvl = style_map[style_id]
    if level is None and mapped_lvl is not None:
        level = mapped_lvl
    if level is None:
        for cand in (style_name, style_id):
            if not cand:
                continue
            m = STYLE_HEADING_RE.match(cand.strip())
            if m:
                level = int(m.group(1))
                break
    # 仅在未命中显式大纲层级且样式非普通正文时，谨慎参考 numPr
    if level is None and ilvl_val is not None and re.search(r"Heading|标题", f"{style_name} {style_id}", re.I):
        level = ilvl_val

    display_style = style_name or style_id
    return display_style, level, num


def _p_text(p: ET.Element) -> str:
    parts = []
    for el in p.iter():
        tag = el.tag.split("}")[-1]
        if tag == "t" and el.text:
            parts.append(el.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag in ("br", "cr"):
            parts.append("\n")
    return "".join(parts).strip()


def _p_has_bold(p: ET.Element) -> bool:
    for rpr in p.iter(f"{{{W_NS}}}rPr"):
        b = rpr.find(f"{{{W_NS}}}b")
        if b is not None and b.get(f"{{{W_NS}}}val", "1") not in ("0", "false"):
            return True
    return False


def extract_docx(path: Path) -> dict:
    blocks = []
    headers, footers = [], []
    hidden = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        meta = _ooxml_props(z)
        style_map = _load_style_map(z)
        for name in sorted(names):
            if re.match(r"word/(header|footer)\d*\.xml$", name):
                txt = _text_of_xml(z.read(name))
                if txt:
                    (headers if "header" in name else footers).append({"part": name, "text": txt})
            if name in ("word/comments.xml", "word/footnotes.xml", "word/endnotes.xml"):
                txt = _text_of_xml(z.read(name))
                if txt:
                    trunc = len(txt) > 15000
                    hidden.append({"part": name, "text": txt[:15000], "truncated": trunc})
        media = [n for n in names if n.startswith("word/media/") and not n.endswith("/")]
        if "word/document.xml" not in names:
            return {"blocks": [], "meta": meta, "headers": headers, "footers": footers,
                    "hidden": hidden, "images": len(media), "tables": 0, "error": "缺少 word/document.xml"}
        root = ET.fromstring(z.read("word/document.xml"))
        body = root.find(f"{{{W_NS}}}body")
        p_idx = 0
        t_idx = 0

        def walk_container(container: ET.Element) -> None:
            nonlocal p_idx, t_idx
            for child in container:
                tag = child.tag.split("}")[-1]
                if tag == "p":
                    p_idx += 1
                    text = _p_text(child)
                    if not text:
                        continue
                    style, level, num = _p_style_and_level(child, style_map)
                    if level is None:
                        level = _infer_heading_level_from_text(text)
                        if level is None and re.search(r"Heading|标题", style, re.I):
                            level = 1
                    blocks.append({
                        "idx": len(blocks), "loc": f"段落#{p_idx}", "type": "paragraph",
                        "text": text, "style": style, "level": level, "numId": num,
                        "bold": _p_has_bold(child),
                    })
                elif tag == "tbl":
                    t_idx += 1
                    cur_t = t_idx
                    for r_i, tr in enumerate(child.findall(f"{{{W_NS}}}tr"), start=1):
                        cells = []
                        for tc in tr.findall(f"{{{W_NS}}}tc"):
                            # 递归提取单元格内所有段落（含内容控件 w:sdt 与嵌套表）
                            ctext = " ".join(_p_text(p) for p in tc.iter(f"{{{W_NS}}}p") if _p_text(p))
                            cells.append(ctext)
                        row = " | ".join(cells).strip()
                        if row.strip(" |"):
                            blocks.append({
                                "idx": len(blocks), "loc": f"表{cur_t}-第{r_i}行", "type": "table_row",
                                "text": row, "style": "", "level": None, "numId": None, "bold": False,
                            })
                elif tag == "sdt":
                    sdt_c = child.find(f"{{{W_NS}}}sdtContent")
                    if sdt_c is not None:
                        walk_container(sdt_c)

        if body is not None:
            walk_container(body)
    return {"blocks": blocks, "meta": meta, "headers": headers, "footers": footers,
            "hidden": hidden, "images": len(media), "tables": t_idx}


def extract_pdf(path: Path) -> dict:
    blocks, meta = [], {}
    images = 0
    try:
        try:
            import fitz as pymupdf  # type: ignore
        except ImportError:
            import pymupdf  # type: ignore
        doc = pymupdf.open(str(path))
        meta = {k: str(v) for k, v in (doc.metadata or {}).items() if v}
        for i, page in enumerate(doc, start=1):
            txt = page.get_text("text") or ""
            images += len(page.get_images(full=True))
            for line in txt.splitlines():
                line = line.strip()
                if not line:
                    continue
                level = _infer_heading_level_from_text(line)
                blocks.append({
                    "idx": len(blocks), "loc": f"第{i}页", "type": "paragraph",
                    "text": line, "style": "", "level": level, "numId": None, "bold": False,
                })
        doc.close()
    except ImportError:
        try:
            out = subprocess.check_output(
                ["pdftotext", "-layout", str(path), "-"], stderr=subprocess.DEVNULL
            ).decode("utf-8", errors="replace")
            for i, page in enumerate(out.split("\f"), start=1):
                for line in page.splitlines():
                    line = line.strip()
                    if line:
                        blocks.append({"idx": len(blocks), "loc": f"第{i}页", "type": "paragraph",
                                       "text": line, "style": "",
                                       "level": _infer_heading_level_from_text(line),
                                       "numId": None, "bold": False})
        except Exception as e:
            return {"blocks": [], "meta": {}, "headers": [], "footers": [], "hidden": [],
                    "images": 0, "tables": 0, "error": f"PDF 解析失败（需安装 pymupdf 或 pdftotext）：{e}"}
    return {"blocks": blocks, "meta": meta, "headers": [], "footers": [], "hidden": [],
            "images": images, "tables": 0}


def extract_xlsx(path: Path) -> dict:
    blocks = []
    meta = {}
    with zipfile.ZipFile(path) as z:
        meta = _ooxml_props(z)
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root:
                shared.append("".join(t.text or "" for t in si.iter() if t.tag.split("}")[-1] == "t"))
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rroot = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            for rel in rroot:
                rels[rel.get("Id", "")] = rel.get("Target", "")
        for sh in wb.iter():
            if sh.tag.split("}")[-1] != "sheet":
                continue
            sname = sh.get("name", "Sheet")
            target = rels.get(sh.get(f"{{{R_NS}}}id", ""), "")
            tclean = target.lstrip("/")
            spath = tclean if tclean.startswith("xl/") else "xl/" + tclean
            if spath not in names:
                continue
            sroot = ET.fromstring(z.read(spath))
            for r_i, row in enumerate(sroot.iter(), start=1):
                if row.tag.split("}")[-1] != "row":
                    continue
                row_num = row.get("r") or str(r_i)
                cells = []
                for c in row:
                    if c.tag.split("}")[-1] != "c":
                        continue
                    t = c.get("t", "")
                    v = next((x for x in c if x.tag.split("}")[-1] == "v"), None)
                    if t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter() if x.tag.split("}")[-1] == "t")
                    elif v is None or v.text is None:
                        val = ""
                    elif t == "s":
                        idx = int(v.text)
                        val = shared[idx] if idx < len(shared) else ""
                    else:
                        val = v.text
                    cells.append(val.strip())
                line = " | ".join(cells).strip(" |")
                if line:
                    blocks.append({"idx": len(blocks), "loc": f"{sname}!第{row_num}行", "type": "table_row",
                                   "text": line, "style": "", "level": None, "numId": None, "bold": False})
    return {"blocks": blocks, "meta": meta, "headers": [], "footers": [], "hidden": [],
            "images": 0, "tables": 0}


def extract_plain(path: Path) -> dict:
    text = ""
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            text = path.read_text(encoding=enc)
            break
        except (UnicodeDecodeError, UnicodeError):
            continue
    blocks = []
    for i, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        md_m = re.match(r"^(#{1,7})\s+(.+)$", line)
        if md_m:
            level = len(md_m.group(1))
            clean_text = md_m.group(2).strip()
        else:
            level = _infer_heading_level_from_text(line)
            clean_text = line
        blocks.append({"idx": len(blocks), "loc": f"第{i}行", "type": "paragraph",
                       "text": clean_text, "style": "", "level": level, "numId": None, "bold": False})
    return {"blocks": blocks, "meta": {}, "headers": [], "footers": [], "hidden": [],
            "images": 0, "tables": 0}


def extract_file(path: Path, role: str | None = None) -> dict:
    ext = path.suffix.lower()
    if ext == ".docx":
        data = extract_docx(path)
    elif ext == ".pdf":
        data = extract_pdf(path)
    elif ext == ".xlsx":
        data = extract_xlsx(path)
    elif ext in (".txt", ".md", ".csv"):
        data = extract_plain(path)
    else:
        data = {"blocks": [], "meta": {}, "headers": [], "footers": [], "hidden": [],
                "images": 0, "tables": 0,
                "error": f"暂不支持 {ext}；请先另存为 .docx / .pdf / .xlsx / .txt"}
    data["path"] = str(path.resolve())
    data["name"] = path.name
    data["ext"] = ext
    data["role"] = role or guess_role(path.name)
    data["outline"] = [
        {"level": b["level"], "loc": b["loc"], "text": b["text"]}
        for b in data["blocks"] if b.get("level") and b["type"] == "paragraph"
    ]
    return data


def main():
    configure_stdio()
    ap = argparse.ArgumentParser(description="抽取技术标/招标文件/资信标等结构化文本")
    ap.add_argument("files", nargs="*", help="待抽取文件路径")
    ap.add_argument("--dir", help="批量抽取目录内所有支持的文件")
    ap.add_argument("--out", required=True, help="输出 JSON 路径")
    ap.add_argument("--roles", help="角色覆盖 JSON，如 '{\"技术标.docx\":\"技术标\"}'")
    args = ap.parse_args()

    paths = [Path(p) for p in args.files]
    if args.dir:
        d = Path(args.dir)
        for ext in ("*.docx", "*.pdf", "*.xlsx", "*.txt", "*.md"):
            paths.extend(sorted(d.glob(ext)))
    paths = [p for p in paths if p.is_file()]
    if not paths:
        print("未找到可抽取文件", file=sys.stderr)
        sys.exit(2)
    roles = {}
    if args.roles:
        try:
            roles = json.loads(args.roles)
        except json.JSONDecodeError as e:
            print(f"--roles 解析失败：{e}", file=sys.stderr)
            sys.exit(2)
    result = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "files": [extract_file(p, roles.get(p.name) or roles.get(str(p))) for p in paths],
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for f in result["files"]:
        print(f"[{f['role']}] {f['name']}: {len(f['blocks'])} 块, {len(f['outline'])} 标题, "
              f"{f.get('error', 'OK')}")
    print(f"→ {out}")


if __name__ == "__main__":
    main()
