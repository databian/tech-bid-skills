#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
招标文件关键信息与技术标标题树定向抽取脚本（纯 Python 标准库）。
支持：
1. `bid`：从 .docx 招标文件中抽取硬性红线、评标办法技术标评分表、附表清单与表头（保留换行）。
2. `headings`：从 .docx 技术标/范本中抽取各级标题树，并检测是否存在手打序号。
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W_NS}

HARD_REQ_KEYWORDS = (
    "项目名称",
    "建设地点",
    "招标范围",
    "工期",
    "质量",
    "安全",
    "文明",
    "暗标",
    "页数",
    "装订",
    "编排",
    "危大",
    "现场踏勘",
)

TECH_TABLE_COL_KEYWORDS = ("评分因素", "分值", "评分标准", "评审因素", "评审标准")
TECH_TABLE_BODY_KEYWORDS = (
    "施工组织设计",
    "技术标",
    "主要施工方案",
    "总体概述",
    "施工方案",
    "设计方案",
    "勘察",
    "总承包",
    "EPC",
    "承包人建议书",
    "承包人实施计划",
    "技术标评审",
    "技术部分",
)
PARAGRAPH_OVERVIEW_KEYWORDS = (
    "项目概况",
    "建设内容",
    "发包人要求",
    "招标范围",
    "建设规模",
    "计划工期",
    "暗标",
)
APPENDIX_TITLE_RE = re.compile(
    r"^(附表[一二三四五六七八九十百0-9]+|表\s*[0-9一二三四五六七八九十]+|格式[一二三四五六七八九十0-9]+)"
)
MANUAL_NUM_RE = re.compile(
    r"^(\d+(?:\.\d+)*[.、．\s]|（[一二三四五六七八九十0-9]+）|[一二三四五六七八九十]+、|第[一二三四五六七八九十0-9]+[章节])"
)


def configure_stdio():
    """确保 Windows 终端下 UTF-8 输出不乱码。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def w_attr(elem, name):
    return elem.get(f"{{{W_NS}}}{name}")


def extract_paragraph_text(p_elem, preserve_breaks=False):
    """提取段落纯文本；preserve_breaks=True 时把 <w:br>/<w:cr> 转为 <br>。"""
    parts = []
    for node in p_elem.iter():
        tag = node.tag
        if tag == f"{{{W_NS}}}t":
            if node.text:
                parts.append(node.text)
        elif tag in (f"{{{W_NS}}}br", f"{{{W_NS}}}cr"):
            parts.append("<br>" if preserve_breaks else "\n")
        elif tag == f"{{{W_NS}}}tab":
            parts.append(" ")
    text = "".join(parts)
    if preserve_breaks:
        text = re.sub(r"[ \t]+", " ", text).strip()
    else:
        text = re.sub(r"\s+", " ", text).strip()
    return text


def extract_cell_text(tc_elem, preserve_breaks=False):
    """提取单元格文本；保留段落或软换行标记 <br>。"""
    paras = []
    for p in tc_elem.findall("./w:p", NS):
        txt = extract_paragraph_text(p, preserve_breaks=preserve_breaks)
        if txt:
            paras.append(txt)
    # 兼容嵌套表格仅取顶层文本，避免漏文本
    if not paras:
        all_t = [t.text for t in tc_elem.findall(".//w:t", NS) if t.text]
        joined = "".join(all_t).strip()
        if joined:
            paras.append(re.sub(r"\s+", " ", joined))
    sep = "<br>" if preserve_breaks else "\n"
    return sep.join(paras).strip()


def parse_table_rows(tbl_elem, preserve_breaks=False):
    """解析表格为二维行列表，处理 gridSpan 横向合并与 vMerge 纵向合并标注。"""
    rows = []
    prev_row_vals = []
    for tr in tbl_elem.findall("./w:tr", NS):
        row = []
        col_idx = 0
        for tc in tr.findall("./w:tc", NS):
            tc_pr = tc.find("./w:tcPr", NS)
            span = 1
            vmerge_state = None
            if tc_pr is not None:
                gs = tc_pr.find("./w:gridSpan", NS)
                if gs is not None:
                    try:
                        span = max(1, int(w_attr(gs, "val") or "1"))
                    except ValueError:
                        span = 1
                vm = tc_pr.find("./w:vMerge", NS)
                if vm is not None:
                    vmerge_state = w_attr(vm, "val") or "continue"

            txt = extract_cell_text(tc, preserve_breaks=preserve_breaks)
            if vmerge_state == "continue" and not txt and col_idx < len(prev_row_vals):
                txt = prev_row_vals[col_idx]

            row.append(txt)
            for _ in range(1, span):
                row.append("")
            col_idx += span
        if any(cell.strip() for cell in row):
            rows.append(row)
            prev_row_vals = row
    return rows


def get_style_map(zip_file):
    """读取 word/styles.xml 构建 styleId -> (styleName, outlineLvl) 映射。"""
    smap = {}
    if "word/styles.xml" not in zip_file.namelist():
        return smap
    root = ET.fromstring(zip_file.read("word/styles.xml"))
    for st in root.findall(".//w:style", NS):
        sid = w_attr(st, "styleId")
        if not sid:
            continue
        name_el = st.find("./w:name", NS)
        ol_el = st.find(".//w:outlineLvl", NS)
        sname = w_attr(name_el, "val") if name_el is not None else ""
        ol = w_attr(ol_el, "val") if ol_el is not None else None
        smap[sid] = (sname or "", ol)
    return smap


def detect_heading_level(p_elem, style_map):
    """识别段落大纲级别（1-based）；非标题返回 None。"""
    p_pr = p_elem.find("./w:pPr", NS)
    if p_pr is None:
        return None, ""
    sname = ""
    lvl = None
    ps = p_pr.find("./w:pStyle", NS)
    if ps is not None:
        sid = w_attr(ps, "val")
        sname, ol = style_map.get(sid, ("", None))
        if ol is not None:
            try:
                lvl = int(ol) + 1
            except ValueError:
                pass
        elif sname.lower().startswith("heading "):
            try:
                lvl = int(sname.split()[-1])
            except ValueError:
                pass
        elif re.match(r"^标题\s*[1-9]$", sname):
            lvl = int(sname[-1])

    ol_direct = p_pr.find("./w:outlineLvl", NS)
    if ol_direct is not None:
        try:
            lvl = int(w_attr(ol_direct, "val")) + 1
        except (TypeError, ValueError):
            pass

    if lvl is not None and lvl >= 10:
        return None, sname
    return lvl, sname


def clean_md_cell(text):
    """清理 Markdown 表格单元格中的管道符与多余换行。"""
    return text.replace("|", "\\|").replace("\n", "<br>").strip()


def extract_bid_from_docx(docx_path):
    """从 .docx 招标文件中抽取硬性要求、技术标评分表和附表结构。"""
    with zipfile.ZipFile(docx_path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("无效的 .docx 文件：缺少 word/document.xml")
        doc_root = ET.fromstring(zf.read("word/document.xml"))

    body = doc_root.find("./w:body", NS)
    if body is None:
        raise ValueError("无效的 .docx 文件：缺少 w:body")

    hard_reqs = []
    seen_req = set()
    overview_paras = []
    seen_overview = set()
    tech_tables = []
    appendices = []

    children = list(body)
    recent_paras = []
    pending_appendix = None

    for idx, elem in enumerate(children):
        if elem.tag == f"{{{W_NS}}}p":
            txt = extract_paragraph_text(elem, preserve_breaks=False)
            if txt:
                recent_paras.append(txt)
                if len(recent_paras) > 5:
                    recent_paras.pop(0)
                if APPENDIX_TITLE_RE.match(txt) and len(txt) <= 80:
                    if pending_appendix is not None:
                        appendices.append((pending_appendix, []))
                    pending_appendix = txt
                elif pending_appendix is not None and len(txt) <= 40 and any(
                    txt.startswith(p) for p in ("第", "一、", "二、", "三、", "（", "注：")
                ):
                    # 遇到新章节标题时落盘未跟表格的附表项
                    if txt.startswith("第") or txt.startswith("一、") or txt.startswith("二、"):
                        appendices.append((pending_appendix, []))
                        pending_appendix = None

                if (
                    20 <= len(txt) <= 450
                    and any(k in txt for k in PARAGRAPH_OVERVIEW_KEYWORDS)
                ):
                    sig_p = txt[:120]
                    if sig_p not in seen_overview and len(overview_paras) < 25:
                        seen_overview.add(sig_p)
                        overview_paras.append(txt)
        elif elem.tag == f"{{{W_NS}}}tbl":
            raw_text = "".join(t.text for t in elem.findall(".//w:t", NS) if t.text)
            rows_plain = parse_table_rows(elem, preserve_breaks=False)
            if not rows_plain:
                continue

            # 1. 硬性要求摘录（投标人须知前附表等）
            if any(k in raw_text for k in ("投标人须知前附表", "工期", "质量要求", "暗标", "招标范围", "建设规模")):
                for r in rows_plain:
                    non_empty = [c.replace("\n", " ").strip() for c in r if c.strip()]
                    if len(non_empty) < 2:
                        continue
                    row_line = " | ".join(non_empty)
                    if any(k in row_line for k in HARD_REQ_KEYWORDS):
                        sig = row_line[:160]
                        if sig not in seen_req and len(row_line) <= 600:
                            seen_req.add(sig)
                            hard_reqs.append(non_empty[:4])

            # 2. 技术标评分表识别
            has_col_kw = sum(1 for k in TECH_TABLE_COL_KEYWORDS if k in raw_text) >= 2
            has_body_kw = any(k in raw_text for k in TECH_TABLE_BODY_KEYWORDS)
            if has_col_kw and has_body_kw:
                tech_tables.append((idx, rows_plain))

            # 3. 附表标题 + 表头识别
            matched_title = pending_appendix
            if not matched_title:
                for p_txt in reversed(recent_paras[-3:]):
                    if APPENDIX_TITLE_RE.match(p_txt) and len(p_txt) <= 80:
                        matched_title = p_txt
                        break
            if matched_title:
                rows_br = parse_table_rows(elem, preserve_breaks=True)
                header_rows = rows_br[:2] if len(rows_br) > 1 else rows_br[:1]
                appendices.append((matched_title, header_rows))
                pending_appendix = None

    if pending_appendix is not None:
        appendices.append((pending_appendix, []))

    lines = [
        f"# 招标文件关键信息摘录",
        "",
        f"- **来源文件**：`{docx_path}`",
        "",
        "## 一、硬性要求与前附表摘录（去重后）",
        "",
    ]
    if hard_reqs:
        for item in hard_reqs[:50]:
            lines.append("- " + " ｜ ".join(item))
    else:
        lines.append("- （未从表格中自动匹配到投标人须知前附表条目，请人工定向核对招标文件前两章）")

    if overview_paras:
        lines.extend(["", "### 段落中的工程概况/发包人要求摘要", ""])
        for op in overview_paras:
            lines.append(f"- {op}")

    lines.extend(["", "## 二、评标办法技术标/施工组织设计评分表（原文）", ""])
    if tech_tables:
        for t_idx, rows in tech_tables:
            lines.append(f"### 识别到的评分表（文档第 {t_idx + 1} 个节点）")
            lines.append("")
            in_tech_section = False
            filtered_rows = []
            for r in rows:
                joined = " ".join(r)
                if any(k in joined for k in ("评分因素", "施工组织设计", "技术标")):
                    in_tech_section = True
                if in_tech_section or any(k in joined for k in TECH_TABLE_BODY_KEYWORDS):
                    filtered_rows.append(r)
                if in_tech_section and any(k in joined for k in ("资信标", "商务标", "投标报价评分", "综合评估法汇总")):
                    if not any(k in joined for k in ("施工组织设计", "技术标")):
                        break

            target_rows = filtered_rows if filtered_rows else rows
            max_cols = max((len(r) for r in target_rows), default=1)
            for r_i, r in enumerate(target_rows):
                padded = r + [""] * (max_cols - len(r))
                lines.append("| " + " | ".join(clean_md_cell(c) for c in padded) + " |")
                if r_i == 0:
                    lines.append("| " + " | ".join(["---"] * max_cols) + " |")
            lines.append("")
    else:
        lines.append("（未自动识别到技术标评分表，可能该文件将评分表放在正文段落或图片扫描件中，请定向查阅“评标办法前附表”章节。）")

    lines.extend(["", "## 三、识别到的附表清单及表头结构（`<br>` 表示表头内换行）", ""])
    if appendices:
        seen_app = set()
        for title, hrows in appendices:
            if title in seen_app:
                continue
            seen_app.add(title)
            lines.append(f"### {title}")
            if hrows:
                for hr in hrows:
                    lines.append("- 表头行：` " + " | ".join(c for c in hr if c != "") + " `")
            else:
                lines.append("- （无固定表格，为图件/说明项）")
            lines.append("")
    else:
        lines.append("- （未自动识别到独立 `附表一`～`附表N` 表格，请核对招标文件“投标文件格式”章节。）")

    return "\n".join(lines)


def extract_bid_from_pdf(pdf_path):
    """若环境装有 PDF 解析库则按关键词页提取，否则给出清晰指引。"""
    pages_text = []
    loader = None
    try:
        import fitz  # PyMuPDF

        loader = "PyMuPDF"
        doc = fitz.open(pdf_path)
        for i, page in enumerate(doc):
            pages_text.append((i + 1, page.get_text("text")))
    except ImportError:
        try:
            import pdfplumber

            loader = "pdfplumber"
            with pdfplumber.open(pdf_path) as pdf:
                for i, page in enumerate(pdf.pages):
                    pages_text.append((i + 1, page.extract_text() or ""))
        except ImportError:
            try:
                from pypdf import PdfReader

                loader = "pypdf"
                reader = PdfReader(pdf_path)
                for i, page in enumerate(reader.pages):
                    pages_text.append((i + 1, page.extract_text() or ""))
            except ImportError:
                return "\n".join(
                    [
                        "# 招标文件 PDF 抽取提示",
                        "",
                        f"- **目标文件**：`{pdf_path}`",
                        "- **状态**：当前 Python 环境未安装 PDF 解析库（`PyMuPDF` / `pdfplumber` / `pypdf` 均未安装）。",
                        "- **推荐替代方案（任选其一）**：",
                        "  1. 用 WPS / Word 将该招标文件 PDF 另存为 `.docx` 后再运行本脚本（最准确，可完整保留表格与表头换行）；",
                        "  2. 或在本地安装解析库：`pip install pymupdf pdfplumber` 后重新执行本命令。",
                    ]
                )

    hit_pages = []
    for pno, txt in pages_text:
        if any(
            k in txt
            for k in ("评标办法前附表", "施工组织设计", "投标人须知前附表", "评分因素", "附表一")
        ):
            hit_pages.append((pno, txt.strip()))

    lines = [
        f"# 招标文件 PDF 关键页摘录（解析器：{loader}）",
        "",
        f"- **来源文件**：`{pdf_path}`（共 {len(pages_text)} 页，命中 {len(hit_pages)} 页）",
        "",
    ]
    for pno, txt in hit_pages[:25]:
        lines.append(f"## 第 {pno} 页")
        lines.append("")
        lines.append("```text")
        lines.append(txt[:3500])
        lines.append("```")
        lines.append("")
    if not hit_pages:
        lines.append("（未检索到关键词页，可能是纯扫描件 PDF，需先做 OCR 或另存为可编辑 Word。）")
    return "\n".join(lines)


def extract_headings_from_docx(docx_path, max_level=3):
    """提取 .docx 标题树并检测手打序号情况。"""
    with zipfile.ZipFile(docx_path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            raise ValueError("无效的 .docx 文件：缺少 word/document.xml")
        style_map = get_style_map(zf)
        doc_root = ET.fromstring(zf.read("word/document.xml"))

    body = doc_root.find("./w:body", NS)
    if body is None:
        raise ValueError("无效的 .docx 文件：缺少 w:body")

    headings = []
    manual_num_hits = []
    for p in body.findall("./w:p", NS):
        lvl, sname = detect_heading_level(p, style_map)
        if lvl is not None and lvl <= max_level:
            txt = extract_paragraph_text(p, preserve_breaks=False)
            if not txt:
                continue
            headings.append((lvl, sname, txt))
            if MANUAL_NUM_RE.match(txt):
                manual_num_hits.append((lvl, txt))

    lines = [
        "# 技术标标题树抽取结果",
        "",
        f"- **来源文件**：`{docx_path}`",
        f"- **抽取层级**：1 ~ {max_level} 级（共 {len(headings)} 条）",
        f"- **手打序号检测**：{'发现 ' + str(len(manual_num_hits)) + ' 处疑似手打序号' if manual_num_hits else '通过（未发现手打标题序号）'}",
        "",
        "## 标题大纲",
        "",
    ]

    for lvl, sname, txt in headings:
        prefix = "#" * lvl
        lines.append(f"{prefix} {txt}")

    if manual_num_hits:
        lines.extend(["", "## 疑似手打序号清单（建议移除，改由 Word 样式自动编号）", ""])
        for lvl, txt in manual_num_hits[:30]:
            lines.append(f"- H{lvl}：`{txt}`")

    return "\n".join(lines)


def convert_doc_to_docx(doc_path, out_docx_path=None):
    """在 Windows 下调用 Word.Application 或 Kwps.Application 将 .doc 转为 .docx。"""
    src_abs = os.path.abspath(doc_path)
    if not os.path.exists(src_abs):
        raise FileNotFoundError(f"找不到输入文件：{src_abs}")

    cleanup_dir = None
    if out_docx_path:
        dst_abs = os.path.abspath(out_docx_path)
        parent = os.path.dirname(dst_abs)
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
    else:
        cleanup_dir = tempfile.mkdtemp(prefix="techbid_doc_")
        dst_abs = os.path.join(cleanup_dir, "converted.docx")

    ps_script = r"""
$ErrorActionPreference = 'Stop'
$src = $env:TECHBID_SRC
$dst = $env:TECHBID_DST
$app = $null
$doc = $null
$used = ''
foreach ($progId in @('Word.Application', 'Kwps.Application')) {
    try {
        $app = New-Object -ComObject $progId
        $used = $progId
        break
    } catch {
        $app = $null
    }
}
if ($null -eq $app) {
    throw '本机未检测到可用 Word.Application 或 Kwps.Application COM 组件。'
}
try {
    try { $app.Visible = $false } catch {}
    try { $app.DisplayAlerts = 0 } catch {}
    $doc = $app.Documents.Open($src, $false, $true)
    try {
        $doc.SaveAs2($dst, 16)
    } catch {
        $doc.SaveAs($dst, 16)
    }
    Write-Output "CONVERT_OK:$used"
} finally {
    if ($null -ne $doc) {
        try { $doc.Close($false) } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($doc) } catch {}
    }
    if ($null -ne $app) {
        try { $app.Quit() } catch {}
        try { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch {}
    }
}
"""
    env = os.environ.copy()
    env["TECHBID_SRC"] = src_abs
    env["TECHBID_DST"] = dst_abs
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if proc.returncode != 0 or not os.path.exists(dst_abs):
        err_msg = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f".doc 自动转换失败：{err_msg}")
    return dst_abs, cleanup_dir


def write_output(content, output_path):
    if output_path:
        parent = os.path.dirname(os.path.abspath(output_path))
        if parent and not os.path.exists(parent):
            os.makedirs(parent, exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"已写入：{output_path}")
    else:
        print(content)


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(
        description="技术标框架阶段辅助脚本：抽取招标关键信息与已有标题树。"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_bid = sub.add_parser("bid", help="从招标文件(.docx/.doc/.pdf)抽取评分表、硬指标与附表表头")
    p_bid.add_argument("input_path", help="招标文件路径")
    p_bid.add_argument("--save-docx", help="当输入为 .doc 时，保留转换后的 .docx 到指定路径")
    p_bid.add_argument("-o", "--output", help="输出 Markdown 文件路径（省略则打印到标准输出）")

    p_hd = sub.add_parser("headings", help="从技术标 .docx 抽取各级标题树并检查手打序号")
    p_hd.add_argument("input_docx", help="技术标 .docx 文件路径")
    p_hd.add_argument("--max-level", type=int, default=3, help="最大抽取标题层级（默认 3）")
    p_hd.add_argument("-o", "--output", help="输出 Markdown 文件路径（省略则打印到标准输出）")

    args = parser.parse_args()

    if args.cmd == "bid":
        ext = os.path.splitext(args.input_path)[1].lower()
        if ext == ".docx":
            result = extract_bid_from_docx(args.input_path)
        elif ext == ".pdf":
            result = extract_bid_from_pdf(args.input_path)
        elif ext == ".doc":
            dst_docx, cleanup_dir = convert_doc_to_docx(args.input_path, out_docx_path=args.save_docx)
            try:
                result = extract_bid_from_docx(dst_docx)
                result = result.replace(
                    f"- **来源文件**：`{dst_docx}`",
                    f"- **来源文件**：`{args.input_path}`（已通过本机 COM 自动转为 `.docx` 解析）",
                )
            finally:
                if cleanup_dir and os.path.exists(cleanup_dir):
                    import shutil

                    shutil.rmtree(cleanup_dir, ignore_errors=True)
        else:
            raise ValueError(f"不支持的文件格式：{ext}")
        write_output(result, args.output)

    elif args.cmd == "headings":
        if os.path.splitext(args.input_docx)[1].lower() != ".docx":
            raise ValueError("headings 命令仅支持 .docx 文件")
        result = extract_headings_from_docx(args.input_docx, max_level=args.max_level)
        write_output(result, args.output)


if __name__ == "__main__":
    main()
