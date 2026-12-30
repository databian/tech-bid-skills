#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工程施工总平面布置校验、临时用地汇总、机械覆盖校核与项目数据卡回填引擎。

功能：
1. 校验 layout_model.json 是否齐全房建 6 大必含要素（大门、场内道路、指北针、围挡、大型施工机械、图例）；
2. 校核消防/运输主干道宽度是否满足 ≥4.0m 规范要求；
3. 校核主体阶段塔吊覆盖范围与多台塔吊塔身安全间距（提醒错高防碰撞）；
4. 自动统计三阶段各临时设施用地面积，输出：
   - layout_validated.json（供 render_layout.py 直接出图）
   - 临时用地面积表.md（可直接插入技术标正文）
   - 临时用地面积表.xlsx（如安装 openpyxl）
   - 项目数据卡_平布回填片段.md（锁死《项目数据卡.md》口径，杜绝 C7 前后矛盾）

用法：
    python layout_engine.py --model layout_model.json --out-dir ./04_plans [--strict]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def validate_and_analyze(model: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []

    project_name = str(model.get("project_name") or "本工程").strip()
    project_type = str(model.get("project_type") or "building").strip()
    site = model.get("site") or {}
    sw = float(site.get("width_m") or 0)
    sh = float(site.get("height_m") or 0)
    if sw <= 10 or sh <= 10:
        errors.append("site.width_m 与 site.height_m 必须为大于 10 的有效米制尺寸。")

    # 1. 必含 6 大要素检查
    gates = model.get("gates") or []
    roads = model.get("roads") or []
    fence = model.get("fence")
    stages = model.get("stages") or {}
    buildings = model.get("buildings") or []

    if not gates:
        errors.append("缺少必含要素：大门（gates 不能为空）。")
    else:
        for idx, g in enumerate(gates, 1):
            try:
                float(g["x"])
                float(g["y"])
            except Exception:
                errors.append(f"大门 gates[{idx}] 缺少有效数值坐标 x/y。")

    if not roads:
        errors.append("缺少必含要素：场内道路（roads 不能为空）。")
    else:
        for idx, r in enumerate(roads, 1):
            pts = r.get("points") if isinstance(r, dict) else None
            if not isinstance(pts, list) or len(pts) < 2:
                errors.append(f"场内道路 roads[{idx}] 缺少有效的 points 折线坐标（至少需 2 个点）。")
            else:
                for pidx, pt in enumerate(pts, 1):
                    if not isinstance(pt, (list, tuple)) or len(pt) < 2:
                        errors.append(f"场内道路 roads[{idx}].points[{pidx}] 坐标格式无效，应为 [x, y]。")
                    else:
                        try:
                            float(pt[0])
                            float(pt[1])
                        except Exception:
                            errors.append(f"场内道路 roads[{idx}].points[{pidx}] 必须为有效数值。")

    if fence is False:
        errors.append("缺少必含要素：封闭围挡（fence 不可关闭）。")
    if model.get("show_north_arrow", True) is False:
        errors.append("缺少必含要素：指北针（show_north_arrow 不可关闭）。")
    if model.get("show_legend", True) is False:
        errors.append("缺少必含要素：图例（show_legend 不可关闭）。")
    if not stages:
        errors.append("stages 不能为空，房建项目应至少包含 foundation / structure / decoration 三阶段。")
    elif project_type == "building":
        missing_stages = [k for k in ("foundation", "structure", "decoration") if k not in stages]
        if missing_stages:
            errors.append(f"房建项目缺少标准施工阶段：{', '.join(missing_stages)}（应齐全 foundation / structure / decoration）。")

    for idx, b in enumerate(buildings, 1):
        try:
            float(b["x"])
            float(b["y"])
            if float(b["w"]) <= 0 or float(b["h"]) <= 0:
                errors.append(f"建筑物 buildings[{idx}] 尺寸 w/h 必须大于 0。")
        except Exception:
            errors.append(f"建筑物 buildings[{idx}] 缺少有效数值字段 x/y/w/h。")

    # 2. 道路宽度校核（消防车道 ≥ 4.0m）
    min_road_w = min((float(r.get("width_m", 4.0)) for r in roads if isinstance(r, dict)), default=0.0)
    if roads and min_road_w < 4.0:
        warnings.append(f"检测到场内道路最小宽度为 {min_road_w:.1f}m，小于消防车道 4.0m 规范底线，建议加宽至 ≥4.0m（主干道建议 6.0m）。")

    # 3. 逐阶段检查机械与临建
    stage_summaries = []
    all_machines = []
    all_zones_union: dict[str, dict] = {}
    has_any_machine = False

    for skey, sdata in stages.items():
        sname = str(sdata.get("name") or skey)
        machines = sdata.get("machines") or []
        zones = (model.get("common_zones") or []) + (sdata.get("zones") or [])
        if machines:
            has_any_machine = True
        else:
            warnings.append(f"阶段「{sname}」未配置大型施工机械。")

        for midx, m in enumerate(machines, 1):
            try:
                float(m["x"])
                float(m["y"])
            except Exception:
                errors.append(f"阶段「{sname}」机械 machines[{midx}] 缺少有效数值坐标 x/y。")

        # 塔吊间距与覆盖检查
        cranes = [m for m in machines if m.get("type") == "tower_crane" and "x" in m and "y" in m]
        for i in range(len(cranes)):
            for j in range(i + 1, len(cranes)):
                c1, c2 = cranes[i], cranes[j]
                try:
                    dist = math.hypot(float(c1["x"]) - float(c2["x"]), float(c1["y"]) - float(c2["y"]))
                except Exception:
                    continue
                r1 = float(c1.get("radius_m", 50))
                r2 = float(c2.get("radius_m", 50))
                if dist < r1 + r2:
                    if dist < max(r1, r2) + 2.0:
                        warnings.append(
                            f"阶段「{sname}」{c1['label']}与{c2['label']}塔身间距 {dist:.1f}m，存在覆盖重叠，施工中须保证塔吊高差≥2m 并安装群塔防碰撞系统。"
                        )
                    else:
                        warnings.append(
                            f"阶段「{sname}」{c1['label']}与{c2['label']}回转半径有交集（间距 {dist:.1f}m < {r1+r2:.1f}m），须采取错高布置及回转限位防碰撞措施。"
                        )

        zone_area = 0.0
        stage_zone_agg: dict[str, dict] = {}
        for zidx, z in enumerate(zones, 1):
            try:
                if z.get("area_m2") is not None:
                    area = float(z["area_m2"])
                else:
                    area = float(z["w"]) * float(z["h"])
                float(z.get("x", 0))
                float(z.get("y", 0))
            except Exception:
                errors.append(f"阶段「{sname}」临建 zones[{zidx}] 缺少有效尺寸或坐标。")
                continue
            if area < 0:
                errors.append(f"阶段「{sname}」临建 zones[{zidx}] 占地面积不能为负。")
                continue
            zone_area += area
            cat = str(z.get("category") or "生产区")
            lbl = str(z.get("label") or "临建")
            zkey = f"{cat}::{lbl}"
            if zkey not in stage_zone_agg:
                stage_zone_agg[zkey] = {
                    "label": lbl,
                    "category": cat,
                    "area_m2": area,
                    "count": 1,
                    "note": str(z.get("note") or ""),
                }
            else:
                stage_zone_agg[zkey]["area_m2"] += area
                stage_zone_agg[zkey]["count"] += 1
                if z.get("note") and z["note"] not in stage_zone_agg[zkey]["note"]:
                    stage_zone_agg[zkey]["note"] = (
                        f"{stage_zone_agg[zkey]['note']}；{z['note']}".strip("；")
                    )

        for zkey, item in stage_zone_agg.items():
            rounded_area = round(item["area_m2"], 1)
            note = item["note"]
            if item["count"] > 1:
                cnt_tag = f"同阶段共{item['count']}处合计"
                note = f"{note}（{cnt_tag}）" if note else cnt_tag
            if zkey not in all_zones_union:
                all_zones_union[zkey] = {
                    "label": item["label"],
                    "category": item["category"],
                    "area_m2": rounded_area,
                    "stages": [sname],
                    "note": note,
                }
            else:
                if sname not in all_zones_union[zkey]["stages"]:
                    all_zones_union[zkey]["stages"].append(sname)
                all_zones_union[zkey]["area_m2"] = max(all_zones_union[zkey]["area_m2"], rounded_area)
                if note and not all_zones_union[zkey]["note"]:
                    all_zones_union[zkey]["note"] = note

        for m in machines:
            all_machines.append({
                "stage": sname,
                "type": m.get("type", "machine"),
                "label": m.get("label", "机械"),
                "spec": m.get("spec", ""),
                "radius_m": m.get("radius_m"),
                "x": m.get("x"),
                "y": m.get("y"),
            })

        stage_summaries.append({
            "key": skey,
            "name": sname,
            "machine_count": len(machines),
            "zone_count": len(zones),
            "temp_area_m2": round(zone_area, 1),
        })

    if not has_any_machine:
        errors.append("缺少必含要素：全阶段均未配置任何大型施工机械（machines）。")

    # 检查是否包含基础环保安全设施（加分项提醒）
    all_zone_labels = " ".join(v["label"] for v in all_zones_union.values())
    has_wash_bay = ("洗车" in all_zone_labels) or any(bool(g.get("has_wash_bay")) for g in gates)
    if not has_wash_bay:
        warnings.append("建议在大门出入口配置洗车池与三级沉淀池，提升绿色文明施工评分。")

    zone_categories = sorted({v["category"] for v in all_zones_union.values()})
    three_zone_separated = {"办公区", "生活区", "生产区"}.issubset(set(zone_categories))

    zone_table = sorted(all_zones_union.values(), key=lambda x: (x["category"], -x["area_m2"]))
    total_temp_area = round(sum(z["area_m2"] for z in zone_table), 1)

    return {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "project_name": project_name,
        "project_type": project_type,
        "site": {
            "width_m": sw,
            "height_m": sh,
            "area_m2": round(sw * sh, 1),
            "north_angle_deg": float(site.get("north_angle_deg", 0)),
        },
        "base_image": model.get("base_image") or "",
        "gates_count": len(gates),
        "has_wash_bay": has_wash_bay,
        "min_road_width_m": min_road_w,
        "buildings_count": len(buildings),
        "zone_categories": zone_categories,
        "three_zone_separated": three_zone_separated,
        "stage_summaries": stage_summaries,
        "zone_table": zone_table,
        "total_temp_area_m2": total_temp_area,
        "machines_table": all_machines,
        "warnings": warnings,
        "errors": errors,
        "model": model,
    }


def render_markdown_tables(validated: dict) -> str:
    lines = [
        f"# {validated['project_name']}施工总平面布置汇总表",
        "",
        f"- **场区红线尺寸**：约 {validated['site']['width_m']:.0f}m × {validated['site']['height_m']:.0f}m（用地面积约 {validated['site']['area_m2']:.0f}m²）",
        f"- **出入口设置**：共设 {validated['gates_count']} 处大门；场内主要通道最小宽度 {validated['min_road_width_m']:.1f}m",
        f"- **临时用地总面积**：约 {validated['total_temp_area_m2']:.1f}m²",
        "",
        "## 一、临时用地面积汇总表",
        "",
        "| 序号 | 功能分区 | 临时设施名称 | 占地面积(m²) | 使用阶段 | 备注 |",
        "|---:|:---:|---|---:|---|---|",
    ]
    for i, z in enumerate(validated["zone_table"], 1):
        lines.append(
            f"| {i} | {z['category']} | {z['label']} | {z['area_m2']:.1f} | {'、'.join(z['stages'])} | {z['note'] or '—'} |"
        )
    zone_note = (
        "办公区、生活区、生产加工区三区分离"
        if validated.get("three_zone_separated")
        else f"已配置分区：{'、'.join(validated.get('zone_categories') or ['临时设施'])}"
    )
    lines.append(f"| — | **合计** | **临时设施用地总计** | **{validated['total_temp_area_m2']:.1f}** | — | {zone_note} |")

    lines += [
        "",
        "## 二、各阶段大型施工机械平面布置参数表",
        "",
        "| 序号 | 施工阶段 | 机械名称 | 规格型号/参数 | 覆盖半径(m) | 场区坐标(X,Y) |",
        "|---:|:---:|---|---|---:|:---:|",
    ]
    for i, m in enumerate(validated["machines_table"], 1):
        rad = f"{m['radius_m']}m" if m.get("radius_m") else "—"
        lines.append(
            f"| {i} | {m['stage']} | {m['label']} | {m['spec'] or '按方案配置'} | {rad} | ({m['x']}, {m['y']}) |"
        )
    return "\n".join(lines) + "\n"


def render_datacard_snippet(validated: dict) -> str:
    stage_str = "、".join(f"{s['name']}（机械{s['machine_count']}台套，临建{s['temp_area_m2']:.0f}m²）" for s in validated["stage_summaries"])
    cranes = [m for m in validated["machines_table"] if m["type"] == "tower_crane"]
    crane_str = "；".join(f"{c['label']}（{c['spec'] or '塔吊'}，R={c['radius_m']}m）" for c in cranes) or "无固定塔吊（以汽车吊/场内机械为主）"
    wash_str = "（配洗车池与三级沉淀池）" if validated.get("has_wash_bay") else "（未单独标示洗车池，建议在主要出入口配套设置）"
    zone_str = (
        "办公区、生活区、生产加工区三区分离"
        if validated.get("three_zone_separated")
        else f"包含{'、'.join(validated.get('zone_categories') or ['临时设施'])}"
    )
    lines = [
        "## 施工总平面布置锁死口径（回填《项目数据卡.md》）",
        "",
        f"- **场区规模与出入口**：红线约 `{validated['site']['width_m']:.0f}m × {validated['site']['height_m']:.0f}m`，设 `{validated['gates_count']}` 处大门{wash_str}，场内通道最小宽 `{validated['min_road_width_m']:.1f}m`。",
        f"- **阶段划分**：{stage_str}。",
        f"- **大型垂直运输机械**：{crane_str}。",
        f"- **临时设施总用地**：约 `{validated['total_temp_area_m2']:.1f}m²`（{zone_str}）。",
    ]
    return "\n".join(lines) + "\n"


def export_excel(validated: dict, out_xlsx: Path) -> bool:
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError:
        return False

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "临时用地面积表"
    ws.merge_cells("A1:F1")
    ws["A1"] = f"{validated['project_name']}临时设施用地面积汇总表"
    ws["A1"].font = Font(name="宋体", size=14, bold=True)
    ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    headers = ["序号", "功能分区", "临时设施名称", "占地面积(m²)", "使用阶段", "备注"]
    ws.append(headers)
    hfill = PatternFill("solid", fgColor="D9E1F2")
    for c in range(1, 7):
        cell = ws.cell(row=2, column=c)
        cell.font = Font(name="宋体", size=11, bold=True)
        cell.fill = hfill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for i, z in enumerate(validated["zone_table"], 1):
        ws.append([i, z["category"], z["label"], z["area_m2"], "、".join(z["stages"]), z["note"] or "—"])
        for c in range(1, 7):
            ws.cell(row=ws.max_row, column=c).font = Font(name="宋体", size=10)
            ws.cell(row=ws.max_row, column=c).alignment = Alignment(horizontal="center" if c in (1, 2, 4) else "left", vertical="center")
    zone_note = (
        "办公区、生活区、生产加工区三区分离"
        if validated.get("three_zone_separated")
        else f"已配置分区：{'、'.join(validated.get('zone_categories') or ['临时设施'])}"
    )
    ws.append(["", "合计", "临时设施用地总计", validated["total_temp_area_m2"], "—", zone_note])
    for c in range(1, 7):
        ws.cell(row=ws.max_row, column=c).font = Font(name="宋体", size=10, bold=True)

    for idx, w in enumerate([8, 14, 24, 16, 26, 22], 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(idx)].width = w

    out_xlsx.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_xlsx)
    return True


def main() -> int:
    configure_stdio()
    ap = argparse.ArgumentParser(description="工程施工总平面布置校验与临建/机械汇总引擎")
    ap.add_argument("--model", required=True, help="输入 layout_model.json 路径")
    ap.add_argument("--out-dir", required=True, help="输出目录（如 04_plans）")
    ap.add_argument("--strict", action="store_true", help="存在错误时返回非 0 退出码")
    args = ap.parse_args()

    model = json.loads(Path(args.model).read_text(encoding="utf-8-sig"))
    validated = validate_and_analyze(model)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    val_path = out_dir / "layout_validated.json"
    val_path.write_text(json.dumps(validated, ensure_ascii=False, indent=2), encoding="utf-8")

    md_path = out_dir / "临时用地面积表.md"
    md_path.write_text(render_markdown_tables(validated), encoding="utf-8")

    card_path = out_dir / "项目数据卡_平布回填片段.md"
    card_path.write_text(render_datacard_snippet(validated), encoding="utf-8")

    xlsx_path = out_dir / "临时用地面积表.xlsx"
    xlsx_ok = export_excel(validated, xlsx_path)

    print(f"项目：{validated['project_name']}")
    print(f"场地：{validated['site']['width_m']:.0f}m × {validated['site']['height_m']:.0f}m，临时用地总计 {validated['total_temp_area_m2']:.1f}m²")
    for s in validated["stage_summaries"]:
        print(f"  - {s['name']}：大型机械 {s['machine_count']} 台套，临建区 {s['zone_count']} 处（{s['temp_area_m2']:.1f}m²）")
    for w in validated["warnings"]:
        print(f"  [提示] {w}")
    for e in validated["errors"]:
        print(f"  [错误] {e}")
    print(f"→ {val_path}")
    print(f"→ {md_path}")
    print(f"→ {card_path}")
    if xlsx_ok:
        print(f"→ {xlsx_path}")
    if args.strict and validated["errors"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
