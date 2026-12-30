#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""技术标图表率统计：图表率 =（图片数量 + 表格数量）/ 文件总页数。

口径（默认，与人工审核一致）：
- DOCX：图片按文档内实际插入的图片对象数计（DrawingML a:blip + 有效 VML v:imagedata，
  重复引用按出现次数计；空 VML 占位不计），表格按全部 w:tbl（含嵌套）计，
  页数取 docProps/app.xml 的 <Pages>（保存时写入的元数据）。
- PDF：页数取页面树（精确）；图片按每页图像对象出现次数计；表格用 pymupdf 的
  find_tables() 版面识别，跨页续表按 1 个计，属估算值。

仅依赖标准库；PDF 统计需要 pymupdf（缺失时图片与页数仍可统计，表格标记为不可得）。

用法：
    python calc_chart_rate.py --file 技术标.docx
    python calc_chart_rate.py --file a.docx --file b.pdf --out chart_rate.json
    python calc_chart_rate.py --dir ./bid_files
    python calc_chart_rate.py --file 技术标.docx --unique-images --exclude-header-footer
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
V_NS = "{urn:schemas-microsoft-com:vml}"
R_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
EP_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _rels_map(z: zipfile.ZipFile, part: str) -> dict[str, tuple[str, str]]:
    """返回 part 的关系 id -> (target, type)。"""
    dirname, basename = os.path.split(part)
    rels_path = f"{dirname}/_rels/{basename}.rels" if dirname else f"_rels/{basename}.rels"
    if rels_path not in z.namelist():
        return {}
    try:
        root = ET.fromstring(z.read(rels_path))
    except ET.ParseError:
        return {}
    return {
        el.get("Id"): (el.get("Target", ""), el.get("Type", ""))
        for el in root
        if el.tag.endswith("}Relationship") or el.tag == "Relationship"
    }


def _app_props(z: zipfile.ZipFile) -> dict[str, str]:
    if "docProps/app.xml" not in z.namelist():
        return {}
    try:
        root = ET.fromstring(z.read("docProps/app.xml"))
    except ET.ParseError:
        return {}
    return {el.tag.split("}")[-1]: (el.text or "") for el in root}


def stat_docx(path: str, exclude_header_footer: bool = False, unique_images: bool = False) -> dict:
    notes = []
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        app = _app_props(z)
        parts = [n for n in names if n.startswith("word/") and n.endswith(".xml")]
        if exclude_header_footer:
            parts = [n for n in parts if not (os.path.basename(n).startswith("header")
                                              or os.path.basename(n).startswith("footer"))]

        blips = 0
        vml_images = 0
        all_blip_targets = set()
        all_vml_targets = set()
        tables = 0
        top_tables = 0
        text_chars = 0

        for part in parts:
            try:
                root = ET.fromstring(z.read(part))
            except ET.ParseError:
                notes.append(f"XML 解析失败：{part}")
                continue
            rels = _rels_map(z, part)
            tables += len(root.findall(".//" + W_NS + "tbl"))
            if part == "word/document.xml":
                body = root.find(W_NS + "body")
                if body is not None:
                    top_tables = len(body.findall(W_NS + "tbl"))
                text_chars = sum(len(t.text or "") for t in root.findall(".//" + W_NS + "t"))
            for blip in root.findall(".//" + A_NS + "blip"):
                rid = blip.get(R_NS + "embed")
                if not rid:
                    continue
                target, rtype = rels.get(rid, ("", ""))
                if target and "media/" in target:
                    blips += 1
                    all_blip_targets.add(target)
            for img in root.findall(".//" + V_NS + "imagedata"):
                rid = img.get(R_NS + "id")
                if not rid:
                    continue
                target, rtype = rels.get(rid, ("", ""))
                if rtype.endswith("/image") or "media/" in target:
                    vml_images += 1
                    all_vml_targets.add(target)

        media_files = [n for n in names if n.startswith("word/media/") and not n.endswith("/")]
        unique_targets = all_blip_targets | all_vml_targets
        images = blips + vml_images
        if unique_images:
            images = len(unique_targets)
            notes.append("图片口径：按唯一图片引用目标去重")

        try:
            pages = int(app.get("Pages", "0") or 0) or None
        except ValueError:
            pages = None
        if pages is None:
            notes.append("页数元数据（docProps/app.xml/Pages）缺失，无法计算图表率；"
                         "请在 WPS/Word 中打开确认页数后重算")

        app_chars = int(app.get("Characters", "0") or 0)
        if app_chars and text_chars > 10 * app_chars:
            notes.append("文档属性中的字数统计与正文明显不符，Pages 可能未随最终稿刷新，"
                         "请以办公软件打开后的实际页数为准")

        if blips + vml_images > len(media_files):
            notes.append("存在重复引用的图片，按出现次数计大于唯一图片文件数")

        rate = (images + tables) / pages if pages and pages > 0 else None
        return {
            "file": str(path),
            "format": "docx",
            "images": images,
            "images_drawingml": blips,
            "images_vml": vml_images,
            "unique_image_files": len(media_files),
            "tables": tables,
            "tables_top_level": top_tables,
            "pages": pages,
            "page_basis": "docProps/app.xml/Pages（保存时元数据）",
            "chart_rate": round(rate, 6) if rate is not None else None,
            "chart_rate_percent": round(rate * 100, 2) if rate is not None else None,
            "notes": notes,
        }


def stat_pdf(path: str, exclude_header_footer: bool = False, unique_images: bool = False) -> dict:
    try:
        import fitz  # pymupdf
    except ImportError:
        return {
            "file": str(path),
            "format": "pdf",
            "images": None,
            "tables": None,
            "pages": None,
            "chart_rate": None,
            "chart_rate_percent": None,
            "notes": ["需要安装 pymupdf 才能统计 PDF；或先提供同内容 DOCX 版本"],
        }

    notes = ["PDF 表格数量由版面识别估算，无框线/合并单元格/跨页表格可能与 Word 有偏差"]
    doc = fitz.open(path)
    pages = len(doc)
    img_count = 0
    xrefs: set[int] = set()
    tbl_count = 0
    table_method = "pymupdf.find_tables"
    prev_last = None

    for page in doc:
        height = page.rect.height
        for img in page.get_images(full=True):
            xref = img[0]
            if exclude_header_footer:
                rects = page.get_image_rects(xref)
                if rects and all((r.y1 < height * 0.08 or r.y0 > height * 0.92) for r in rects):
                    continue
            if unique_images:
                xrefs.add(xref)
                continue
            img_count += 1
        try:
            found = page.find_tables().tables
        except Exception:
            table_method = "unavailable"
            notes.append("当前 pymupdf 版本不支持 find_tables()，表格数不可得")
            found = None
        if found is None:
            continue
        last = None
        for tab in found:
            bbox = tab.bbox
            cols = len(tab.header.names or []) if hasattr(tab, "header") else 0
            sig = (cols, round(bbox[0]), round(bbox[2]))
            if (prev_last and prev_last[0] == sig and prev_last[1] > prev_last[2] * 0.85
                    and bbox[1] < height * 0.12):
                continue
            tbl_count += 1
            last = (sig, bbox[3], height)
        if last:
            prev_last = last
        else:
            prev_last = None

    images = len(xrefs) if unique_images else img_count
    if unique_images:
        notes.append("图片口径：按唯一图片对象（xref）去重")
    if exclude_header_footer:
        notes.append("已排除页眉/页脚区域（上下各 8%）的图片")
    if table_method == "unavailable":
        tables = None
    else:
        tables = tbl_count
    rate = (images + tables) / pages if pages and tables is not None else None
    return {
        "file": str(path),
        "format": "pdf",
        "images": images,
        "tables": tables,
        "pages": pages,
        "page_basis": "PDF 页面树（精确）",
        "table_basis": table_method,
        "chart_rate": round(rate, 6) if rate is not None else None,
        "chart_rate_percent": round(rate * 100, 2) if rate is not None else None,
        "notes": notes,
    }


def stat_file(path: str, exclude_header_footer: bool = False, unique_images: bool = False) -> dict:
    ext = Path(path).suffix.lower()
    if ext == ".docx":
        return stat_docx(path, exclude_header_footer=exclude_header_footer, unique_images=unique_images)
    if ext == ".pdf":
        return stat_pdf(path, exclude_header_footer=exclude_header_footer, unique_images=unique_images)
    return {
        "file": str(path),
        "format": ext.lstrip(".") or "unknown",
        "images": None,
        "tables": None,
        "pages": None,
        "chart_rate": None,
        "chart_rate_percent": None,
        "notes": [f"暂不支持 {ext} 直接统计，请提供 .docx 或 .pdf（.doc 请先另存为 .docx）"],
    }


def main() -> int:
    configure_stdio()
    ap = argparse.ArgumentParser(description="计算技术标图表率 =（图片数量+表格数量）/文件总页数")
    ap.add_argument("--file", action="append", default=[], help="待统计文件（可重复传入）")
    ap.add_argument("--dir", help="批量统计目录内所有 .docx/.pdf 文件（不递归）")
    ap.add_argument("--out", help="结果 JSON 输出路径")
    ap.add_argument("--exclude-header-footer", action="store_true", help="排除页眉页脚区域图片")
    ap.add_argument("--unique-images", action="store_true", help="重复图片按唯一对象去重")
    args = ap.parse_args()

    files = list(args.file)
    if args.dir:
        files += [str(p) for p in sorted(Path(args.dir).iterdir())
                  if p.suffix.lower() in (".docx", ".pdf")]
    if not files:
        ap.print_help()
        return 2

    results = [stat_file(f, exclude_header_footer=args.exclude_header_footer,
                         unique_images=args.unique_images) for f in files]
    for r in results:
        rate = f"{r['chart_rate_percent']:.2f}%" if r["chart_rate_percent"] is not None else "无法计算"
        print(f"{Path(r['file']).name}: 图片 {r['images']} + 表格 {r['tables']} "
              f"/ 页数 {r['pages']} = {rate}")
        for note in r["notes"]:
            print(f"  - 提示：{note}")
        if r.get("chart_rate_percent") is not None and r["chart_rate_percent"] > 100:
            print("  - 说明：图表率大于 100% 属正常，表示平均每页超过 1 个图表，非计算错误")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"结果已写入：{args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
