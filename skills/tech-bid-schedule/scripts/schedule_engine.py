#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工程进度计划 CPM 计算、节假日开工推算、单起点/单终点拓扑校验与计划表导出引擎。

功能：
1. 读取 schedule_model.json，按招标开工日期或「开标日期 + 15日历天并避开节假日/周末」推算计划开工日期；
2. 强制拓扑合规检查：
   - 无环路（DAG）；
   - 单起点、单终点合规检查；当开启 auto_close_tails（或 --auto-close）时，
     自动将无明确结束节点的非关键工作尾部归口连接至「联合调试」或「工程预验收」前；
   - CPM 正推/逆推精确计算 ES/EF/LS/LF/TF/FF，识别全部关键工作与主关键线路；
   - 核验总工期与招标文件总工期、招标强制里程碑节点是否严格吻合；
3. 自动识别工期跨越的雨季、冬期、高温与春节窗口；
4. 输出：
   - computed_schedule.json（供 render_schedule.py 直接绘制横道图与双代号时标网络图）；
   - 进度计划表.md（可直接插入技术标正文）；
   - 进度计划表.xlsx（如本机安装 openpyxl）；
   - 项目数据卡_进度回填片段.md（用于锁死《项目数据卡.md》口径，杜绝 C7 前后矛盾）。

用法：
    python schedule_engine.py --model schedule_model.json --out-dir ./04_plans [--auto-close] [--dark-bid]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
DEFAULT_HOLIDAYS = ASSETS_DIR / "holidays_cn.json"


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def parse_date(s: str) -> dt.date:
    return dt.date.fromisoformat(s.strip())


def load_holidays(path: Path | None = None) -> tuple[set[str], list[dict]]:
    p = path or DEFAULT_HOLIDAYS
    if not p.is_file():
        return set(), []
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    return set(data.get("holidays", [])), list(data.get("spring_festival_windows", []))


def compute_start_date(model: dict, holidays: set[str]) -> tuple[dt.date, str, list[str]]:
    """根据招标要求确定开工日期；无明确要求时按开标日后推约15天并避开节假日与周末。"""
    extra_warnings: list[str] = []
    if model.get("start_date"):
        d = parse_date(model["start_date"])
        return d, f"按招标文件明确开工日期锁定（{d.isoformat()}）", extra_warnings
    bid_open = model.get("bid_open_date")
    if not bid_open:
        raise ValueError("schedule_model.json 必须提供 start_date 或 bid_open_date。")
    offset = int(model.get("start_offset_days", 15))
    avoid = bool(model.get("avoid_holidays", True))
    base = parse_date(bid_open) + dt.timedelta(days=offset)
    covered_years = {int(h[:4]) for h in holidays if len(h) >= 4 and h[:4].isdigit()}
    if avoid and covered_years and base.year not in covered_years:
        extra_warnings.append(
            f"节假日表仅覆盖 {min(covered_years)}–{max(covered_years)} 年，当前推算年份 {base.year} 超出覆盖范围，仅按周末顺延（建议补充对应年份节假日表）。"
        )
    cur = base
    skipped = []
    if avoid:
        while cur.weekday() >= 5 or cur.isoformat() in holidays:
            reason = "法定节假日" if cur.isoformat() in holidays else ("周六" if cur.weekday() == 5 else "周日")
            skipped.append(f"{cur.isoformat()}({reason})")
            cur += dt.timedelta(days=1)
    if skipped:
        note = f"招标未明确开工日，按开标日({bid_open})+{offset}天推算至{base.isoformat()}，顺延避开{'、'.join(skipped[:5])}，定为 {cur.isoformat()}"
    else:
        note = f"招标未明确开工日，按开标日({bid_open})+{offset}天确定为 {cur.isoformat()}（非节假日/周末）"
    return cur, note, extra_warnings


def detect_seasons(start: dt.date, end: dt.date, spring_windows: list[dict], model: dict) -> list[dict]:
    """识别工期跨越的雨季、冬期、高温与春节窗口。"""
    cfg = model.get("season_config") or {}
    rain_months = set(cfg.get("rain_months", [6, 7, 8, 9]))
    hot_months = set(cfg.get("hot_months", [7, 8]))
    winter_start_md = tuple(cfg.get("winter_start_md", [11, 15]))
    winter_end_md = tuple(cfg.get("winter_end_md", [3, 15]))

    def in_winter(d: dt.date) -> bool:
        md = (d.month, d.day)
        if winter_start_md <= winter_end_md:
            return winter_start_md <= md <= winter_end_md
        return md >= winter_start_md or md <= winter_end_md

    def collect_ranges(pred, label: str, kind: str) -> list[dict]:
        ranges = []
        cur = start
        seg_s = None
        prev = None
        while cur <= end:
            if pred(cur):
                if seg_s is None:
                    seg_s = cur
                prev = cur
            else:
                if seg_s is not None:
                    days = (prev - seg_s).days + 1
                    if days >= 5:
                        ranges.append({
                            "kind": kind, "label": label,
                            "start": seg_s.isoformat(), "end": prev.isoformat(),
                            "start_day": (seg_s - start).days,
                            "end_day": (prev - start).days + 1,
                            "days": days,
                        })
                    seg_s = None
            cur += dt.timedelta(days=1)
        if seg_s is not None:
            days = (prev - seg_s).days + 1
            if days >= 5:
                ranges.append({
                    "kind": kind, "label": label,
                    "start": seg_s.isoformat(), "end": prev.isoformat(),
                    "start_day": (seg_s - start).days,
                    "end_day": (prev - start).days + 1,
                    "days": days,
                })
        return ranges

    seasons = []
    seasons += collect_ranges(lambda d: d.month in rain_months, "雨季施工", "rain")
    seasons += collect_ranges(in_winter, "冬期施工", "winter")
    seasons += collect_ranges(lambda d: d.month in hot_months, "高温季节施工", "hot")
    for sw in spring_windows:
        s0, e0 = parse_date(sw["start"]), parse_date(sw["end"])
        ov_s = max(start, s0)
        ov_e = min(end, e0)
        if ov_s <= ov_e:
            seasons.append({
                "kind": "spring_festival",
                "label": sw.get("label", "春节窗口"),
                "start": ov_s.isoformat(),
                "end": ov_e.isoformat(),
                "start_day": (ov_s - start).days,
                "end_day": (ov_e - start).days + 1,
                "days": (ov_e - ov_s).days + 1,
            })
    seasons.sort(key=lambda x: (x["start_day"], x["kind"]))
    return seasons


def topo_sort(tasks_by_id: dict[str, dict]) -> list[str]:
    indeg = {tid: 0 for tid in tasks_by_id}
    succ = defaultdict(list)
    for tid, t in tasks_by_id.items():
        for p in t["predecessors"]:
            if p not in tasks_by_id:
                raise ValueError(f"工作 {tid}({t['name']}) 引用了不存在的紧前工作：{p}")
            succ[p].append(tid)
            indeg[tid] += 1
    q = deque([tid for tid, d in indeg.items() if d == 0])
    order = []
    while q:
        u = q.popleft()
        order.append(u)
        for v in succ[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    if len(order) != len(tasks_by_id):
        remain = [tid for tid in tasks_by_id if tid not in order]
        raise ValueError(f"进度逻辑存在循环依赖（环路），涉及工作：{remain}")
    return order


def find_close_anchor(tasks: list[dict]) -> dict | None:
    """查找“工程预验收”或“联合调试”作为非关键尾节点归口锚点。"""
    # 优先顺序：工程预验收 > 联合调试 > 竣工验收/工程验收
    for kw_group in (
        ("工程预验收", "预验收"),
        ("联合调试", "联动调试", "联调", "试运行"),
        ("工程验收", "竣工验收"),
    ):
        for t in tasks:
            if any(k in t["name"] for k in kw_group):
                return t
    return None


def is_descendant(start_id: str, target_id: str, succ_map: dict[str, list[str]]) -> bool:
    vis = set()
    q = deque([start_id])
    while q:
        u = q.popleft()
        if u == target_id:
            return True
        for v in succ_map.get(u, []):
            if v not in vis:
                vis.add(v)
                q.append(v)
    return False


def compute_schedule(model: dict, auto_close: bool = False, holidays_path: Path | None = None) -> dict:
    holidays, spring_windows = load_holidays(holidays_path)
    planned_start, start_note, start_warnings = compute_start_date(model, holidays)

    raw_tasks = model.get("tasks") or []
    if not raw_tasks:
        raise ValueError("schedule_model.json 中 tasks 不能为空。")

    tasks: list[dict] = []
    seen_ids = set()
    for i, t in enumerate(raw_tasks, 1):
        tid = str(t.get("id") or f"T{i:02d}").strip()
        if tid in seen_ids:
            raise ValueError(f"重复的工作编号：{tid}")
        seen_ids.add(tid)
        dur = int(t["duration"])
        if dur <= 0:
            raise ValueError(f"工作 {tid}({t.get('name')}) 持续时间必须大于 0。")
        preds = [str(p).strip() for p in (t.get("predecessors") or []) if str(p).strip()]
        tasks.append({
            "id": tid,
            "name": str(t["name"]).strip(),
            "phase": str(t.get("phase") or "施工阶段").strip(),
            "duration": dur,
            "predecessors": list(dict.fromkeys(preds)),
            "crew": str(t.get("crew") or "").strip(),
            "equipment": str(t.get("equipment") or "").strip(),
            "note": str(t.get("note") or "").strip(),
        })

    tasks_by_id = {t["id"]: t for t in tasks}
    order = topo_sort(tasks_by_id)

    succ_map: dict[str, list[str]] = defaultdict(list)
    for t in tasks:
        for p in t["predecessors"]:
            succ_map[p].append(t["id"])

    warnings: list[str] = list(start_warnings)
    errors: list[str] = []
    auto_closed_links: list[dict] = []

    # 1. 检查多终点 / 悬空尾工作
    tails = [t["id"] for t in tasks if not succ_map.get(t["id"])]
    do_auto_close = auto_close or bool(model.get("auto_close_tails", False))
    if len(tails) > 1:
        anchor = find_close_anchor(tasks)
        # 区分主终结工作（通常为工程验收）与悬空非关键尾工作
        final_tail = None
        for kw in ("工程验收", "竣工验收", "交工验收", "验收"):
            for tid in tails:
                if kw in tasks_by_id[tid]["name"]:
                    final_tail = tid
                    break
            if final_tail:
                break
        if final_tail is None:
            final_tail = tails[-1]

        dangling = [tid for tid in tails if tid != final_tail]
        if do_auto_close and anchor is not None:
            for tid in dangling:
                target = anchor["id"]
                if target == tid or is_descendant(target, tid, succ_map):
                    target = final_tail
                if target != tid and tid not in tasks_by_id[target]["predecessors"]:
                    tasks_by_id[target]["predecessors"].append(tid)
                    succ_map[tid].append(target)
                    auto_closed_links.append({
                        "from": tid,
                        "from_name": tasks_by_id[tid]["name"],
                        "to": target,
                        "to_name": tasks_by_id[target]["name"],
                    })
            order = topo_sort(tasks_by_id)
            warnings.append(
                f"检测到 {len(dangling)} 项无明确结束节点的非关键工作，已按规范自动将其尾部归口连接至「{anchor['name']}」前："
                + "、".join(f"{x['from']}({x['from_name']})→{x['to']}({x['to_name']})" for x in auto_closed_links)
            )
        else:
            errors.append(
                f"网络图存在 {len(tails)} 个结束工作（违反单终点规范）："
                + "、".join(f"{tid}({tasks_by_id[tid]['name']})" for tid in tails)
                + "。请将非关键工作尾部连接至「工程预验收」或「联合调试」前，或传入 --auto-close 自动归口。"
            )

    # 2. 检查起点（允许单一总起点工作，或多个无紧前工作共用唯一开始节点 ①）
    heads = [t["id"] for t in tasks if not t["predecessors"]]
    if len(heads) > 1:
        warnings.append(
            f"有 {len(heads)} 项工作无紧前工作（"
            + "、".join(f"{tid}({tasks_by_id[tid]['name']})" for tid in heads)
            + "），双代号网络图中将统一由唯一开始节点 ① 发出。"
        )

    # 3. CPM 正推（ES / EF）
    es: dict[str, int] = {}
    ef: dict[str, int] = {}
    for tid in order:
        preds = tasks_by_id[tid]["predecessors"]
        es[tid] = max((ef[p] for p in preds), default=0)
        ef[tid] = es[tid] + tasks_by_id[tid]["duration"]

    total_duration = max(ef.values())

    # 4. CPM 逆推（LS / LF / TF / FF）
    ls: dict[str, int] = {}
    lf: dict[str, int] = {}
    for tid in reversed(order):
        succs = succ_map.get(tid, [])
        lf[tid] = min((ls[s] for s in succs), default=total_duration)
        ls[tid] = lf[tid] - tasks_by_id[tid]["duration"]

    tf: dict[str, int] = {}
    ff: dict[str, int] = {}
    for tid in order:
        tf[tid] = ls[tid] - es[tid]
        succs = succ_map.get(tid, [])
        if succs:
            ff[tid] = min(es[s] for s in succs) - ef[tid]
        else:
            ff[tid] = total_duration - ef[tid]

    # 5. 提取一条贯通全图的主关键线路（从 ES=0 到 EF=total_duration，全部 TF=0 且无缝紧接）
    crit_ids = [tid for tid in order if tf[tid] == 0]
    main_critical_path: list[str] = []
    start_crit = [tid for tid in crit_ids if es[tid] == 0]
    if start_crit:
        cur = start_crit[0]
        main_critical_path.append(cur)
        while True:
            next_cands = [
                s for s in succ_map.get(cur, [])
                if tf[s] == 0 and es[s] == ef[cur]
            ]
            if not next_cands:
                break
            cur = next_cands[0]
            main_critical_path.append(cur)

    # 6. 核对招标总工期与强制里程碑（同时提供 target_day 与 target_date 时双向校核）
    tender_duration = model.get("tender_duration")
    duration_unit = str(model.get("duration_unit") or "日历天").strip()
    if tender_duration is None or str(tender_duration).strip() == "":
        errors.append("缺少必填字段 tender_duration（招标文件总工期），请补充后重算。")
    else:
        td = int(tender_duration)
        if td <= 0:
            errors.append(f"tender_duration 必须为正整数（当前：{tender_duration}）。")
        elif total_duration != td:
            errors.append(
                f"计算总工期（{total_duration}{duration_unit}）与招标文件总工期（{td}{duration_unit}）不一致，差值 {total_duration - td:+d} {duration_unit}！请调整关键线路工序持续时间。"
            )

    milestone_results = []
    for ms in model.get("milestones") or []:
        mname = str(ms.get("name", "")).strip()
        tid = str(ms.get("task_id", "")).strip()
        tday = ms.get("target_day")
        tdate = ms.get("target_date")
        if tid not in tasks_by_id:
            errors.append(f"里程碑「{mname}」绑定的工作编号 {tid} 不存在。")
            continue
        actual_day = ef[tid]
        actual_date = planned_start + dt.timedelta(days=actual_day - 1)
        ok = True
        details = []
        if tday is not None and str(tday).strip() != "":
            tday_int = int(tday)
            if actual_day > tday_int:
                ok = False
                dmsg = f"计划第{actual_day}{duration_unit}完成，超出招标节点第{tday_int}{duration_unit}"
                details.append(dmsg)
                errors.append(f"里程碑「{mname}」天数超期：{dmsg}")
            else:
                details.append(f"第{actual_day}{duration_unit}完成（≤第{tday_int}{duration_unit}）")
        if tdate:
            td_obj = parse_date(tdate)
            if actual_date > td_obj:
                ok = False
                dmsg = f"计划{actual_date.isoformat()}完成，晚于招标节点{td_obj.isoformat()}"
                details.append(dmsg)
                errors.append(f"里程碑「{mname}」日期超期：{dmsg}")
            else:
                details.append(f"{actual_date.isoformat()}完成（≤{td_obj.isoformat()}）")
        milestone_results.append({
            "name": mname, "task_id": tid, "task_name": tasks_by_id[tid]["name"],
            "actual_day": actual_day, "actual_date": actual_date.isoformat(),
            "ok": ok, "detail": "；".join(details) if details else f"第{actual_day}{duration_unit}（{actual_date.isoformat()}）",
        })

    # 7. 组装完整工作记录
    planned_end = planned_start + dt.timedelta(days=total_duration - 1)
    seasons = detect_seasons(planned_start, planned_end, spring_windows, model)

    computed_tasks = []
    for idx, tid in enumerate(order, 1):
        t = tasks_by_id[tid]
        s_date = planned_start + dt.timedelta(days=es[tid])
        e_date = planned_start + dt.timedelta(days=ef[tid] - 1)
        computed_tasks.append({
            "seq": idx,
            "id": tid,
            "name": t["name"],
            "phase": t["phase"],
            "duration": t["duration"],
            "predecessors": t["predecessors"],
            "successors": succ_map.get(tid, []),
            "es": es[tid],
            "ef": ef[tid],
            "ls": ls[tid],
            "lf": lf[tid],
            "tf": tf[tid],
            "ff": ff[tid],
            "is_critical": (tf[tid] == 0),
            "on_main_critical": (tid in main_critical_path),
            "start_date": s_date.isoformat(),
            "end_date": e_date.isoformat(),
            "crew": t["crew"],
            "equipment": t["equipment"],
            "note": t["note"],
        })

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "project_name": str(model.get("project_name") or "本工程").strip(),
        "project_type": str(model.get("project_type") or "building").strip(),
        "duration_unit": duration_unit,
        "tender_duration": int(tender_duration) if tender_duration is not None else total_duration,
        "total_duration": total_duration,
        "planned_start": planned_start.isoformat(),
        "planned_end": planned_end.isoformat(),
        "start_date_note": start_note,
        "main_critical_path": main_critical_path,
        "main_critical_names": [tasks_by_id[tid]["name"] for tid in main_critical_path],
        "critical_task_count": len(crit_ids),
        "total_task_count": len(computed_tasks),
        "milestones": milestone_results,
        "seasons": seasons,
        "auto_closed_links": auto_closed_links,
        "warnings": warnings,
        "errors": errors,
        "tasks": computed_tasks,
    }


def render_markdown_table(computed: dict, dark_bid: bool = False) -> str:
    u = computed["duration_unit"]
    lines = [
        f"# {computed['project_name']}施工进度计划表",
        "",
        f"- **总工期**：{computed['total_duration']}{u}（计划开工：{computed['planned_start']}，计划竣工：{computed['planned_end']}）",
        f"- **开工日依据**：{computed['start_date_note']}",
        f"- **主关键线路**：{' → '.join(computed['main_critical_names'])}",
        "",
        f"| 序号 | 编号 | 工作名称 | 所属阶段 | 紧前工作 | 持续时间({u}) | 计划开始日期 | 计划完成日期 | 总时差({u}) | 自由时差({u}) | 是否关键 |",
        "|---:|:---:|---|---|:---:|---:|:---:|:---:|---:|---:|:---:|",
    ]
    for t in computed["tasks"]:
        preds = "、".join(t["predecessors"]) if t["predecessors"] else "—"
        crit = "关键" if t["is_critical"] else "非关键"
        lines.append(
            f"| {t['seq']} | {t['id']} | {t['name']} | {t['phase']} | {preds} | "
            f"{t['duration']} | {t['start_date']} | {t['end_date']} | {t['tf']} | {t['ff']} | {crit} |"
        )
    if computed["milestones"]:
        lines += ["", "## 招标强制里程碑节点核对", "", "| 里程碑名称 | 对应工作 | 计划完成 | 核对结论 |", "|---|---|---|---:|"]
        for m in computed["milestones"]:
            lines.append(f"| {m['name']} | {m['task_id']} {m['task_name']} | 第{m['actual_day']}{u}（{m['actual_date']}） | {'符合' if m['ok'] else '超期'} |")
    if computed["seasons"]:
        lines += ["", "## 工期跨越季节性与节假日窗口", "", "| 窗口类型 | 起止日期 | 跨度(天) |", "|---|---|---:|"]
        for s in computed["seasons"]:
            lines.append(f"| {s['label']} | {s['start']} 至 {s['end']} | {s['days']} |")
    if not dark_bid and computed["warnings"]:
        lines += ["", "## 编制与校验说明", ""]
        for w in computed["warnings"]:
            lines.append(f"- {w}")
    return "\n".join(lines) + "\n"


def render_datacard_snippet(computed: dict) -> str:
    u = computed["duration_unit"]
    seasons_str = "；".join(f"{s['label']}（{s['start']}~{s['end']}，{s['days']}天）" for s in computed["seasons"]) or "无特殊跨季窗口"
    lines = [
        "## 进度计划锁死口径（回填《项目数据卡.md》）",
        "",
        f"- **总工期**：`{computed['total_duration']}{u}`（全文严禁写成其他工期单位）",
        f"- **计划开竣工日期**：`{computed['planned_start']}` 开工，`{computed['planned_end']}` 竣工（含首尾共 `{computed['total_duration']}{u}`）",
        f"- **开工日确定依据**：{computed['start_date_note']}",
        f"- **主关键线路**：{' → '.join(computed['main_critical_names'])}",
        f"- **跨越季节性窗口**：{seasons_str}",
        "- **主要阶段里程碑**：",
    ]
    for t in computed["tasks"]:
        if t["is_critical"]:
            lines.append(f"  - `{t['id']} {t['name']}`：{t['start_date']} ~ {t['end_date']}（第 {t['es']+1}~{t['ef']} {u}，持续 {t['duration']}{u}）")
    return "\n".join(lines) + "\n"


def export_excel(computed: dict, out_xlsx: Path) -> bool:
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError:
        return False

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "施工进度计划表"
    u = computed["duration_unit"]

    ws.merge_cells("A1:K1")
    ws["A1"] = f"{computed['project_name']}施工进度计划表（总工期：{computed['total_duration']}{u}）"
    ws["A1"].font = Font(name="宋体", size=14, bold=True)
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    headers = [
        "序号", "编号", "工作名称", "所属阶段", "紧前工作",
        f"持续时间({u})", "计划开始日期", "计划完成日期", f"总时差({u})", f"自由时差({u})", "关键线路"
    ]
    ws.append(headers)
    head_fill = PatternFill("solid", fgColor="D9E1F2")
    crit_fill = PatternFill("solid", fgColor="FCE4D6")
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=2, column=col_idx)
        cell.font = Font(name="宋体", size=11, bold=True)
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for t in computed["tasks"]:
        row_vals = [
            t["seq"], t["id"], t["name"], t["phase"],
            "、".join(t["predecessors"]) if t["predecessors"] else "—",
            t["duration"], t["start_date"], t["end_date"], t["tf"], t["ff"],
            "关键" if t["is_critical"] else "非关键",
        ]
        ws.append(row_vals)
        r = ws.max_row
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = Font(name="宋体", size=10, bold=t["is_critical"])
            cell.alignment = Alignment(horizontal="center" if c not in (3, 4) else "left", vertical="center")
            if t["is_critical"]:
                cell.fill = crit_fill

    widths = [6, 8, 28, 16, 14, 14, 14, 14, 12, 12, 10]
    for idx, w in enumerate(widths, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_xlsx)
    return True


def main() -> int:
    configure_stdio()
    ap = argparse.ArgumentParser(description="工程进度计划 CPM 计算与拓扑合规校验引擎")
    ap.add_argument("--model", required=True, help="输入 schedule_model.json 路径")
    ap.add_argument("--out-dir", required=True, help="输出目录（如 04_plans）")
    ap.add_argument("--holidays", help="可选自定义节假日 JSON 路径")
    ap.add_argument("--auto-close", action="store_true", help="自动将无明确结束节点的非关键工作尾部连接至预验收/联合调试前")
    ap.add_argument("--dark-bid", action="store_true", help="按暗标口径导出进度计划表")
    ap.add_argument("--strict", action="store_true", help="存在错误时返回非 0 退出码")
    args = ap.parse_args()

    model = json.loads(Path(args.model).read_text(encoding="utf-8-sig"))
    computed = compute_schedule(
        model,
        auto_close=args.auto_close,
        holidays_path=Path(args.holidays) if args.holidays else None,
    )

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    comp_path = out_dir / "computed_schedule.json"
    comp_path.write_text(json.dumps(computed, ensure_ascii=False, indent=2), encoding="utf-8")

    md_path = out_dir / "进度计划表.md"
    md_path.write_text(render_markdown_table(computed, dark_bid=args.dark_bid), encoding="utf-8")

    card_path = out_dir / "项目数据卡_进度回填片段.md"
    card_path.write_text(render_datacard_snippet(computed), encoding="utf-8")

    xlsx_path = out_dir / "进度计划表.xlsx"
    xlsx_ok = export_excel(computed, xlsx_path)

    u = computed["duration_unit"]
    print(f"项目：{computed['project_name']}")
    print(f"工期：{computed['total_duration']}{u}（{computed['planned_start']} ~ {computed['planned_end']}）")
    print(f"开工依据：{computed['start_date_note']}")
    print(f"主关键线路：{' → '.join(computed['main_critical_names'])}")
    print(f"工作总数：{computed['total_task_count']}（关键工作 {computed['critical_task_count']} 项）")
    for w in computed["warnings"]:
        print(f"  [提示] {w}")
    for e in computed["errors"]:
        print(f"  [错误] {e}")
    print(f"→ {comp_path}")
    print(f"→ {md_path}")
    print(f"→ {card_path}")
    if xlsx_ok:
        print(f"→ {xlsx_path}")
    if args.strict and computed["errors"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
