#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
技术标 Word (.docx) 双层排版审计脚本：
- Layer 1（XML 秒级全检）：ZIP 完整性、样式分布与未定义样式、非绘图空段落、分页符位置、
  模板字节一致性（可选 --template）、暗标合规定律（页眉页脚/批注修订/作者元数据/加粗斜体下划线/非黑色/空格）。
- Layer 2（可选 --word-com，仅 Windows MS Word）：真实总页数、总字数、逐页底部留白比例统计
  （区分“章内异常超 1/3 空白页”与“章末自然留白页”）、以及指定标题关键词的实际渲染样式与多级编号序列抽检。
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from lxml import etree

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def w(tag):
    return f"{{{W_NS}}}{tag}"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def run_xml_audit(docx_path, args):
    if not os.path.exists(docx_path):
        raise FileNotFoundError(f"待检文件不存在：{docx_path}")

    report = {
        "docx_path": os.path.abspath(docx_path),
        "zip_ok": False,
        "style_counts": {},
        "undefined_styles": [],
        "empty_non_drawing_paras": 0,
        "pagebreak_items": [],
        "unexpected_pagebreaks": [],
        "br_count": 0,
        "template_match": None,
        "dark_bid": None,
    }

    with zipfile.ZipFile(docx_path, "r") as z:
        bad = z.testzip()
        report["zip_ok"] = bad is None
        names = set(z.namelist())

        styles_bytes = z.read("word/styles.xml")
        styles_root = etree.fromstring(styles_bytes)
        defined_sids = {}
        sid_to_name = {}
        heading_sids = set()
        for st in styles_root.findall("./w:style", NS):
            sid = st.get(w("styleId"))
            if sid:
                name_el = st.find("./w:name", NS)
                sname = ((name_el.get(w("val")) if name_el is not None else "") or "").strip()
                defined_sids[sid] = sname
                sid_to_name[sid] = sname
                if re.match(r"^(heading|标题)\s*[1-9]$", sname.lower()):
                    heading_sids.add(sid)

        doc_root = etree.fromstring(z.read("word/document.xml"))
        report["br_count"] = len(doc_root.xpath(".//w:br[not(@w:type='page')]", namespaces=NS))

        body = doc_root.find("./w:body", NS)
        p_idx = 0
        for el in body:
            tag_local = etree.QName(el).localname
            if tag_local == "p":
                p_idx += 1
                ps = el.find("./w:pPr/w:pStyle", NS)
                sid = ps.get(w("val")) if ps is not None else "(none)"
                report["style_counts"][sid] = report["style_counts"].get(sid, 0) + 1
                if sid != "(none)" and sid not in defined_sids and sid not in report["undefined_styles"]:
                    report["undefined_styles"].append(sid)

                txt = "".join(el.xpath(".//w:t/text()", namespaces=NS))
                has_drawing = bool(el.xpath(".//w:drawing|.//w:pict", namespaces=NS))
                has_page_br = bool(el.xpath(".//w:br[@w:type='page']", namespaces=NS))
                has_pbb = el.find("./w:pPr/w:pageBreakBefore", NS) is not None

                if not txt.strip() and not has_drawing and not has_page_br:
                    report["empty_non_drawing_paras"] += 1

                if has_pbb or has_page_br:
                    sname = sid_to_name.get(sid, sid)
                    item = {
                        "para_index": p_idx,
                        "style": f"{sid}({sname})",
                        "text_preview": txt.strip()[:40],
                    }
                    report["pagebreak_items"].append(item)
                    is_h1 = sname.lower() in ("heading 1", "标题 1")
                    is_app = re.match(r"^(附表|附录)", txt.strip()) is not None
                    if not (is_h1 or is_app):
                        report["unexpected_pagebreaks"].append(item)
            elif tag_local == "tbl":
                if el.xpath("./w:tr[1]/w:tc[1]/w:p[1]/w:pPr/w:pageBreakBefore", namespaces=NS):
                    preview = "".join(el.xpath("./w:tr[1]//w:t/text()", namespaces=NS)).strip()[:40]
                    report["pagebreak_items"].append({
                        "para_index": p_idx,
                        "style": "table(row1)",
                        "text_preview": preview,
                    })

        if args.template:
            with zipfile.ZipFile(args.template, "r") as zt:
                tpl_styles = zt.read("word/styles.xml")
                tpl_num = zt.read("word/numbering.xml") if "word/numbering.xml" in zt.namelist() else b""
                cur_num = z.read("word/numbering.xml") if "word/numbering.xml" in names else b""
                report["template_match"] = {
                    "template_path": os.path.abspath(args.template),
                    "styles_sha256_equal": sha256(styles_bytes) == sha256(tpl_styles),
                    "numbering_sha256_equal": sha256(cur_num) == sha256(tpl_num),
                }

        if args.dark_bid:
            hdr_ftr_parts = [n for n in names if re.match(r"^word/(header|footer).*\.xml$", n)]
            hdr_ftr_refs = len(doc_root.xpath(".//w:headerReference|.//w:footerReference", namespaces=NS))
            revisions = len(doc_root.xpath(".//w:ins|.//w:del", namespaces=NS))
            comments_part = "word/comments.xml" in names

            meta_dirty = []
            if "docProps/core.xml" in names:
                core_root = etree.fromstring(z.read("docProps/core.xml"))
                for tag in ("creator", "lastModifiedBy", "title", "subject", "description"):
                    for el in core_root.xpath(f".//*[local-name()='{tag}']"):
                        if (el.text or "").strip():
                            meta_dirty.append(f"core:{tag}={el.text.strip()}")
            if "docProps/app.xml" in names:
                app_root = etree.fromstring(z.read("docProps/app.xml"))
                for tag in ("Company", "Manager"):
                    for el in app_root.xpath(f".//*[local-name()='{tag}']"):
                        if (el.text or "").strip():
                            meta_dirty.append(f"app:{tag}={el.text.strip()}")
            if "docProps/custom.xml" in names:
                found_prop = False
                try:
                    cust_root = etree.fromstring(z.read("docProps/custom.xml"))
                    for prop in cust_root:
                        pname = (prop.get("name") or "").strip()
                        pval = "".join(prop.itertext()).strip()
                        if pname or pval:
                            meta_dirty.append(f"custom:{pname or 'unknown'}={pval[:40]}")
                            found_prop = True
                except Exception:
                    pass
                if not found_prop:
                    meta_dirty.append("custom:docProps/custom.xml存在")
            custom_xml_parts = [n for n in names if n.startswith("customXml/") and n.endswith(".xml")]
            for cxn in custom_xml_parts:
                meta_dirty.append(f"customXml:{cxn}")

            # 统计样式+正文内的加粗/斜体/下划线/非黑颜色（覆盖顶层与表格内所有段落引用样式）
            used_sids = set(report["style_counts"].keys()) - {"(none)"}
            for ps in doc_root.xpath(".//w:tbl//w:p/w:pPr/w:pStyle", namespaces=NS):
                sv = ps.get(w("val"))
                if sv:
                    used_sids.add(sv)
            format_violations = []
            for st in styles_root.findall("./w:style", NS):
                sid = st.get(w("styleId"))
                if sid not in used_sids:
                    continue
                for tag in ("b", "bCs", "i", "iCs", "u", "highlight"):
                    el = st.find(f"./w:rPr/w:{tag}", NS)
                    if el is not None and el.get(w("val"), "1") not in ("0", "false", "none"):
                        format_violations.append(f"style:{sid}:{tag}")
                col = st.find("./w:rPr/w:color", NS)
                if col is not None and col.get(w("val"), "000000").upper() not in ("000000", "AUTO"):
                    format_violations.append(f"style:{sid}:color={col.get(w('val'))}")

            for tag in ("b", "bCs", "i", "iCs", "u", "highlight"):
                for el in doc_root.xpath(f".//w:rPr/w:{tag}", namespaces=NS):
                    if el.get(w("val"), "1") not in ("0", "false", "none"):
                        format_violations.append(f"doc:{tag}")
            for col in doc_root.xpath(".//w:rPr/w:color", namespaces=NS):
                val = (col.get(w("val")) or "000000").upper()
                if val not in ("000000", "AUTO"):
                    format_violations.append(f"doc:color={val}")

            tab_count = len(doc_root.xpath(".//w:body//w:tab", namespaces=NS))
            space_hits = 0
            if args.expect_spaces_zero:
                for t_el in doc_root.xpath(".//w:body//w:t", namespaces=NS):
                    if re.search(r"[ \t\u3000\xa0]", t_el.text or ""):
                        space_hits += 1

            # 暗标插图色彩检测（检测 word/media/* 是否存在彩色像素）
            color_images = []
            image_check_note = "已检查"
            media_imgs = [n for n in names if n.startswith("word/media/") and not n.endswith("/")]
            if media_imgs:
                try:
                    import io as _io
                    from PIL import Image as _PILImage
                    for mn in media_imgs:
                        if os.path.splitext(mn)[1].lower() not in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".tif", ".tiff"):
                            continue
                        with _PILImage.open(_io.BytesIO(z.read(mn))) as im:
                            if im.mode in ("1", "L"):
                                continue
                            rgb = im.convert("RGB")
                            rgb.thumbnail((400, 400))
                            if any(r != g or g != b for r, g, b in rgb.getdata()):
                                color_images.append(mn)
                except ImportError:
                    image_check_note = "未安装 Pillow，未检查插图色彩"
                except Exception as _ie:
                    image_check_note = f"插图色彩检查异常：{_ie}"

            report["dark_bid"] = {
                "header_footer_parts": hdr_ftr_parts,
                "header_footer_refs": hdr_ftr_refs,
                "revisions_count": revisions,
                "comments_part_exists": comments_part,
                "metadata_dirty": meta_dirty,
                "format_violations": format_violations[:30],
                "format_violations_total": len(format_violations),
                "tab_count": tab_count,
                "space_hits": space_hits if args.expect_spaces_zero else None,
                "color_images": color_images,
                "image_check_note": image_check_note,
            }

    return report


PS_WORD_AUDIT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$docxPath = $env:AUDIT_DOCX_PATH
$threshold = [double]$env:AUDIT_BLANK_THRESHOLD
$keywordsRaw = $env:AUDIT_SAMPLE_KEYWORDS

$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($docxPath, $false, $true)
    try { $word.ActiveWindow.View.Type = 3 } catch {}
    $doc.Repaginate()

    $totalPages = [int]$doc.ComputeStatistics(2)
    $totalWords = [int]$doc.ComputeStatistics(0)
    $pageH = [double]$doc.PageSetup.PageHeight
    $topM = [double]$doc.PageSetup.TopMargin
    $botM = [double]$doc.PageSetup.BottomMargin
    $printableH = [Math]::Max(1.0, $pageH - $topM - $botM)
    $printableBottom = $pageH - $botM

    $blankPages = @()
    $pageStarts = New-Object int[] ($totalPages + 2)
    for ($p = 1; $p -le $totalPages; $p++) {
        $r = $doc.GoTo(1, 1, $p)
        $pageStarts[$p] = [int]$r.Start
    }
    $pageStarts[$totalPages + 1] = [int]$doc.Content.End

    for ($p = 1; $p -le $totalPages; $p++) {
        $sPos = $pageStarts[$p]
        $ePos = $pageStarts[$p + 1]
        if ($ePos -le $sPos) { continue }

        # 查找本页末尾有效内容位置（回退避开分页尾换行）
        $probePos = [Math]::Max($sPos, $ePos - 1)
        if ($p -lt $totalPages -and ($ePos - $sPos) -ge 2) {
            $probePos = $ePos - 2
        }
        $rLast = $doc.Range($probePos, $probePos + 1)
        $yTop = [double]$rLast.Information(6)
        $lineStep = 25.0
        try {
            $ls = [double]$rLast.Paragraphs.First.LineSpacing
            if ($ls -gt 8.0 -and $ls -lt 80.0) { $lineStep = $ls }
        } catch {}
        $contentBottomY = $yTop + $lineStep

        $pageRng = $doc.Range($sPos, $ePos)
        if ($pageRng.InlineShapes.Count -gt 0) {
            foreach ($shp in $pageRng.InlineShapes) {
                try {
                    $sy = [double]$shp.Range.Information(6)
                    $sh = [double]$shp.Height
                    if ($sy -gt 0 -and ($sy + $sh) -gt $contentBottomY) {
                        $contentBottomY = $sy + $sh
                    }
                } catch {}
            }
        }

        if ($yTop -gt 0) {
            $blankH = $printableBottom - $contentBottomY
            $blankRatio = [Math]::Max(0.0, [Math]::Min(1.0, $blankH / $printableH))
            if ($blankRatio -gt $threshold) {
                $nextIsH1 = ($p -eq $totalPages)
                $nextHead = $(if ($p -eq $totalPages) { '（全书末页）' } else { '' })
                if ($p -lt $totalPages) {
                    $nRng = $doc.Range($ePos, [Math]::Min([int]$doc.Content.End, $ePos + 80))
                    try {
                        $nPara = $nRng.Paragraphs.First
                        $nStyle = [string]$nPara.Style.NameLocal
                        $nextHead = ($nPara.Range.Text -replace '[\r\n\x07]', '').Trim()
                        if ($nextHead.Length -gt 35) { $nextHead = $nextHead.Substring(0, 35) }
                        if ($nStyle -match '^(标题\s*1|Heading\s*1)$' -or $nextHead -match '^(附表|附录)') {
                            $nextIsH1 = $true
                        }
                    } catch {}
                }
                $lastPreview = ''
                try {
                    $lPara = $rLast.Paragraphs.First
                    $lastPreview = ($lPara.Range.Text -replace '[\r\n\x07]', '').Trim()
                    if ($lastPreview.Length -gt 30) { $lastPreview = $lastPreview.Substring(0, 30) }
                } catch {}

                $blankPages += [PSCustomObject]@{
                    page = $p
                    blank_pct = [Math]::Round($blankRatio * 100, 1)
                    is_chapter_end = $nextIsH1
                    last_line = $lastPreview
                    next_head = $nextHead
                }
            }
        }
    }

    $samples = @()
    if ($keywordsRaw) {
        $kws = $keywordsRaw -split ',' | ForEach-Object { $_.Trim() } | Where-Object { $_ }
        foreach ($kw in $kws) {
            $hitCount = 0
            foreach ($para in $doc.Paragraphs) {
                $t = ($para.Range.Text -replace '[\r\n\x07]', '').Trim()
                if ($t -like "*$kw*") {
                    $samples += [PSCustomObject]@{
                        keyword = $kw
                        style = [string]$para.Style.NameLocal
                        list_num = [string]$para.Range.ListFormat.ListString
                        text = $(if ($t.Length -gt 48) { $t.Substring(0, 48) } else { $t })
                    }
                    $hitCount++
                    if ($hitCount -ge 4) { break }
                }
            }
        }
    }

    $res = [PSCustomObject]@{
        real_pages = $totalPages
        real_words = $totalWords
        blank_pages = $blankPages
        samples = $samples
    }
    $res | ConvertTo-Json -Depth 5 -Compress
}
finally {
    try { if ($doc -ne $null) { $doc.Close(0) | Out-Null } } catch {}
    try { if ($word -ne $null) { $word.Quit() | Out-Null } } catch {}
}
"""


def run_word_com_audit(docx_path, blank_threshold, sample_keywords):
    if os.name != "nt":
        return {"skipped": "Word COM 审计仅支持 Windows 平台"}

    fd, ps_path = tempfile.mkstemp(suffix=".ps1", prefix="audit_word_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig") as f:
            f.write(PS_WORD_AUDIT)

        env = dict(os.environ)
        env["AUDIT_DOCX_PATH"] = os.path.abspath(docx_path)
        env["AUDIT_BLANK_THRESHOLD"] = str(blank_threshold)
        env["AUDIT_SAMPLE_KEYWORDS"] = sample_keywords or ""

        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_path],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"Word COM 执行失败 (exit={proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}")

        out = proc.stdout.strip()
        last_line = [l.strip() for l in out.splitlines() if l.strip().startswith("{")][-1]
        data = json.loads(last_line)
        # PowerShell 单个元素数组可能序列化成 dict，统一归一化为 list
        for key in ("blank_pages", "samples"):
            val = data.get(key)
            if val is None:
                data[key] = []
            elif isinstance(val, dict):
                data[key] = [val]
        return data
    finally:
        if os.path.exists(ps_path):
            try:
                os.remove(ps_path)
            except OSError:
                pass


def render_markdown_report(xml_res, com_res, blank_threshold):
    lines = [
        "# 技术标 Word 排版校验报告",
        "",
        f"- **待检文档**：`{xml_res['docx_path']}`",
        "",
        "## 一、XML 静态核查结果",
        "",
        f"- **ZIP 包完整性**：`{'PASS' if xml_res['zip_ok'] else 'FAIL'}`",
        f"- **未定义样式引用数**：`{len(xml_res['undefined_styles'])}` {xml_res['undefined_styles'] or ''}",
        f"- **非绘图空段落数（空行检查）**：`{xml_res['empty_non_drawing_paras']}`",
        f"- **软换行 `<w:br/>` 数量（表头换行还原）**：`{xml_res['br_count']}`",
        f"- **各样式段落分布**：`{xml_res['style_counts']}`",
        f"- **分页符总数**：`{len(xml_res['pagebreak_items'])}`（其中非一级/非附表意外分页：`{len(xml_res['unexpected_pagebreaks'])}`）",
    ]
    if xml_res["unexpected_pagebreaks"]:
        lines.append("  - 意外分页明细：")
        for it in xml_res["unexpected_pagebreaks"][:20]:
            lines.append(f"    - 第 {it['para_index']} 段 `{it['style']}`：{it['text_preview']}")

    if xml_res["template_match"]:
        tm = xml_res["template_match"]
        lines.extend([
            "",
            "### 模板原样一致性核查",
            f"- 模板路径：`{tm['template_path']}`",
            f"- `styles.xml` SHA-256 一致：`{tm['styles_sha256_equal']}`",
            f"- `numbering.xml` SHA-256 一致：`{tm['numbering_sha256_equal']}`",
        ])

    if xml_res["dark_bid"]:
        db = xml_res["dark_bid"]
        lines.extend([
            "",
            "### 暗标红线核查",
            f"- 页眉/页脚 XML 部件：`{len(db['header_footer_parts'])}` 个，节引用数：`{db['header_footer_refs']}`",
            f"- 修订痕迹（`ins`/`del`）：`{db['revisions_count']}`，批注文件存在：`{db['comments_part_exists']}`",
            f"- 文档属性/WPS自定义属性/审查历史残留：`{db['metadata_dirty']}`",
            f"- 加粗/斜体/下划线/非黑违规总数：`{db['format_violations_total']}` {db['format_violations'] if db['format_violations'] else ''}",
            f"- 制表符 `<w:tab/>` 命中数：`{db['tab_count']}`",
            f"- 全文空格命中段落/Run 数：`{db['space_hits'] if db['space_hits'] is not None else '未开启零空格检查'}`",
            f"- 彩色插图检出数：`{len(db['color_images'])}` {db['color_images'] if db['color_images'] else ''}（{db['image_check_note']}）",
        ])

    if com_res is not None:
        lines.extend(["", "## 二、MS Word 真机分页与空白页核查", ""])
        if "skipped" in com_res:
            lines.append(f"- 状态：{com_res['skipped']}")
        else:
            bp = com_res.get("blank_pages", [])
            in_chap = [x for x in bp if not x.get("is_chapter_end")]
            chap_end = [x for x in bp if x.get("is_chapter_end")]
            pct_str = f"{blank_threshold * 100:.1f}%"
            lines.extend([
                f"- **Word 实测总页数**：**{com_res['real_pages']} 页**",
                f"- **Word 实测总字数**：**{com_res['real_words']} 字**",
                f"- **超 {pct_str} 空白页总数**：`{len(bp)}`（其中 **章内异常空白 P1 预警 `{len(in_chap)}` 页**，章末自然留白 `{len(chap_end)}` 页）",
            ])
            if in_chap:
                lines.extend(["", "### 章内异常超 1/3 空白页（P1 预警）", "", "| 页码 | 底部空白占比 | 本页末行内容 | 下一页首行 |", "| :---: | :---: | :--- | :--- |"])
                for item in in_chap[:30]:
                    lines.append(f"| 第 {item['page']} 页 | {item['blank_pct']}% | {item['last_line']} | {item['next_head']} |")
            if chap_end:
                lines.extend(["", "### 章末自然留白超 1/3 页（提示项）", "", "| 页码 | 底部空白占比 | 本章末行内容 | 下章起始标题 |", "| :---: | :---: | :--- | :--- |"])
                for item in chap_end[:30]:
                    lines.append(f"| 第 {item['page']} 页 | {item['blank_pct']}% | {item['last_line']} | {item['next_head']} |")

            samples = com_res.get("samples", [])
            if samples:
                lines.extend(["", "### 关键标题真机渲染与自动编号抽检", "", "| 关键词 | Word 渲染样式 | 自动编号 | 标题文本 |", "| :--- | :--- | :--- | :--- |"])
                for sp in samples:
                    lines.append(f"| {sp['keyword']} | `{sp['style']}` | `{sp['list_num']}` | {sp['text']} |")

    return "\n".join(lines) + "\n"


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="技术标 Word (.docx) 双层排版与暗标合规审计工具。")
    parser.add_argument("docx_path", help="待审计的 .docx 文件路径")
    parser.add_argument("--dark-bid", action="store_true", help="开启暗标合规全面审查")
    parser.add_argument("--expect-spaces-zero", action="store_true", help="要求正文中零空格")
    parser.add_argument("--template", default=None, help="比对模板文件（验证 styles/numbering 字节一致）")
    parser.add_argument("--word-com", action="store_true", help="调用 Windows MS Word COM 真机检查总页数与空白页")
    parser.add_argument("--blank-threshold", type=float, default=0.333, help="空白页预警比例阈值（默认 0.333 即 1/3）")
    parser.add_argument("--sample-keywords", default="", help="逗号分隔的关键字，用于抽检 Word 实际样式与编号")
    parser.add_argument("--strict", action="store_true", help="存在高危暗标或结构违规时返回非 0 退出码")
    parser.add_argument("-o", "--output", default=None, help="输出 Markdown 排版校验报告路径")
    args = parser.parse_args()

    xml_res = run_xml_audit(args.docx_path, args)
    com_res = (
        run_word_com_audit(args.docx_path, args.blank_threshold, args.sample_keywords)
        if args.word_com
        else None
    )
    md = render_markdown_report(xml_res, com_res, args.blank_threshold)

    if args.output:
        out_dir = os.path.dirname(os.path.abspath(args.output))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"REPORT_SAVED: {args.output}")

    print(md)
    if args.strict:
        failed = bool(xml_res["undefined_styles"] or xml_res["empty_non_drawing_paras"])
        db = xml_res.get("dark_bid") or {}
        if db:
            if (
                db["header_footer_parts"]
                or db["header_footer_refs"]
                or db["revisions_count"]
                or db["comments_part_exists"]
                or db["metadata_dirty"]
                or db["format_violations_total"]
                or db["tab_count"]
                or (db["space_hits"] or 0) > 0
                or db["color_images"]
            ):
                failed = True
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    main()
