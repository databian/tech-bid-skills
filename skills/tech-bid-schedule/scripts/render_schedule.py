#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工程进度计划高清出图渲染器（纯 Pillow，零 matplotlib 依赖）：
1. 施工进度计划横道图（Gantt Chart PNG，300 DPI，支持明标彩色与暗标纯黑白）；
2. 双代号时标网络计划图（Time-Scaled AOA Network PNG，300 DPI，后台强制校验单起点与单终点、
   顶部公历/日历天双重时间标尺、关键线路高亮、自由时差波浪线、垂直虚箭线、节点编号严格 i < j）。

版面与字体规范：
- 全图统一采用宋体（SimSun），大字号高清晰度（正文字号仅比主标题小 1~2 号），插进 A4/A3 Word 清晰易读；
- 舒适横版长宽比（约 1.50:1 ~ 1.80:1）；
- 顶部仅保留一行主标题；总工期、计划开竣工日期与图例统一排布于图框下方；
- 暗标模式严格纯黑白/灰度（零彩色像素、无企业/人员身份信息）。

用法：
    python render_schedule.py --computed computed_schedule.json --out-dir ./04_plans [--dark-bid]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
from collections import defaultdict, deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


CUSTOM_FONT_PATH: str | None = None


def find_songti_path(custom_font: str | None = None) -> str | None:
    """全图统一优先使用宋体（SimSun）；支持通过 --font 显式指定跨平台中文字体。"""
    cf = custom_font or CUSTOM_FONT_PATH
    if cf:
        if Path(cf).is_file():
            return cf
        raise FileNotFoundError(f"指定的字体文件不存在：{cf}")
    candidates = [
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\simsunb.ttf",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/STSong.ttf",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\msyh.ttc",
    ]
    for p in candidates:
        if Path(p).is_file():
            return p
    return None


def load_font(size: int) -> ImageFont.FreeTypeFont:
    fp = find_songti_path()
    if not fp:
        raise RuntimeError(
            "当前系统未检测到可用中文字体（宋体 SimSun / Songti / NotoSerifCJK），无法正确渲染中文工程图；"
            "请安装宋体或中文字体，或通过 --font 指定 .ttf/.ttc 字体路径。"
        )
    return ImageFont.truetype(fp, size)


def text_size(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def draw_text_styled(
    draw: ImageDraw.ImageDraw,
    pos: tuple[float, float],
    text: str,
    font,
    fill,
    bold: bool = False,
) -> None:
    """宋体加粗采用轻量描边模拟（simsun.ttc 无原生粗体文件），暗标正文默认常规体。"""
    if bold:
        draw.text(pos, text, font=font, fill=fill, stroke_width=1, stroke_fill=fill)
    else:
        draw.text(pos, text, font=font, fill=fill)


def draw_centered_text(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    font,
    fill,
    bold: bool = False,
) -> None:
    w, h = text_size(draw, text, font)
    draw_text_styled(draw, (cx - w / 2, cy - h / 2), text, font, fill, bold=bold)


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_w: int, max_lines: int = 2) -> list[str]:
    if not text:
        return [""]
    w, _ = text_size(draw, text, font)
    if w <= max_w or max_lines <= 1:
        if w <= max_w:
            return [text]
        s = text
        while s and text_size(draw, s + "…", font)[0] > max_w and len(s) > 1:
            s = s[:-1]
        return [s + "…"]
    if max_lines == 2 and len(text) >= 2:
        best_split = None
        best_score = float("inf")
        for k in range(1, len(text)):
            l1, l2 = text[:k], text[k:]
            w1 = text_size(draw, l1, font)[0]
            w2 = text_size(draw, l2, font)[0]
            overflow = max(0, w1 - max_w) + max(0, w2 - max_w)
            single_pen = 600 if (len(l1) == 1 or len(l2) == 1) else 0
            score = overflow * 10 + abs(w1 - w2) + single_pen
            if score < best_score:
                best_score = score
                best_split = (l1, l2)
        if best_split:
            l1, l2 = best_split
            while len(l2) > 2 and text_size(draw, l2, font)[0] > max_w * 1.35:
                l2 = l2[:-2] + "…"
            return [l1, l2]
    return [text]


def draw_dashed_line(
    draw: ImageDraw.ImageDraw,
    x0: float, y0: float, x1: float, y1: float,
    fill, width: int = 2, dash: int = 10, gap: int = 7,
) -> None:
    dx, dy = x1 - x0, y1 - y0
    dist = math.hypot(dx, dy)
    if dist < 1e-3:
        return
    ux, uy = dx / dist, dy / dist
    pos = 0.0
    while pos < dist:
        end = min(pos + dash, dist)
        draw.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)], fill=fill, width=width)
        pos += dash + gap


def draw_arrow_head(draw: ImageDraw.ImageDraw, x_tip: float, y_tip: float, direction: str, fill, size: int = 11) -> None:
    s = size
    half = s * 0.48
    if direction == "right":
        pts = [(x_tip, y_tip), (x_tip - s, y_tip - half), (x_tip - s, y_tip + half)]
    elif direction == "down":
        pts = [(x_tip, y_tip), (x_tip - half, y_tip - s), (x_tip + half, y_tip - s)]
    elif direction == "up":
        pts = [(x_tip, y_tip), (x_tip - half, y_tip + s), (x_tip + half, y_tip + s)]
    else:
        return
    draw.polygon(pts, fill=fill)


def draw_wavy_line(
    draw: ImageDraw.ImageDraw,
    x0: float, x1: float, y: float,
    fill, width: int = 2, amp: float = 5.5, period: float = 16.0,
) -> None:
    if x1 - x0 < 3:
        return
    pts = []
    steps = max(12, int((x1 - x0) / 2.0))
    for i in range(steps + 1):
        t = i / steps
        x = x0 + (x1 - x0) * t
        env = min(1.0, (x - x0) / 6.0, (x1 - x) / 6.0)
        wy = y + math.sin((x - x0) * 2.0 * math.pi / period) * amp * env
        pts.append((x, wy))
    draw.line(pts, fill=fill, width=width, joint="curve")


def draw_hatched_rect(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, outline, hatch_color, step: int = 10, width: int = 2) -> None:
    draw.rectangle([x0, y0, x1, y1], fill=(255, 255, 255), outline=outline, width=width)
    h = y1 - y0
    for x in range(x0 - h, x1 + h, step):
        p0 = (max(x0, x), y1 - max(0, x0 - x))
        p1 = (min(x1, x + h), y0 + max(0, x + h - x1))
        if p0[0] <= p1[0] and p0[1] >= p1[1]:
            draw.line([p0, p1], fill=hatch_color, width=1)


def get_theme(dark_bid: bool) -> dict:
    if dark_bid:
        return {
            "bg": (255, 255, 255),
            "text": (0, 0, 0),
            "subtext": (35, 35, 35),
            "border": (0, 0, 0),
            "grid": (205, 205, 205),
            "header_bg": (238, 238, 238),
            "row_alt": (248, 248, 248),
            "crit": (0, 0, 0),
            "crit_fill": (25, 25, 25),
            "normal": (30, 30, 30),
            "normal_fill": (255, 255, 255),
            "wave": (30, 30, 30),
            "dummy": (30, 30, 30),
            "node_bg": (255, 255, 255),
            "dark_bid": True,
        }
    return {
        "bg": (255, 255, 255),
        "text": (20, 30, 45),
        "subtext": (65, 80, 100),
        "border": (55, 75, 105),
        "grid": (218, 226, 236),
        "header_bg": (232, 240, 252),
        "row_alt": (247, 250, 254),
        "crit": (198, 40, 40),
        "crit_fill": (211, 47, 47),
        "normal": (21, 101, 192),
        "normal_fill": (41, 121, 205),
        "wave": (84, 110, 122),
        "dummy": (90, 104, 120),
        "node_bg": (255, 255, 255),
        "dark_bid": False,
    }


def month_ticks(start_date: dt.date, total_days: int) -> list[tuple[int, int, str]]:
    out = []
    cur_day = 0
    while cur_day < total_days:
        d = start_date + dt.timedelta(days=cur_day)
        nxt = dt.date(d.year + 1, 1, 1) if d.month == 12 else dt.date(d.year, d.month + 1, 1)
        span = min((nxt - d).days, total_days - cur_day)
        out.append((cur_day, cur_day + span, f"{d.year}.{d.month:02d}"))
        cur_day += span
    return out


def choose_day_step(total_days: int) -> int:
    if total_days <= 60:
        return 5
    if total_days <= 150:
        return 10
    if total_days <= 300:
        return 15
    if total_days <= 500:
        return 30
    return 60


def render_gantt(computed: dict, out_path: Path, dark_bid: bool = False) -> None:
    S = 2
    th = get_theme(dark_bid)
    tasks = computed["tasks"]
    total_days = computed["total_duration"]
    u = computed["duration_unit"]
    start_date = dt.date.fromisoformat(computed["planned_start"])
    use_bold = not dark_bid  # 暗标全常规宋体，明标主标题/关键项适度加粗

    # 统一宋体 + 大字号（正文 20px、副文字 18px，仅比标题 28px 小 1~2 号）
    margin_x = 40
    title_h = 74
    header_h = 84
    row_h = max(56, min(68, int(840 / max(len(tasks), 9))))
    footer_h = 114
    col_widths = [64, 300, 108, 212]  # 序号、工作名称、工期、起止日期
    table_w = sum(col_widths)
    chart_w = 1120
    W = margin_x * 2 + table_w + chart_w  # 1884px
    H = title_h + header_h + len(tasks) * row_h + footer_h

    img = Image.new("RGB", (W * S, H * S), th["bg"])
    draw = ImageDraw.Draw(img)

    f_title = load_font(28 * S)
    f_head = load_font(20 * S)
    f_cell = load_font(20 * S)
    f_sub = load_font(18 * S)
    f_tick = load_font(17 * S)
    f_info = load_font(20 * S)

    # 一行主标题
    title_txt = f"{computed['project_name']}施工总进度计划横道图"
    draw_centered_text(draw, (W * S) / 2, (title_h * S) / 2, title_txt, f_title, th["text"], bold=use_bold)

    x_table = margin_x * S
    x_chart = (margin_x + table_w) * S
    y_head = title_h * S
    y_body = (title_h + header_h) * S
    body_h = len(tasks) * row_h * S
    cw_s = chart_w * S

    def day_x(day: float) -> float:
        return x_chart + (day / total_days) * cw_s

    # 表头
    draw.rectangle([x_table, y_head, (margin_x + table_w + chart_w) * S, y_body], fill=th["header_bg"], outline=th["border"], width=2)
    cx = x_table
    col_titles = ["序号", "工作名称", f"工期\n({u})", "计划起止日期"]
    for w_col, ct in zip(col_widths, col_titles):
        draw.line([(cx, y_head), (cx, y_body + body_h)], fill=th["border"], width=2)
        if "\n" in ct:
            l1, l2 = ct.split("\n", 1)
            draw_centered_text(draw, cx + (w_col * S) / 2, y_head + (header_h * S) * 0.34, l1, f_head, th["text"], bold=use_bold)
            draw_centered_text(draw, cx + (w_col * S) / 2, y_head + (header_h * S) * 0.70, l2, f_tick, th["text"])
        else:
            draw_centered_text(draw, cx + (w_col * S) / 2, y_head + (header_h * S) / 2, ct, f_head, th["text"], bold=use_bold)
        cx += w_col * S

    # 双行时间轴表头（上：年月；下：日历天）
    y_mid_head = y_head + (header_h * S) // 2
    draw.line([(x_chart, y_mid_head), (x_chart + cw_s, y_mid_head)], fill=th["border"], width=2)
    for ds, de, mlabel in month_ticks(start_date, total_days):
        x0, x1 = day_x(ds), day_x(de)
        draw.line([(x0, y_head), (x0, y_mid_head)], fill=th["border"], width=1)
        if x1 - x0 >= 66 * S:
            draw_centered_text(draw, (x0 + x1) / 2, (y_head + y_mid_head) / 2, mlabel, f_tick, th["text"])
        elif x1 - x0 >= 38 * S:
            draw_centered_text(draw, (x0 + x1) / 2, (y_head + y_mid_head) / 2, mlabel[5:], f_tick, th["text"])

    step = choose_day_step(total_days)
    for d in range(0, total_days + 1, step):
        gx = day_x(d)
        draw.line([(gx, y_mid_head), (gx, y_body + body_h)], fill=th["grid"], width=1)
        draw.line([(gx, y_mid_head), (gx, y_body)], fill=th["border"], width=1)
        if d < total_days - step * 0.4 or d == total_days:
            ox = 12 * S if d == 0 else (-14 * S if d == total_days else 0)
            draw_centered_text(draw, gx + ox, (y_mid_head + y_body) / 2, f"{d}", f_tick, th["subtext"])
    if total_days % step != 0:
        gx = day_x(total_days)
        draw_centered_text(draw, gx - 16 * S, (y_mid_head + y_body) / 2, f"{total_days}", f_tick, th["subtext"])

    # 逐行绘制工作与横道
    for idx, t in enumerate(tasks):
        ry0 = y_body + idx * row_h * S
        ry1 = ry0 + row_h * S
        rmid = (ry0 + ry1) / 2
        if idx % 2 == 1:
            draw.rectangle([x_table + 1, ry0, x_chart + cw_s - 1, ry1], fill=th["row_alt"])
        draw.line([(x_table, ry1), (x_chart + cw_s, ry1)], fill=th["grid"], width=1)

        c0 = x_table
        draw_centered_text(draw, c0 + col_widths[0] * S / 2, rmid, str(t["seq"]), f_cell, th["text"])
        c1 = c0 + col_widths[0] * S
        t_bold = use_bold and t["is_critical"]
        t_fill = th["crit"] if t["is_critical"] else th["text"]
        tlines = wrap_text(draw, t["name"], f_cell, (col_widths[1] - 16) * S, max_lines=1)
        _, th_px = text_size(draw, tlines[0], f_cell)
        draw_text_styled(draw, (c1 + 10 * S, rmid - th_px / 2), tlines[0], f_cell, t_fill, bold=t_bold)
        c2 = c1 + col_widths[1] * S
        draw_centered_text(draw, c2 + col_widths[2] * S / 2, rmid, str(t["duration"]), f_cell, t_fill, bold=t_bold)
        c3 = c2 + col_widths[2] * S
        date_str = f"{t['start_date'][2:]}~{t['end_date'][2:]}"
        draw_centered_text(draw, c3 + col_widths[3] * S / 2, rmid, date_str, f_sub, th["subtext"])

        cx = x_table
        for w_col in col_widths:
            draw.line([(cx, ry0), (cx, ry1)], fill=th["border"], width=1)
            cx += w_col * S

        bx0 = int(day_x(t["es"]))
        bx1 = max(bx0 + 8 * S, int(day_x(t["ef"])))
        bar_pad = max(11, int(row_h * 0.21))
        by0 = int(ry0 + bar_pad * S)
        by1 = int(ry1 - bar_pad * S)

        if t["is_critical"]:
            draw.rectangle([bx0, by0, bx1, by1], fill=th["crit_fill"], outline=th["crit"], width=2)
        else:
            if dark_bid:
                draw_hatched_rect(draw, bx0, by0, bx1, by1, outline=th["normal"], hatch_color=(105, 105, 105), step=9 * S, width=2)
            else:
                draw.rectangle([bx0, by0, bx1, by1], fill=th["normal_fill"], outline=th["normal"], width=2)
            if t["ff"] > 0:
                fx1 = int(day_x(t["ef"] + t["ff"]))
                draw_dashed_line(draw, bx1 + 2, rmid, fx1, rmid, fill=th["wave"], width=2, dash=9 * S, gap=6 * S)
                draw.line([(fx1, by0 + 5 * S), (fx1, by1 - 5 * S)], fill=th["wave"], width=2)

        dur_lbl = f"{t['duration']}{u}"
        lw, lh = text_size(draw, dur_lbl, f_sub)
        if bx1 - bx0 > lw + 12 * S:
            if t["is_critical"] or not dark_bid:
                draw_centered_text(draw, (bx0 + bx1) / 2, rmid, dur_lbl, f_sub, (255, 255, 255))
            else:
                px0 = (bx0 + bx1) / 2 - lw / 2 - 5 * S
                py0 = rmid - lh / 2 - 2 * S
                px1 = (bx0 + bx1) / 2 + lw / 2 + 5 * S
                py1 = rmid + lh / 2 + 2 * S
                draw.rectangle([px0, py0, px1, py1], fill=(255, 255, 255))
                draw_centered_text(draw, (bx0 + bx1) / 2, rmid, dur_lbl, f_sub, th["text"])
        else:
            tx = bx1 + 8 * S
            if tx + lw > x_chart + cw_s - 6 * S:
                tx = max(x_chart + 4 * S, bx0 - lw - 8 * S)
            draw.rectangle([tx - 3 * S, rmid - lh / 2 - 2 * S, tx + lw + 3 * S, rmid + lh / 2 + 2 * S], fill=(255, 255, 255))
            draw_text_styled(draw, (tx, rmid - lh / 2), dur_lbl, f_sub, th["text"])

    draw.rectangle([x_table, y_head, x_chart + cw_s, y_body + body_h], outline=th["border"], width=2)

    # 底栏第 1 行：工期与计划开竣工日期
    y_info = y_body + body_h + 30 * S
    info_txt = (
        f"总工期：{total_days}{u}    计划开工日期：{computed['planned_start']}    "
        f"计划竣工日期：{computed['planned_end']}    工作项：{len(tasks)}项（关键工作{computed['critical_task_count']}项）"
    )
    draw_text_styled(draw, (x_table, y_info - 11 * S), info_txt, f_info, th["text"], bold=use_bold)

    # 底栏第 2 行：图例 + 跨季提示
    ly = y_body + body_h + 74 * S
    lx = x_table
    draw.rectangle([lx, ly - 10 * S, lx + 42 * S, ly + 10 * S], fill=th["crit_fill"], outline=th["crit"], width=2)
    draw_text_styled(draw, (lx + 50 * S, ly - 11 * S), "关键工作", font=f_cell, fill=th["text"])
    lx += 165 * S
    if dark_bid:
        draw_hatched_rect(draw, lx, ly - 10 * S, lx + 42 * S, ly + 10 * S, outline=th["normal"], hatch_color=(105, 105, 105), step=9 * S, width=2)
    else:
        draw.rectangle([lx, ly - 10 * S, lx + 42 * S, ly + 10 * S], fill=th["normal_fill"], outline=th["normal"], width=2)
    draw_text_styled(draw, (lx + 50 * S, ly - 11 * S), "非关键工作", font=f_cell, fill=th["text"])
    lx += 185 * S
    draw_dashed_line(draw, lx, ly, lx + 42 * S, ly, fill=th["wave"], width=2, dash=9 * S, gap=6 * S)
    draw_text_styled(draw, (lx + 50 * S, ly - 11 * S), "自由时差", font=f_cell, fill=th["text"])
    lx += 170 * S
    if computed.get("seasons"):
        s_txt = "跨季提示：" + "；".join(f"{s['label']}({s['start'][5:]}~{s['end'][5:]})" for s in computed["seasons"][:3])
        draw_text_styled(draw, (lx, ly - 10 * S), s_txt, font=f_sub, fill=th["subtext"])

    final_img = img.resize((W, H), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(out_path, dpi=(300, 300))


def _assign_lanes_aoa(computed: dict) -> tuple[dict[str, int], int]:
    tasks = computed["tasks"]
    by_id = {t["id"]: t for t in tasks}
    total_days = computed["total_duration"]
    main_crit = set(computed["main_critical_path"])

    lanes: dict[str, int] = {}
    lane_occ: dict[int, list[tuple[float, float]]] = defaultdict(list)

    for tid in computed["main_critical_path"]:
        t = by_id[tid]
        lanes[tid] = 0
        lane_occ[0].append((t["es"], t["ef"] + t["ff"]))

    non_main = [t for t in tasks if t["id"] not in main_crit]
    non_main.sort(key=lambda x: (x["es"], x["ef"]))

    min_pad = max(total_days * 0.05, 14.0)

    def can_fit(lane_idx: int, s: float, e: float) -> bool:
        for os0, oe0 in lane_occ[lane_idx]:
            if not (e <= os0 or s >= oe0):
                return False
        return True

    max_lane = 0
    for t in non_main:
        s_day = float(t["es"])
        end_t = float(t["ef"] + t["ff"])
        eff_end = max(end_t, s_day + min_pad)

        preferred = None
        for p in t["predecessors"]:
            if p in lanes and lanes[p] > 0:
                pt = by_id[p]
                if pt["ef"] + pt["ff"] == t["es"] and can_fit(lanes[p], s_day, eff_end):
                    preferred = lanes[p]
                    break
        if preferred is not None:
            chosen = preferred
        else:
            chosen = 1
            while not can_fit(chosen, s_day, eff_end):
                chosen += 1
        lanes[t["id"]] = chosen
        lane_occ[chosen].append((s_day, eff_end))
        if chosen > max_lane:
            max_lane = chosen

    return lanes, max_lane + 1


def render_time_scaled_aoa(computed: dict, out_path: Path, dark_bid: bool = False) -> None:
    """绘制符合 JGJ/T 121-2015 的双代号时标网络计划图（全宋体、大字号、舒适横版比例）。"""
    S = 2
    th = get_theme(dark_bid)
    tasks = computed["tasks"]
    total_days = computed["total_duration"]
    u = computed["duration_unit"]
    start_date = dt.date.fromisoformat(computed["planned_start"])
    use_bold = not dark_bid

    lanes, num_lanes = _assign_lanes_aoa(computed)

    # 0. 传递规约
    succ_full: dict[str, list[str]] = defaultdict(list)
    for t in tasks:
        for pid in t["predecessors"]:
            succ_full[pid].append(t["id"])

    def reachable_without(src: str, dst: str) -> bool:
        q = deque([v for v in succ_full.get(src, []) if v != dst])
        vis = set(q)
        while q:
            u_id = q.popleft()
            if u_id == dst:
                return True
            for v_id in succ_full.get(u_id, []):
                if v_id not in vis:
                    vis.add(v_id)
                    q.append(v_id)
        return False

    reduced_preds: dict[str, list[str]] = {}
    for t in tasks:
        tid = t["id"]
        reduced_preds[tid] = [pid for pid in t["predecessors"] if not reachable_without(pid, tid)]

    # 1. 圆圈节点与垂直虚箭线
    nodes: set[tuple[int, int]] = {(0, 0), (total_days, 0)}
    task_start_node: dict[str, tuple[int, int]] = {}
    task_end_node: dict[str, tuple[int, int]] = {}

    for t in tasks:
        tid = t["id"]
        ln = lanes[tid]
        es = t["es"]
        end_t = t["ef"] + t["ff"]
        s_node = (0, 0) if es == 0 else (es, ln)
        e_node = (total_days, 0) if end_t == total_days else (end_t, ln)
        task_start_node[tid] = s_node
        task_end_node[tid] = e_node
        nodes.add(s_node)
        nodes.add(e_node)

    raw_dummy_edges: list[tuple[tuple[int, int], tuple[int, int]]] = []
    extra_waves: list[tuple[int, int, int]] = []

    seen_dummy = set()
    for t in tasks:
        tid = t["id"]
        sn = task_start_node[tid]
        for pid in reduced_preds[tid]:
            en = task_end_node[pid]
            if en == sn:
                continue
            if en[0] == sn[0]:
                if (en, sn) not in seen_dummy:
                    seen_dummy.add((en, sn))
                    raw_dummy_edges.append((en, sn))
            elif en[0] < sn[0]:
                mid_node = (sn[0], en[1])
                nodes.add(mid_node)
                extra_waves.append((en[0], sn[0], en[1]))
                if mid_node != sn and (mid_node, sn) not in seen_dummy:
                    seen_dummy.add((mid_node, sn))
                    raw_dummy_edges.append((mid_node, sn))

    # 直接保留真实逻辑虚箭线（绝不穿过同列无关中间节点强行拆段，彻底杜绝制造虚假依赖或双向死循环！）
    dummy_edges: list[tuple[tuple[int, int], tuple[int, int]]] = list(raw_dummy_edges)

    # 2. 按全图 DAG 严格拓扑排序 + 时间升序赋予节点编号 1..N（数学保证每条实边和虚边严格 i < j）
    by_time: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for n in nodes:
        by_time[n[0]].append(n)

    node_num: dict[tuple[int, int], int] = {}
    cur_no = 1
    for t_val in sorted(by_time.keys()):
        col_nodes = sorted(by_time[t_val], key=lambda x: x[1])
        col_set = set(col_nodes)
        indeg = {n: 0 for n in col_nodes}
        adj = defaultdict(list)
        for u_n, v_n in dummy_edges:
            if u_n in col_set and v_n in col_set:
                adj[u_n].append(v_n)
                indeg[v_n] += 1
        ready = sorted([n for n in col_nodes if indeg[n] == 0], key=lambda x: x[1])
        ordered_col = []
        while ready:
            u_n = ready.pop(0)
            ordered_col.append(u_n)
            for v_n in adj[u_n]:
                indeg[v_n] -= 1
                if indeg[v_n] == 0:
                    ready.append(v_n)
                    ready.sort(key=lambda x: x[1])
        if len(ordered_col) != len(col_nodes):
            raise RuntimeError(f"第 {t_val} 日同列虚箭线检测到逻辑环路，请检查工序紧前关系。")
        for n in ordered_col:
            node_num[n] = cur_no
            cur_no += 1

    # 后置强校验：确保全图每一条实箭线与虚箭线均严格满足 i < j
    for u_n, v_n in dummy_edges:
        if node_num[u_n] >= node_num[v_n]:
            raise RuntimeError(f"虚箭线节点编号逆序异常：{node_num[u_n]} -> {node_num[v_n]}")
    for t in tasks:
        if node_num[task_start_node[t["id"]]] >= node_num[task_end_node[t["id"]]]:
            raise RuntimeError(f"工作 {t['id']} 节点编号逆序异常")

    # 3. 舒适横版画布 + 大宋体字号体系（标题 28px，工作名 20px，短工作 17px，工期/节点/标尺 18px）
    margin_l = 54
    margin_r = 54
    title_h = 74
    ruler_h = 78
    top_pad = 86   # 给泳道 0 上方大字两行/错层留足充裕空间
    bot_pad = 42
    footer_h = 114

    chart_w = 1690
    W = margin_l + chart_w + margin_r  # 1798px
    target_grid_h = max(760, min(940, num_lanes * 142))
    lane_h = max(136, min(190, int(target_grid_h / max(num_lanes, 1))))
    H = title_h + ruler_h + top_pad + num_lanes * lane_h + bot_pad + footer_h

    img = Image.new("RGB", (W * S, H * S), th["bg"])
    draw = ImageDraw.Draw(img)

    f_title = load_font(28 * S)
    f_task = load_font(20 * S)
    f_short = load_font(17 * S)
    f_sub = load_font(18 * S)
    f_tick = load_font(17 * S)
    f_node = load_font(18 * S)
    f_info = load_font(20 * S)

    # 一行主标题
    title_txt = f"{computed['project_name']}双代号时标网络计划图"
    draw_centered_text(draw, (W * S) / 2, (title_h * S) / 2, title_txt, f_title, th["text"], bold=use_bold)

    x0_c = margin_l * S
    cw_s = chart_w * S
    y_ruler = title_h * S
    y_grid_top = (title_h + ruler_h) * S
    y_grid_bot = (title_h + ruler_h + top_pad + num_lanes * lane_h + bot_pad) * S

    def day_x(day: float) -> float:
        return x0_c + (day / total_days) * cw_s

    def lane_y(ln: int) -> float:
        return (title_h + ruler_h + top_pad + ln * lane_h + lane_h * 0.48) * S

    # 顶部双重时间标尺
    y_mid_r = y_ruler + (ruler_h * S) // 2
    draw.rectangle([x0_c, y_ruler, x0_c + cw_s, y_grid_top], fill=th["header_bg"], outline=th["border"], width=2)
    draw.line([(x0_c, y_mid_r), (x0_c + cw_s, y_mid_r)], fill=th["border"], width=2)

    for ds, de, mlabel in month_ticks(start_date, total_days):
        mx0, mx1 = day_x(ds), day_x(de)
        draw.line([(mx0, y_ruler), (mx0, y_mid_r)], fill=th["border"], width=1)
        if mx1 - mx0 >= 66 * S:
            draw_centered_text(draw, (mx0 + mx1) / 2, (y_ruler + y_mid_r) / 2, mlabel, f_tick, th["text"])
        elif mx1 - mx0 >= 38 * S:
            draw_centered_text(draw, (mx0 + mx1) / 2, (y_ruler + y_mid_r) / 2, mlabel[5:], f_tick, th["text"])

    step = choose_day_step(total_days)
    for d in range(0, total_days + 1, step):
        gx = day_x(d)
        draw.line([(gx, y_grid_top), (gx, y_grid_bot)], fill=th["grid"], width=1)
        draw.line([(gx, y_mid_r), (gx, y_grid_top)], fill=th["border"], width=1)
        if d < total_days - step * 0.35 or d == total_days:
            ox = 10 * S if d == 0 else (-14 * S if d == total_days else 0)
            draw_centered_text(draw, gx + ox, (y_mid_r + y_grid_top) / 2, f"{d}", f_tick, th["subtext"])
    if total_days % step != 0:
        gx = day_x(total_days)
        draw_centered_text(draw, gx - 16 * S, (y_mid_r + y_grid_top) / 2, f"{total_days}", f_tick, th["subtext"])

    draw.rectangle([x0_c, y_grid_top, x0_c + cw_s, y_grid_bot], outline=th["border"], width=2)

    node_r = 19 * S

    # 4. 延迟波浪线
    for t_from, t_to, ln in extra_waves:
        wx0 = day_x(t_from) + node_r
        wx1 = day_x(t_to) - node_r
        wy = lane_y(ln)
        if wx1 > wx0:
            draw_wavy_line(draw, wx0, wx1, wy, fill=th["wave"], width=2 * S, amp=5.0 * S, period=16 * S)

    # 5. 垂直虚箭线（同列存在跨越中间无关节点或区间重叠的虚箭线自动微小横向错位绕行，不叠画也不误穿中间节点）
    col_lane_set: dict[int, set[int]] = defaultdict(set)
    for n_t, n_ln in nodes:
        col_lane_set[n_t].add(n_ln)
    col_drawn_spans: dict[int, list[tuple[int, int, int]]] = defaultdict(list)  # (lo, hi, offset_slot)

    for u_n, v_n in dummy_edges:
        t_col = u_n[0]
        l_u, l_v = u_n[1], v_n[1]
        lo, hi = min(l_u, l_v), max(l_u, l_v)
        crosses_mid = any(lo < ml < hi for ml in col_lane_set[t_col])
        overlaps = [slot for slo, shi, slot in col_drawn_spans[t_col] if not (hi <= slo or lo >= shi)]
        if not crosses_mid and 0 not in overlaps:
            slot = 0
        else:
            slot = 1
            while slot in overlaps:
                slot = -slot if slot > 0 else (-slot + 1)
        col_drawn_spans[t_col].append((lo, hi, slot))

        vx = day_x(t_col)
        uy = lane_y(l_u)
        vy = lane_y(l_v)
        if slot == 0:
            if vy > uy:
                draw_dashed_line(draw, vx, uy + node_r, vx, vy - node_r - 9 * S, fill=th["dummy"], width=2 * S, dash=10 * S, gap=7 * S)
                draw_arrow_head(draw, vx, vy - node_r, "down", th["dummy"], size=11 * S)
            elif vy < uy:
                draw_dashed_line(draw, vx, uy - node_r, vx, vy + node_r + 9 * S, fill=th["dummy"], width=2 * S, dash=10 * S, gap=7 * S)
                draw_arrow_head(draw, vx, vy + node_r, "up", th["dummy"], size=11 * S)
        else:
            dx = (1 if slot > 0 else -1) * (node_r + (abs(slot) * 10) * S)
            x_side = vx + dx
            sx_edge = vx + (node_r if dx > 0 else -node_r)
            draw_dashed_line(draw, sx_edge, uy, x_side, uy, fill=th["dummy"], width=2 * S, dash=8 * S, gap=5 * S)
            draw_dashed_line(draw, x_side, uy, x_side, vy, fill=th["dummy"], width=2 * S, dash=10 * S, gap=7 * S)
            ex_edge = vx + (node_r if dx > 0 else -node_r)
            if dx > 0:
                draw_dashed_line(draw, x_side, vy, ex_edge + 9 * S, vy, fill=th["dummy"], width=2 * S, dash=8 * S, gap=5 * S)
                draw.polygon([(ex_edge, vy), (ex_edge + 10 * S, vy - 5 * S), (ex_edge + 10 * S, vy + 5 * S)], fill=th["dummy"])
            else:
                draw_dashed_line(draw, x_side, vy, ex_edge - 9 * S, vy, fill=th["dummy"], width=2 * S, dash=8 * S, gap=5 * S)
                draw_arrow_head(draw, ex_edge, vy, "right", th["dummy"], size=10 * S)

    # 6. 全部工作（实箭线 + 波浪线 + 大宋体名称 + 工期）
    short_stagger_counter: dict[int, int] = defaultdict(int)
    tasks_sorted = sorted(tasks, key=lambda x: (lanes[x["id"]], x["es"]))

    for t in tasks_sorted:
        tid = t["id"]
        ln = lanes[tid]
        y = lane_y(ln)
        es = t["es"]
        ef = t["ef"]
        ff = t["ff"]
        end_t = ef + ff
        is_crit = t["is_critical"]

        sx = day_x(es)
        fx = day_x(ef)
        ex = day_x(end_t)

        line_color = th["crit"] if is_crit else th["normal"]
        line_w = (3 * S) if is_crit else (2 * S)

        if es == 0 and ln > 0:
            draw.line([(sx, lane_y(0) + node_r), (sx, y)], fill=line_color, width=line_w)
            seg_x0 = sx
        else:
            seg_x0 = sx + node_r

        if end_t == total_days and ln > 0:
            seg_x_end = ex
            need_up_join = True
        else:
            seg_x_end = ex - node_r
            need_up_join = False

        solid_x1 = fx if ff > 0 else seg_x_end

        if is_crit:
            off = 2.6 * S
            x_end_line = solid_x1 - (9 * S if ff == 0 and not need_up_join else 0)
            if x_end_line > seg_x0:
                draw.line([(seg_x0, y - off), (x_end_line, y - off)], fill=line_color, width=max(2, int(2.0 * S)))
                draw.line([(seg_x0, y + off), (x_end_line, y + off)], fill=line_color, width=max(2, int(2.0 * S)))
        else:
            x_end_line = solid_x1 - (9 * S if ff == 0 and not need_up_join else 0)
            if x_end_line > seg_x0:
                draw.line([(seg_x0, y), (x_end_line, y)], fill=line_color, width=line_w)

        if ff == 0:
            if need_up_join:
                draw.line([(ex, y), (ex, lane_y(0) + node_r + 9 * S)], fill=line_color, width=line_w)
                draw_arrow_head(draw, ex, lane_y(0) + node_r, "up", line_color, size=11 * S)
            else:
                draw_arrow_head(draw, seg_x_end, y, "right", line_color, size=11 * S)
        else:
            draw.line([(fx, y - 6 * S), (fx, y + 6 * S)], fill=line_color, width=max(2, S))
            wave_end = seg_x_end if need_up_join else (seg_x_end - 9 * S)
            if wave_end > fx + 3 * S:
                draw_wavy_line(draw, fx, wave_end, y, fill=th["wave"], width=2 * S, amp=5.2 * S, period=16 * S)
            if need_up_join:
                draw.line([(ex, y), (ex, lane_y(0) + node_r + 9 * S)], fill=th["wave"], width=2 * S)
                draw_arrow_head(draw, ex, lane_y(0) + node_r, "up", th["wave"], size=11 * S)
            else:
                draw_arrow_head(draw, seg_x_end, y, "right", th["wave"], size=11 * S)

        # 大字号工作名称（上方）与工期（下方）：短工作自动 2 行均衡换行 + 阶梯错层 + 引导细线防碰边
        solid_span = max(1.0, fx - seg_x0)
        total_span = max(1.0, seg_x_end - seg_x0)
        label_cx = (seg_x0 + fx) / 2
        t_bold = use_bold and is_crit
        t_fill = th["crit"] if is_crit else th["text"]

        if solid_span < 92 * S:
            font_lbl = f_short
            avail_w = max(int(solid_span + 18 * S), 56 * S)
            lbl_lines = wrap_text(draw, t["name"], font_lbl, avail_w, max_lines=2)
            stag = short_stagger_counter[ln] % 2
            short_stagger_counter[ln] += 1
            extra_lift = (34 * S) if stag == 1 else 0
            # 右边界保护：防最右侧短工作贴出图框
            max_lw = max(text_size(draw, l, font_lbl)[0] for l in lbl_lines)
            if label_cx + max_lw / 2 > x0_c + cw_s - 4 * S:
                label_cx = x0_c + cw_s - 4 * S - max_lw / 2
            if label_cx - max_lw / 2 < x0_c + 4 * S:
                label_cx = x0_c + 4 * S + max_lw / 2
            if extra_lift > 0:
                # 细引导线帮助一眼对应箭线
                draw.line([((seg_x0 + fx) / 2, y - 8 * S), (label_cx, y - 24 * S - extra_lift + 12 * S)], fill=th["grid"], width=max(1, S))
            if len(lbl_lines) == 1:
                draw_centered_text(draw, label_cx, y - 28 * S - extra_lift, lbl_lines[0], font_lbl, t_fill, bold=t_bold)
            else:
                draw_centered_text(draw, label_cx, y - 46 * S - extra_lift, lbl_lines[0], font_lbl, t_fill, bold=t_bold)
                draw_centered_text(draw, label_cx, y - 25 * S - extra_lift, lbl_lines[1], font_lbl, t_fill, bold=t_bold)
        else:
            short_stagger_counter[ln] = 0
            font_lbl = f_task
            avail_w = max(int(solid_span - 8 * S), 84 * S)
            if solid_span < 150 * S and total_span > solid_span + 60 * S:
                avail_w = max(avail_w, int(min(total_span - 12 * S, 220 * S)))
                label_cx = seg_x0 + avail_w / 2 + 4 * S
            lbl_lines = wrap_text(draw, t["name"], font_lbl, avail_w, max_lines=2)
            if len(lbl_lines) == 1:
                draw_centered_text(draw, label_cx, y - 28 * S, lbl_lines[0], font_lbl, t_fill, bold=t_bold)
            else:
                draw_centered_text(draw, label_cx, y - 50 * S, lbl_lines[0], font_lbl, t_fill, bold=t_bold)
                draw_centered_text(draw, label_cx, y - 25 * S, lbl_lines[1], font_lbl, t_fill, bold=t_bold)

        # 工期与自由时差（下方大字，白底轻量垫片防跨列虚线穿过数字）
        dur_full = f"{t['duration']}{u}"
        dw_full, dh = text_size(draw, dur_full, f_sub)
        dur_text = dur_full if solid_span >= dw_full + 10 * S else f"{t['duration']}"
        dw, _ = text_size(draw, dur_text, f_sub)
        dcx = (seg_x0 + fx) / 2
        dcy = y + 25 * S
        draw.rectangle([dcx - dw / 2 - 3 * S, dcy - dh / 2 - 1 * S, dcx + dw / 2 + 3 * S, dcy + dh / 2 + 1 * S], fill=th["bg"])
        draw_centered_text(draw, dcx, dcy, dur_text, f_sub, th["crit"] if is_crit else th["subtext"])

        if ff > 0 and (seg_x_end - fx) >= 72 * S:
            ff_txt = f"FF={ff}"
            fw, fh = text_size(draw, ff_txt, f_sub)
            fcx = (fx + seg_x_end) / 2
            draw.rectangle([fcx - fw / 2 - 3 * S, dcy - fh / 2 - 1 * S, fcx + fw / 2 + 3 * S, dcy + fh / 2 + 1 * S], fill=th["bg"])
            draw_centered_text(draw, fcx, dcy, ff_txt, f_sub, th["wave"])

    # 7. 圆圈节点（压在箭线之上）
    crit_nodes = set()
    for tid in computed["main_critical_path"]:
        crit_nodes.add(task_start_node[tid])
        crit_nodes.add(task_end_node[tid])

    for n, num in node_num.items():
        nx = day_x(n[0])
        ny = lane_y(n[1])
        is_c = n in crit_nodes
        outline = th["crit"] if is_c else th["normal"]
        draw.ellipse([nx - node_r, ny - node_r, nx + node_r, ny + node_r], fill=th["node_bg"], outline=outline, width=(3 * S if is_c else 2 * S))
        if is_c and dark_bid:
            r2 = node_r - 3.5 * S
            draw.ellipse([nx - r2, ny - r2, nx + r2, ny + r2], outline=outline, width=max(1, S))
        draw_centered_text(draw, nx, ny, str(num), f_node, outline, bold=use_bold and is_c)

    # 8. 底栏第 1 行：总工期与计划开竣工日期
    y_info = y_grid_bot + 30 * S
    info_txt = (
        f"总工期：{total_days}{u}    计划开工日期：{computed['planned_start']}    "
        f"计划竣工日期：{computed['planned_end']}"
    )
    draw_text_styled(draw, (x0_c, y_info - 11 * S), info_txt, f_info, th["text"], bold=use_bold)

    # 底栏第 2 行：大宋体简洁图例
    ly = y_grid_bot + 76 * S
    lx = x0_c
    off = 2.6 * S
    draw.line([(lx, ly - off), (lx + 46 * S, ly - off)], fill=th["crit"], width=max(2, int(2.0 * S)))
    draw.line([(lx, ly + off), (lx + 46 * S, ly + off)], fill=th["crit"], width=max(2, int(2.0 * S)))
    draw_arrow_head(draw, lx + 54 * S, ly, "right", th["crit"], size=11 * S)
    draw_text_styled(draw, (lx + 62 * S, ly - 11 * S), "关键线路工作", font=f_task, fill=th["text"])
    lx += 220 * S

    draw.line([(lx, ly), (lx + 46 * S, ly)], fill=th["normal"], width=2 * S)
    draw_arrow_head(draw, lx + 54 * S, ly, "right", th["normal"], size=11 * S)
    draw_text_styled(draw, (lx + 62 * S, ly - 11 * S), "非关键工作", font=f_task, fill=th["text"])
    lx += 200 * S

    draw_wavy_line(draw, lx, lx + 54 * S, ly, fill=th["wave"], width=2 * S, amp=5.0 * S, period=16 * S)
    draw_text_styled(draw, (lx + 62 * S, ly - 11 * S), "自由时差(波浪线)", font=f_task, fill=th["text"])
    lx += 265 * S

    draw_dashed_line(draw, lx, ly, lx + 46 * S, ly, fill=th["dummy"], width=2 * S, dash=9 * S, gap=6 * S)
    draw_arrow_head(draw, lx + 54 * S, ly, "right", th["dummy"], size=11 * S)
    draw_text_styled(draw, (lx + 62 * S, ly - 11 * S), "逻辑虚箭线", font=f_task, fill=th["text"])
    lx += 200 * S

    nr = 15 * S
    draw.ellipse([lx, ly - nr, lx + 2 * nr, ly + nr], fill=th["node_bg"], outline=th["crit"], width=2 * S)
    draw_centered_text(draw, lx + nr, ly, "1", f_sub, th["crit"])
    draw_text_styled(draw, (lx + 2 * nr + 10 * S, ly - 11 * S), "节点编号", font=f_task, fill=th["text"])

    final_img = img.resize((W, H), Image.Resampling.LANCZOS)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(out_path, dpi=(300, 300))


def main() -> int:
    global CUSTOM_FONT_PATH
    configure_stdio()
    ap = argparse.ArgumentParser(description="渲染工程进度计划横道图与双代号时标网络计划图（PNG）")
    ap.add_argument("--computed", required=True, help="schedule_engine.py 生成的 computed_schedule.json")
    ap.add_argument("--out-dir", required=True, help="输出 PNG 目录")
    ap.add_argument("--dark-bid", action="store_true", help="按暗标纯黑白规范渲染（无彩色、无身份信息）")
    ap.add_argument("--font", default=None, help="可选：显式指定中文字体路径（推荐宋体 .ttc/.ttf）")
    ap.add_argument("--allow-errors", action="store_true", help="允许对上游存在 errors 的模型强制渲染（默认拒绝）")
    ap.add_argument("--prefix", default="", help="输出文件名前缀（默认空）")
    args = ap.parse_args()

    CUSTOM_FONT_PATH = args.font
    computed = json.loads(Path(args.computed).read_text(encoding="utf-8-sig"))
    if computed.get("errors") and not args.allow_errors:
        print(f"上游进度模型校验未通过，已拒绝出图（请先修复 errors 或显式加 --allow-errors）：{computed['errors']}", file=sys.stderr)
        return 1
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    prefix = f"{args.prefix}-" if args.prefix else ""
    mode_tag = "暗标黑白" if args.dark_bid else "明标彩色"
    gantt_path = out_dir / f"{prefix}施工进度计划横道图（{mode_tag}）.png"
    aoa_path = out_dir / f"{prefix}双代号时标网络计划图（{mode_tag}）.png"

    render_gantt(computed, gantt_path, dark_bid=args.dark_bid)
    render_time_scaled_aoa(computed, aoa_path, dark_bid=args.dark_bid)

    print(f"→ {gantt_path}")
    print(f"→ {aoa_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
