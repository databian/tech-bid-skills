#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""由 findings.json（可选叠加 chart_rate.json）生成技术标定稿审核报告（Markdown 或单文件 HTML）。

用法：
    python make_report.py --findings findings.json --out 审核报告.md
    python make_report.py --findings findings.json --chart-rate chart_rate.json --out 审核报告.html --html --project "XX项目"
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

CHECKS = [
    ("C0", "输入文件抽取完整性"),
    ("C1", "评标办法采分点与标题结构（一级、二级标题）"),
    ("C2", "过时工艺、禁限目录及规范规程"),
    ("C3", "工程概况、工程目标与招标文件一致性（含工期单位与防拔高）"),
    ("C4", "暗标人名、地名、公司名与文档属性清查"),
    ("C5", "分包条款符合性"),
    ("C6", "安全管理人员配备与资信标一致性"),
    ("C7", "全文前后矛盾（工期、目标、部署、人材机）"),
]
SEV_ORDER = {"致命": 0, "重大": 1, "一般": 2, "提示": 3}


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def esc(s: str) -> str:
    return html.escape(str(s or ""))


def _chart_md_lines(chart_data: list[dict] | None) -> list[str]:
    if not chart_data:
        return []
    lines = [
        "## 辅助统计：图表率（参考指标，不计入违规判定）",
        "",
        "| 文件 | 图片数 | 表格数 | 总页数 | 图表率 | 统计口径与提示 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for r in chart_data:
        fname = Path(r.get("file", "")).name
        rate = f"**{r['chart_rate_percent']:.2f}%**" if r.get("chart_rate_percent") is not None else "无法计算"
        basis = r.get("page_basis", "-")
        notes = "；".join(r.get("notes") or [])
        note_col = f"{basis}" + (f"；{notes}" if notes else "")
        lines.append(
            f"| {fname.replace('|', '｜')} | {r.get('images', '-')} | {r.get('tables', '-')} | "
            f"{r.get('pages', '-')} | {rate} | {note_col.replace('|', '｜')} |"
        )
    lines.append("")
    return lines


def _chart_html_block(chart_data: list[dict] | None) -> str:
    if not chart_data:
        return ""
    rows = []
    for r in chart_data:
        fname = Path(r.get("file", "")).name
        rate = f"<b>{r['chart_rate_percent']:.2f}%</b>" if r.get("chart_rate_percent") is not None else "无法计算"
        basis = r.get("page_basis", "-")
        notes = "；".join(r.get("notes") or [])
        note_col = f"{basis}" + (f"；{notes}" if notes else "")
        rows.append(
            f"<tr><td>{esc(fname)}</td><td>{esc(r.get('images', '-'))}</td><td>{esc(r.get('tables', '-'))}</td>"
            f"<td>{esc(r.get('pages', '-'))}</td><td>{rate}</td><td>{esc(note_col)}</td></tr>"
        )
    return (
        "<h2>辅助统计：图表率（参考指标，不计入违规判定）</h2>"
        "<table><tr><th>文件</th><th>图片数</th><th>表格数</th><th>总页数</th><th>图表率</th><th>统计口径与提示</th></tr>"
        + "".join(rows)
        + "</table>"
    )


def md_report(data: dict, meta: dict, chart_data: list[dict] | None = None) -> str:
    fs = data.get("findings", [])
    stats = Counter(f["severity"] for f in fs)
    by_check = defaultdict(list)
    for f in fs:
        by_check[f["check_id"]].append(f)
    summary_parts = [f"{k} {stats.get(k, 0)} 条" for k in ("致命", "重大", "一般", "提示") if stats.get(k, 0)]
    summary_tail = ("：" + "、".join(summary_parts)) if summary_parts else ""
    lines = [
        "# 技术标定稿审核报告",
        "",
        f"- 项目名称：{meta.get('project') or '（待填写）'}",
        f"- 审核对象：{meta.get('bid') or '、'.join(x['name'] for x in data.get('files', []) if x['role'] == '技术标') or '（待填写）'}",
        f"- 暗标：{'是' if meta.get('dark_bid') or data.get('auxiliary', {}).get('c4_dark_bid') else '否/待确认'}",
        f"- 审核日期：{meta.get('date') or dt.date.today().isoformat()}",
        f"- 审核人：{meta.get('reviewer') or '（待填写）'}",
        f"- 规则版本：v{data.get('rules_version', '-')}",
        "",
        "## 一、审核结论摘要",
        "",
        f"共检出初筛问题 **{len(fs)}** 条{summary_tail}。",
        "",
        "> 结论：□ 可直接定稿　□ 整改后复核　□ 退回重编（由审核人勾选并说明）",
        "",
    ]
    lines += _chart_md_lines(chart_data)
    lines += [
        "## 二、七项审核核对矩阵",
        "",
        "| 编号 | 审核项 | 初筛问题数 | 致命/重大 | 审核结论 |",
        "|---|---|---:|---:|---|",
    ]
    for cid, cname in CHECKS:
        fl = by_check.get(cid, [])
        hi = sum(1 for f in fl if f["severity"] in ("致命", "重大"))
        lines.append(f"| {cid} | {cname} | {len(fl)} | {hi} | □通过 □整改 □不适用 |")
    lines += [
        "",
        "## 三、问题清单（按严重程度排序）",
        "",
        "| 编号 | 等级 | 审核项 | 问题 | 位置 | 需人工复核 |",
        "|---|---|---|---|---|---|",
    ]
    for f in fs:
        lines.append(f"| {f['id']} | {f['severity']} | {f['check_id']} | {f['title'].replace('|', '｜')} | "
                     f"{f['location'].replace('|', '｜')[:60]} | {'是' if f.get('needs_review') else '否'} |")
    lines += ["", "### 逐条详情", ""]
    for f in fs:
        lines += [
            f"#### {f['id']} [{f['severity']}] {f['title']}",
            "",
            f"- 审核项：{f['check_id']} {f['check_name']}",
            f"- 位置：{f['location'] or '（全文）'}",
            f"- 原文摘录：{f['quote'] or '（无）'}",
            f"- 判定依据：{f['evidence']}",
            f"- 整改建议：{f['suggestion']}",
            f"- 人工复核：{'需要' if f.get('needs_review') else '可直接采纳'}　规则 ID：{f.get('rule_id', '-')}",
            "",
        ]
    lines += [
        "## 四、待人工复核事项",
        "",
        "1. 对照招标文件评标办法逐条核对一级、二级标题及采分点（脚本仅做编号与字面初筛）。",
        "2. 限制类工艺需结合工程实际与限制条件判定；否定语境命中可核销。",
        "3. 施工部署、施工顺序、横道图节点与劳动力/机械投入计划之间的逻辑矛盾需人工通读。",
        "4. 暗标词库白名单（工程名称、建设地点、招标人）以本项目招标文件为准。",
        "",
        "## 五、规则反馈登记（越用越准）",
        "",
        "| 问题编号 | 误报/漏报 | 实际情况 | 建议新增/修改规则 | 是否已入库 |",
        "|---|---|---|---|---|",
        "|  |  |  |  |  |",
        "",
    ]
    return "\n".join(lines)


def html_report(data: dict, meta: dict, chart_data: list[dict] | None = None) -> str:
    fs = data.get("findings", [])
    stats = Counter(f["severity"] for f in fs)
    by_check = defaultdict(list)
    for f in fs:
        by_check[f["check_id"]].append(f)
    sev_cls = {"致命": "fatal", "重大": "major", "一般": "minor", "提示": "info"}
    rows = []
    for f in fs:
        rows.append(
            f"<tr><td>{esc(f['id'])}</td><td><span class='tag {sev_cls.get(f['severity'], 'info')}'>{esc(f['severity'])}</span></td>"
            f"<td>{esc(f['check_id'])}</td><td><b>{esc(f['title'])}</b><div class='q'>{esc(f['quote'])}</div>"
            f"<div class='ev'>依据：{esc(f['evidence'])}</div><div class='sg'>建议：{esc(f['suggestion'])}</div></td>"
            f"<td>{esc(f['location'])}</td><td>{'是' if f.get('needs_review') else '否'}</td></tr>"
        )
    matrix = []
    for cid, cname in CHECKS:
        fl = by_check.get(cid, [])
        hi = sum(1 for f in fl if f["severity"] in ("致命", "重大"))
        matrix.append(f"<tr><td>{cid}</td><td>{esc(cname)}</td><td>{len(fl)}</td><td>{hi}</td><td>□通过 □整改 □不适用</td></tr>")
    chart_html = _chart_html_block(chart_data)
    return f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>技术标定稿审核报告</title><style>
body{{font-family:"Microsoft YaHei",SimSun,sans-serif;color:#222;max-width:1180px;margin:24px auto;padding:0 20px;line-height:1.6}}
h1{{border-bottom:3px solid #1a4b8c;padding-bottom:8px}} h2{{color:#1a4b8c;margin-top:28px}}
.meta{{background:#f4f7fb;padding:12px 16px;border-radius:6px}}
table{{border-collapse:collapse;width:100%;font-size:13px}} th,td{{border:1px solid #d0d7e2;padding:8px;vertical-align:top;text-align:left}}
th{{background:#eaf0f8}} .tag{{display:inline-block;padding:2px 8px;border-radius:4px;color:#fff;font-size:12px}}
.fatal{{background:#b71c1c}} .major{{background:#d84315}} .minor{{background:#f9a825}} .info{{background:#607d8b}}
.q{{color:#444;margin-top:4px;font-size:12px}} .ev,.sg{{color:#666;font-size:12px;margin-top:2px}}
.sg{{color:#1a4b8c}} .sum{{font-size:16px;font-weight:bold;margin:14px 0}}
</style></head><body>
<h1>技术标定稿审核报告</h1>
<div class="meta">项目：{esc(meta.get('project') or '（待填写）')} ｜ 暗标：{'是' if meta.get('dark_bid') or data.get('auxiliary', {}).get('c4_dark_bid') else '否/待确认'} ｜ 日期：{esc(meta.get('date') or dt.date.today().isoformat())} ｜ 审核人：{esc(meta.get('reviewer') or '（待填写）')} ｜ 规则版本：v{esc(data.get('rules_version', '-'))}</div>
<div class="sum">共检出初筛问题 {len(fs)} 条：致命 {stats.get('致命', 0)} ｜ 重大 {stats.get('重大', 0)} ｜ 一般 {stats.get('一般', 0)} ｜ 提示 {stats.get('提示', 0)}</div>
{chart_html}
<h2>一、七项审核核对矩阵</h2>
<table><tr><th>编号</th><th>审核项</th><th>初筛问题数</th><th>致命/重大</th><th>审核结论</th></tr>{''.join(matrix)}</table>
<h2>二、问题清单</h2>
<table><tr><th>编号</th><th>等级</th><th>审核项</th><th>问题与原文</th><th>位置</th><th>人工复核</th></tr>{''.join(rows)}</table>
<h2>三、审核结论</h2><p>□ 可直接定稿　□ 整改后复核　□ 退回重编</p>
</body></html>"""


def main():
    configure_stdio()
    ap = argparse.ArgumentParser(description="生成技术标定稿审核报告")
    ap.add_argument("--findings", required=True)
    ap.add_argument("--chart-rate", default="", help="可选：calc_chart_rate.py 生成的 chart_rate.json")
    ap.add_argument("--out", required=True)
    ap.add_argument("--html", action="store_true", help="输出 HTML 报告而非 Markdown")
    ap.add_argument("--project", default="")
    ap.add_argument("--bid", default="")
    ap.add_argument("--reviewer", default="")
    ap.add_argument("--date", default="")
    ap.add_argument("--dark-bid", action="store_true")
    args = ap.parse_args()
    data = json.loads(Path(args.findings).read_text(encoding="utf-8-sig"))
    chart_data = None
    if args.chart_rate:
        cp = Path(args.chart_rate)
        if cp.is_file():
            loaded = json.loads(cp.read_text(encoding="utf-8-sig"))
            chart_data = loaded if isinstance(loaded, list) else [loaded]
        else:
            print(f"[警告] 指定的 --chart-rate 文件不存在，已跳过图表率渲染：{cp}", file=sys.stderr)
    meta = {"project": args.project, "bid": args.bid, "reviewer": args.reviewer,
            "date": args.date, "dark_bid": args.dark_bid}
    content = html_report(data, meta, chart_data) if args.html else md_report(data, meta, chart_data)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8")
    print(f"→ {out}")


if __name__ == "__main__":
    main()
