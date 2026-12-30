#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工程投标承诺文件专用自动化机审工具（纯 Python 标准库）。

检查维度：
1. 评标办法必含评分关键词覆盖检查（防漏项扣分）；
2. 自罚/违约约束力检查（检测具体金额/比例违约处罚条款是否存在）；
3. 目标合规与防擅自拔高检测（严守招标原文、未要求创建目标须写“争创”）；
4. 历史旧项目名/旧招标人串味检测（防复用素材库残留）；
5. 占位符与 Markdown 标题手打序号检查（保证下游 tech-bid-format 自动编号零冲突）；
6. 明标抬头/落款留空与合同兜底条款检查（或暗标全面脱敏检查）。
"""

import argparse
import os
import re
import sys

PLACEHOLDER_RE = re.compile(
    r"待人工提供[^\]\r\n]*|待补充[^\]\r\n]*|待回填[^\]\r\n]*|XX工程|XXX+|【[^】]{1,20}】|\bTODO\b|\bTBD\b"
)

HEADING_LINE_RE = re.compile(r"^(#{1,7})\s+(.+)$")
MANUAL_NUM_RE = re.compile(
    r"^(\d+(?:\.\d+)*(?:[.、．](?!\d)|\s)|（[一二三四五六七八九十0-9]+）|[一二三四五六七八九十]+、|\d+[）)]|[a-zA-Z][.)）]|第[一二三四五六七八九十0-9]+[章节])"
)

PENALTY_RE = re.compile(
    r"(?:违约金|处罚|罚款|自罚|扣款|扣除)[^。；\n]{0,28}(?:\d+(?:\.\d+)?\s*(?:万元|元|%)|合同约定)"
)

TARGET_INFLATION_RE = re.compile(
    "|".join(
        (
            r"(?<!争创)(?<!力争)(?:确保|保证|承诺|全面达到|实现|达到)[^，。；\n]{0,22}(?:优质工程|优良工程|100%优良|质量优良|鲁班奖|中州杯|大禹奖|省[、/]?市级.{0,8}(?:标准化工地|标化工地|示范工地|优质工程)|安全文明标准化工地|文明施工标准化工地|绿色施工示范工地|扬尘治理示范工地|标准化示范工地)",
            r"(?<!争创)(?<!力争)(?:优良率达到|优良率[≥>=]|优良率不低于|观感质量得分率达到|观感质量得分率[≥>=])",
            r"(?:轻伤率控制在0|(?<!争创)(?<!力争)(?:确保|保证|承诺|实现)[^，。；\n]{0,24}(?:零轻伤|零重伤|零违章|零污染|零投诉|零破坏))",
        )
    )
)

DEFAULT_OLD_PROJECT_WORDS = (
    "XX项目",
    "某某工程",
    "旧项目示例",
)

DARK_FORBIDDEN = (
    "有限公司",
    "有限责任公司",
    "集团有限公司",
    "股份公司",
    "本公司",
    "我公司",
    "投标人（盖章）",
    "法定代表人",
)


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def collect_files(input_path):
    if os.path.isfile(input_path):
        return [input_path]
    if os.path.isdir(input_path):
        return [
            os.path.join(input_path, f)
            for f in sorted(os.listdir(input_path))
            if f.endswith(".md") and not f.startswith("_")
        ]
    raise FileNotFoundError(f"输入路径不存在：{input_path}")


def audit_single_file(fpath, args, old_words, required_topics):
    with open(fpath, "r", encoding="utf-8-sig") as f:
        text = f.read()
    lines = text.splitlines()
    non_ws = len(re.sub(r"\s+", "", text))

    placeholders = []
    manual_headings = []
    inflation_hits = []
    old_word_hits = []
    dark_hits = []
    penalties = []
    headings = []

    for lno, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s:
            continue

        for m in PLACEHOLDER_RE.finditer(s):
            placeholders.append((lno, m.group(0), s[:80]))

        hm = HEADING_LINE_RE.match(s)
        if hm:
            lvl = len(hm.group(1))
            htxt = hm.group(2).strip()
            headings.append((lvl, htxt))
            if MANUAL_NUM_RE.match(htxt):
                manual_headings.append((lno, lvl, htxt))

        for tm in TARGET_INFLATION_RE.finditer(s):
            seg = tm.group(0)
            if "争创" in seg or "力争" in seg:
                continue
            inflation_hits.append((lno, seg, s[:80]))

        for ow in old_words:
            if ow in s:
                old_word_hits.append((lno, ow, s[:80]))

        if args.dark_bid:
            for dw in DARK_FORBIDDEN:
                if dw in s:
                    dark_hits.append((lno, dw, s[:80]))

        for pm in PENALTY_RE.finditer(s):
            penalties.append((lno, pm.group(0)))

    missing_topics = [kw for kw in required_topics if kw not in text]
    has_tenderer = (not args.tenderer) or (args.tenderer in text)
    has_contract_guard = bool(re.search(r"不以本承诺.*?(?:减轻|替代).*?合同|按招标文件.*?合同承担", text))
    has_sign_block = ("特此承诺" in text) and bool(re.search(r"投标人（盖章）|承诺人", text))
    has_blank_date = bool(re.search(r"日期[：:]\s*年\s*月\s*日|年\s+月\s+日", text))

    return {
        "file": os.path.basename(fpath),
        "path": os.path.abspath(fpath),
        "non_ws_chars": non_ws,
        "heading_count": len(headings),
        "placeholders": placeholders,
        "manual_headings": manual_headings,
        "inflation_hits": inflation_hits,
        "old_word_hits": old_word_hits,
        "dark_hits": dark_hits,
        "penalties": penalties,
        "missing_topics": missing_topics,
        "has_tenderer": has_tenderer,
        "has_contract_guard": has_contract_guard,
        "has_sign_block": has_sign_block,
        "has_blank_date": has_blank_date,
    }


def render_report(results, args):
    lines = [
        "# 投标承诺文件专项机审报告",
        "",
        f"- **审查模式**：{'暗标脱敏模式' if args.dark_bid else '明标独立文件模式'}",
        f"- **招标人核对口径**：`{args.tenderer or '未指定'}`",
        "",
    ]

    for r in results:
        lines.extend([
            f"## 文件：`{r['file']}`（去空白约 {r['non_ws_chars']} 字，标题 {r['heading_count']} 条）",
            "",
            f"- **必含评分关键词缺失**：`{len(r['missing_topics'])}` {r['missing_topics'] if r['missing_topics'] else '✅ 全覆盖'}",
            f"- **量化自罚/违约条款命中**：`{len(r['penalties'])}` 处 {'✅ 具备刚性约束力' if r['penalties'] else '⚠️ 未检出明确违约金额条款'}",
            f"- **【P1】疑似私自拔高目标 / 未写争创**：`{len(r['inflation_hits'])}` 处",
            f"- **【P0】旧项目名串味残留**：`{len(r['old_word_hits'])}` 处",
            f"- **占位符 / 方括号未替换残留**：`{len(r['placeholders'])}` 处",
            f"- **Markdown 标题手打序号**：`{len(r['manual_headings'])}` 处",
            f"- **合同责任兜底声明**：`{'✅ 具备' if r['has_contract_guard'] else '⚠️ 建议补充“不以本承诺减轻或替代原有合同义务”'}`",
        ])

        if args.dark_bid:
            lines.append(f"- **【P0】暗标身份敏感词/落款违规**：`{len(r['dark_hits'])}` 处")
        else:
            lines.append(f"- **招标人抬头匹配**：`{'✅ 匹配' if r['has_tenderer'] else '❌ 未找到指定招标人全称'}`")
            lines.append(
                f"- **正式落款与留空日期**：落款 `{'✅' if r['has_sign_block'] else '⚠️ 缺失'}` ｜ 日期留空 `{'✅' if r['has_blank_date'] else '⚠️ 请核对'}`"
            )

        for label, items in (
            ("疑似拔高目标明细", r["inflation_hits"]),
            ("旧项目名串味明细", r["old_word_hits"]),
            ("占位符残留明细", r["placeholders"]),
            ("标题手打序号明细", r["manual_headings"]),
            ("暗标违规明细", r["dark_hits"]),
        ):
            if items:
                lines.append(f"- **{label}**：")
                for it in items[:20]:
                    lines.append(f"  - 行 {it[0]}：`{it[1]}` → {it[2]}")

        lines.append("")

    return "\n".join(lines)


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="工程投标承诺文件专用自动化机审脚本。")
    parser.add_argument("input_path", help="单个承诺 .md 文件或承诺目录路径（如 05_commitments）")
    parser.add_argument("--tenderer", default="", help="招标人全称（明标模式核对抬头）")
    parser.add_argument("--required-topics", default="", help="逗号分隔的必含评分关键词")
    parser.add_argument("--old-project-words", default="", help="额外需排查的历史项目/单位词，逗号分隔")
    parser.add_argument("--dark-bid", action="store_true", help="开启暗标脱敏审查")
    parser.add_argument("--strict", action="store_true", help="存在缺项、串味、占位符、拔高目标、手打序号或暗标违规时返回非 0 退出码")
    parser.add_argument("-o", "--output", default=None, help="输出 Markdown 机审报告路径")
    args = parser.parse_args()

    extra_old = [w.strip() for w in args.old_project_words.split(",") if w.strip()]
    old_words = [
        w for w in dict.fromkeys(list(DEFAULT_OLD_PROJECT_WORDS) + extra_old)
        if not (args.tenderer and w in args.tenderer)
    ]
    required_topics = [w.strip() for w in args.required_topics.split(",") if w.strip()]

    files = collect_files(args.input_path)
    if not files:
        raise RuntimeError(f"未找到可检查的 .md 文件：{args.input_path}")

    results = [audit_single_file(fp, args, old_words, required_topics) for fp in files]
    report_md = render_report(results, args)

    if args.output:
        out_dir = os.path.dirname(os.path.abspath(args.output))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(report_md)
        print(f"REPORT_SAVED: {args.output}")

    print(report_md)
    if args.strict:
        failed = any(
            r["missing_topics"]
            or r["old_word_hits"]
            or r["placeholders"]
            or r["inflation_hits"]
            or r["manual_headings"]
            or (args.dark_bid and r["dark_hits"])
            for r in results
        )
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    main()
