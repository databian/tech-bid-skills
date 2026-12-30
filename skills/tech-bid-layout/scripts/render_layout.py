#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""工程施工总平面布置图高清工程图渲染器（纯 Pillow，300 DPI PNG 输出）：
- 支持三阶段同步渲染：基础阶段、主体阶段、装饰阶段（及市政/农田等自定义阶段）；
- 支持「无原图自绘」与「基于招标/设计总平图底图叠绘（--base-image，支持通过 base_mask_rects 遮盖原图签章与暗标线稿灰度化）」；
- 严格包含全部房建核心要素：大门（含洗车池/门卫）、场内道路（含宽标注与行车箭头）、规范指北针（支持 north_angle_deg 任意角度旋转）、
  封闭围挡、大型施工机械（塔吊+精确比例回转半径圈、施工电梯、汽车吊、混凝土泵车）、三区临建、规范比例尺与右侧独立图例栏；
- 全图统一宋体（SimSun，跨平台支持 --font 指定中文字体），大字号清晰易读，舒适横版比例（约 1.52:1）；
- 支持 --dark-bid 纯黑白模式（0 彩色像素、全常规宋体、零公司/人名信息）。

用法：
    python render_layout.py --validated layout_validated.json --out-dir ./04_plans [--dark-bid] [--base-image 底图.png] [--font 字体路径] [--prefix 项目简称]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def find_songti_path(explicit_font: str | None = None) -> str:
    if explicit_font:
        p = Path(explicit_font)
        if not p.is_file():
            raise FileNotFoundError(f"指定的中文字体文件不存在：{explicit_font}")
        return str(p)
    candidates = [
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\simsunb.ttf",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/System/Library/Fonts/STSong.ttf",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/noto-cjk/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/arphic/uming.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        r"C:\Windows\Fonts\msyh.ttc",
    ]
    for p in candidates:
        if Path(p).is_file():
            return p
    raise RuntimeError(
        "未在系统中找到可用的中文字体（如 SimSun / Songti / NotoSerifCJK / WQY）。"
        "请安装中文字体（如 Ubuntu/Debian 执行 `sudo apt install fonts-noto-cjk`），"
        "或通过 `--font /path/to/songti.ttf` 显式指定字体文件。"
    )


def load_font(size: int, font_path: str | None = None) -> ImageFont.FreeTypeFont:
    fp = find_songti_path(font_path)
    return ImageFont.truetype(fp, size)


def text_size(draw: ImageDraw.ImageDraw, text: str, font) -> tuple[int, int]:
    bbox = draw.textbbox((0, 0), text, font=font)
    return bbox[2] - bbox[0], bbox[3] - bbox[1]


def draw_text_styled(draw: ImageDraw.ImageDraw, pos: tuple[float, float], text: str, font, fill, bold: bool = False) -> None:
    if bold:
        draw.text(pos, text, font=font, fill=fill, stroke_width=1, stroke_fill=fill)
    else:
        draw.text(pos, text, font=font, fill=fill)


def draw_centered_text(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str, font, fill, bold: bool = False) -> None:
    w, h = text_size(draw, text, font)
    draw_text_styled(draw, (cx - w / 2, cy - h / 2), text, font, fill, bold=bold)


def draw_label_pill(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str, font, fill, bg, border=None, pad_x: int = 6, pad_y: int = 3, bold: bool = False) -> None:
    w, h = text_size(draw, text, font)
    x0, y0 = cx - w / 2 - pad_x, cy - h / 2 - pad_y
    x1, y1 = cx + w / 2 + pad_x, cy + h / 2 + pad_y
    draw.rectangle([x0, y0, x1, y1], fill=bg, outline=border, width=1 if border else 0)
    draw_text_styled(draw, (cx - w / 2, cy - h / 2), text, font, fill, bold=bold)


def draw_dashed_line(draw: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float, fill, width: int = 2, dash: int = 12, gap: int = 8) -> None:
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


def draw_dashed_rect(draw: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float, fill, width: int = 3, dash: int = 14, gap: int = 8) -> None:
    draw_dashed_line(draw, x0, y0, x1, y0, fill, width, dash, gap)
    draw_dashed_line(draw, x1, y0, x1, y1, fill, width, dash, gap)
    draw_dashed_line(draw, x1, y1, x0, y1, fill, width, dash, gap)
    draw_dashed_line(draw, x0, y1, x0, y0, fill, width, dash, gap)


def draw_dashed_circle(draw: ImageDraw.ImageDraw, cx: float, cy: float, r: float, fill, width: int = 2, segments: int = 72) -> None:
    for i in range(0, segments, 2):
        a0 = 2 * math.pi * i / segments
        a1 = 2 * math.pi * (i + 1.1) / segments
        pts = [
            (cx + r * math.cos(a0 + (a1 - a0) * k / 4), cy + r * math.sin(a0 + (a1 - a0) * k / 4))
            for k in range(5)
        ]
        draw.line(pts, fill=fill, width=width)


def draw_hatched_rect(draw: ImageDraw.ImageDraw, x0: int, y0: int, x1: int, y1: int, fill_bg, outline, hatch_color, step: int = 14, width: int = 2, reverse: bool = False) -> None:
    draw.rectangle([x0, y0, x1, y1], fill=fill_bg, outline=outline, width=width)
    h = y1 - y0
    if not reverse:
        for x in range(x0 - h, x1 + h, step):
            p0 = (max(x0, x), y1 - max(0, x0 - x))
            p1 = (min(x1, x + h), y0 + max(0, x + h - x1))
            if p0[0] <= p1[0] and p0[1] >= p1[1]:
                draw.line([p0, p1], fill=hatch_color, width=1)
    else:
        for x in range(x0 - h, x1 + h, step):
            p0 = (max(x0, x), y0 + max(0, x0 - x))
            p1 = (min(x1, x + h), y1 - max(0, x + h - x1))
            if p0[0] <= p1[0] and p0[1] <= p1[1]:
                draw.line([p0, p1], fill=hatch_color, width=1)


def get_theme(dark_bid: bool) -> dict:
    if dark_bid:
        return {
            "bg": (255, 255, 255),
            "site_bg": (252, 252, 252),
            "text": (0, 0, 0),
            "subtext": (35, 35, 35),
            "border": (0, 0, 0),
            "fence": (0, 0, 0),
            "road_fill": (232, 232, 232),
            "road_edge": (40, 40, 40),
            "road_center": (110, 110, 110),
            "ext_road": (240, 240, 240),
            "bldg_fill": (222, 222, 222),
            "bldg_edge": (0, 0, 0),
            "bldg_hatch": (150, 150, 150),
            "pit_edge": (0, 0, 0),
            "pit_bg": (245, 245, 245),
            "zone_colors": {
                "办公区": ((248, 248, 248), (0, 0, 0), (140, 140, 140)),
                "生活区": ((242, 242, 242), (0, 0, 0), (160, 160, 160)),
                "生产区": ((255, 255, 255), (0, 0, 0), (120, 120, 120)),
                "材料堆场": ((250, 250, 250), (0, 0, 0), (130, 130, 130)),
                "水电消防": ((235, 235, 235), (0, 0, 0), (90, 90, 90)),
                "环保设施": ((240, 240, 240), (0, 0, 0), (110, 110, 110)),
            },
            "gate": (0, 0, 0),
            "crane": (0, 0, 0),
            "crane_rad": (55, 55, 55),
            "hoist": (0, 0, 0),
            "pump": (0, 0, 0),
            "mobile_crane": (0, 0, 0),
            "legend_bg": (250, 250, 250),
            "dark_bid": True,
        }
    return {
        "bg": (255, 255, 255),
        "site_bg": (248, 251, 246),
        "text": (22, 32, 46),
        "subtext": (72, 86, 102),
        "border": (45, 65, 92),
        "fence": (183, 28, 28),
        "road_fill": (224, 228, 232),
        "road_edge": (92, 102, 114),
        "road_center": (140, 150, 162),
        "ext_road": (234, 237, 240),
        "bldg_fill": (214, 228, 245),
        "bldg_edge": (24, 74, 138),
        "bldg_hatch": (162, 190, 224),
        "pit_edge": (166, 94, 46),
        "pit_bg": (252, 243, 232),
        "zone_colors": {
            "办公区": ((227, 242, 253), (21, 101, 192), (144, 202, 249)),
            "生活区": ((232, 245, 233), (46, 125, 50), (165, 214, 167)),
            "生产区": ((255, 243, 224), (230, 81, 0), (255, 204, 128)),
            "材料堆场": ((255, 249, 196), (175, 130, 0), (238, 218, 120)),
            "水电消防": ((255, 235, 238), (198, 40, 40), (239, 154, 154)),
            "环保设施": ((224, 242, 241), (0, 105, 92), (128, 203, 196)),
        },
        "gate": (198, 40, 40),
        "crane": (198, 40, 40),
        "crane_rad": (211, 47, 47),
        "hoist": (106, 27, 154),
        "pump": (0, 105, 92),
        "mobile_crane": (216, 67, 21),
        "legend_bg": (248, 250, 253),
        "dark_bid": False,
    }


def draw_north_arrow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    th: dict,
    font,
    S: int,
    angle_deg: float = 0.0,
) -> None:
    """绘制标准建筑总图指北针，支持 north_angle_deg 顺时针偏转角度。"""
    draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(255, 255, 255), outline=th["border"], width=2 * S)
    rad = math.radians(float(angle_deg or 0.0))
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    def rot(dx: float, dy: float) -> tuple[float, float]:
        return (cx + dx * cos_a - dy * sin_a, cy + dx * sin_a + dy * cos_a)

    tip = rot(0.0, -radius * 0.85)
    bot = rot(0.0, radius * 0.72)
    left = rot(-radius * 0.34, radius * 0.42)
    right = rot(radius * 0.34, radius * 0.42)
    mid = rot(0.0, radius * 0.12)
    # 左半实心，右半空心
    draw.polygon([tip, left, mid], fill=th["text"], outline=th["text"])
    draw.polygon([tip, right, mid], fill=(255, 255, 255), outline=th["text"])
    draw.line([mid, bot], fill=th["text"], width=max(2, S))
    n_pos = rot(0.0, -(radius + 16 * S))
    draw_centered_text(draw, n_pos[0], n_pos[1], "N", font, th["text"], bold=not th["dark_bid"])


def draw_scale_bar(draw: ImageDraw.ImageDraw, x0: float, y0: float, px_per_m: float, th: dict, font, S: int) -> None:
    """按真实比例尺绘制米制标尺（如 0 - 10 - 20m 或 0 - 20 - 40m）。"""
    # 选择最接近 160~260 逻辑像素的整十米段
    target_px = 190 * S
    unit_m = 10
    for cand in (5, 10, 20, 25, 50, 100):
        if cand * 2 * px_per_m >= target_px * 0.7:
            unit_m = cand
            break
    seg_px = unit_m * px_per_m
    h = 10 * S
    draw.rectangle([x0, y0, x0 + seg_px, y0 + h], fill=th["text"], outline=th["text"], width=max(1, S))
    draw.rectangle([x0 + seg_px, y0, x0 + 2 * seg_px, y0 + h], fill=(255, 255, 255), outline=th["text"], width=max(1, S))
    draw_centered_text(draw, x0, y0 - 14 * S, "0", font, th["text"])
    draw_centered_text(draw, x0 + seg_px, y0 - 14 * S, f"{unit_m}", font, th["text"])
    draw_centered_text(draw, x0 + 2 * seg_px, y0 - 14 * S, f"{unit_m * 2}m", font, th["text"])


def paste_base_image(canvas: Image.Image, base_path: Path, box: tuple[int, int, int, int], dark_bid: bool, mask_rects: list[list[float]] | None = None) -> None:
    """将已有招标/设计总平图等比贴入场地红线区域内，并按暗标/明标自动柔化与遮盖签章。"""
    bx0, by0, bx1, by1 = box
    bw, bh = bx1 - bx0, by1 - by0
    if base_path.suffix.lower() == ".pdf":
        try:
            import fitz  # pymupdf
            doc = fitz.open(str(base_path))
            pix = doc[0].get_pixmap(dpi=200)
            src = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            doc.close()
        except Exception as e:
            raise RuntimeError(f"无法将 PDF 底图转为图像（需安装 pymupdf）：{e}") from e
    else:
        src = Image.open(base_path).convert("RGB")

    # 遮盖原图签章/公司名区域（归一化坐标 [x0, y0, x1, y1]）
    if mask_rects:
        md = ImageDraw.Draw(src)
        sw, sh = src.size
        for r in mask_rects:
            md.rectangle([r[0] * sw, r[1] * sh, r[2] * sw, r[3] * sh], fill=(255, 255, 255))

    if dark_bid:
        src = ImageOps.grayscale(src)
        src = ImageEnhance.Contrast(src).enhance(1.15)
        # 淡化底图，突出上方叠加的施工布置主线
        white = Image.new("L", src.size, 255)
        src = Image.blend(src, white, 0.38).convert("RGB")
    else:
        white = Image.new("RGB", src.size, (255, 255, 255))
        src = Image.blend(src, white, 0.25)

    fitted = src.resize((bw, bh), Image.Resampling.LANCZOS)
    canvas.paste(fitted, (bx0, by0))


def render_stage(
    validated: dict,
    stage_key: str,
    out_path: Path,
    dark_bid: bool = False,
    base_image: Path | None = None,
    clean_canvas_only: bool = False,
    font_path: str | None = None,
) -> dict:
    """渲染单阶段施工总平面布置图；clean_canvas_only=True 时仅导出纯净场地图区供彩平图 AI 图生图。"""
    S = 2
    th = get_theme(dark_bid)
    model = validated["model"]
    stage = model["stages"][stage_key]
    stage_name = str(stage.get("name") or stage_key)
    use_bold = not dark_bid
    north_angle_deg = float(validated.get("site", {}).get("north_angle_deg", 0.0) or 0.0)

    sw_m = float(validated["site"]["width_m"])
    sh_m = float(validated["site"]["height_m"])

    # 舒适横版尺寸（1920 × 1260，长宽比 1.52:1）
    W = 1920
    H = 1260
    margin_x = 42
    title_h = 76
    footer_h = 84
    legend_w = 340
    gap_map_leg = 26

    map_x0 = margin_x
    map_y0 = title_h
    map_w = W - margin_x * 2 - legend_w - gap_map_leg  # 1470
    map_h = H - title_h - footer_h                     # 1100

    # 在 map 区域内留四周外边距画周边市政道路与标注
    pad_l, pad_t, pad_r, pad_b = 76, 62, 86, 80
    avail_w = map_w - pad_l - pad_r
    avail_h = map_h - pad_t - pad_b
    px_per_m_1x = min(avail_w / sw_m, avail_h / sh_m)
    site_w_px = sw_m * px_per_m_1x
    site_h_px = sh_m * px_per_m_1x
    sx0_1x = map_x0 + pad_l + (avail_w - site_w_px) / 2
    sy0_1x = map_y0 + pad_t + (avail_h - site_h_px) / 2

    img = Image.new("RGB", (W * S, H * S), th["bg"])
    draw = ImageDraw.Draw(img)

    resolved_font = find_songti_path(font_path)
    f_title = load_font(28 * S, resolved_font)
    f_h2 = load_font(22 * S, resolved_font)
    f_bldg = load_font(22 * S, resolved_font)
    f_lbl = load_font(20 * S, resolved_font)
    f_zone = load_font(19 * S, resolved_font)
    f_small = load_font(18 * S, resolved_font)
    f_info = load_font(20 * S, resolved_font)
    f_micro = load_font(13 * S, resolved_font)
    f_pump = load_font(14 * S, resolved_font)

    px_per_m = px_per_m_1x * S
    sx0 = sx0_1x * S
    sy0 = sy0_1x * S
    sx1 = sx0 + site_w_px * S
    sy1 = sy0 + site_h_px * S

    def mx(x_m: float) -> float:
        return sx0 + x_m * px_per_m

    def my(y_m: float) -> float:
        return sy0 + y_m * px_per_m

    # 顶部一行主标题
    title_txt = f"{validated['project_name']}{stage_name}施工总平面布置图"
    draw_centered_text(draw, (W * S) / 2, (title_h * S) / 2, title_txt, f_title, th["text"], bold=use_bold)

    # 主图区外框
    draw.rectangle([map_x0 * S, map_y0 * S, (map_x0 + map_w) * S, (map_y0 + map_h) * S], fill=th["bg"], outline=th["border"], width=2 * S)

    def draw_vertical_text(cx: float, cy: float, text: str, font, fill, bg) -> None:
        chars = list(text)
        ch_h = text_size(draw, "国", font)[1] + 2 * S
        total_h = ch_h * len(chars)
        ch_w = max(text_size(draw, c, font)[0] for c in chars)
        y_start = cy - total_h / 2
        draw.rectangle([cx - ch_w / 2 - 4 * S, y_start - 4 * S, cx + ch_w / 2 + 4 * S, y_start + total_h + 4 * S], fill=bg)
        for idx_c, ch in enumerate(chars):
            draw_centered_text(draw, cx, y_start + idx_c * ch_h + ch_h / 2, ch, font, fill)

    # 周边市政道路（东/西侧采用竖排文字并避开大门位置，绝不压边框）
    for ext in model.get("external_roads") or []:
        side = ext.get("side", "south")
        rlabel = ext.get("label", "市政道路")
        if side == "south":
            ry0, ry1 = sy1 + 14 * S, (map_y0 + map_h - 8) * S
            draw.rectangle([map_x0 * S + 4 * S, ry0, (map_x0 + map_w) * S - 4 * S, ry1], fill=th["ext_road"], outline=th["road_edge"], width=max(1, S))
            draw_dashed_line(draw, map_x0 * S + 20 * S, (ry0 + ry1) / 2, (map_x0 + map_w) * S - 20 * S, (ry0 + ry1) / 2, th["road_center"], width=max(2, S), dash=16 * S, gap=12 * S)
            draw_label_pill(draw, (sx0 + sx1) / 2, (ry0 + ry1) / 2, rlabel, f_small, th["text"], th["ext_road"])
        elif side == "east":
            rx0, rx1 = sx1 + 14 * S, (map_x0 + map_w - 8) * S
            draw.rectangle([rx0, map_y0 * S + 4 * S, rx1, (map_y0 + map_h) * S - 4 * S], fill=th["ext_road"], outline=th["road_edge"], width=max(1, S))
            draw_dashed_line(draw, (rx0 + rx1) / 2, map_y0 * S + 20 * S, (rx0 + rx1) / 2, (map_y0 + map_h) * S - 20 * S, th["road_center"], width=max(2, S), dash=16 * S, gap=12 * S)
            draw_vertical_text((rx0 + rx1) / 2, sy0 + (sy1 - sy0) * 0.25, rlabel, f_small, th["text"], th["ext_road"])
        elif side == "north":
            ry0, ry1 = map_y0 * S + 8 * S, sy0 - 14 * S
            draw.rectangle([map_x0 * S + 4 * S, ry0, (map_x0 + map_w) * S - 4 * S, ry1], fill=th["ext_road"], outline=th["road_edge"], width=max(1, S))
            draw_label_pill(draw, (sx0 + sx1) / 2, (ry0 + ry1) / 2, rlabel, f_small, th["text"], th["ext_road"])
        elif side == "west":
            rx0, rx1 = map_x0 * S + 8 * S, sx0 - 14 * S
            draw.rectangle([rx0, map_y0 * S + 4 * S, rx1, (map_y0 + map_h) * S - 4 * S], fill=th["ext_road"], outline=th["road_edge"], width=max(1, S))
            draw_vertical_text((rx0 + rx1) / 2, sy0 + (sy1 - sy0) * 0.25, rlabel, f_small, th["text"], th["ext_road"])

    # 场区红线底色 或 贴入已有招标总平底图（显式指定的底图缺失则直接报错，绝不静默跳过）
    draw.rectangle([sx0, sy0, sx1, sy1], fill=th["site_bg"])
    bimg = base_image or (Path(model["base_image"]) if model.get("base_image") else None)
    if bimg is not None:
        if not bimg.is_file():
            raise FileNotFoundError(f"指定的总平面底图文件不存在：{bimg}")
        paste_base_image(img, bimg, (int(sx0), int(sy0), int(sx1), int(sy1)), dark_bid=dark_bid, mask_rects=model.get("base_mask_rects"))

    # 1. 基坑/阶段开挖边线（基础阶段专属或阶段内定义）
    legend_used: list[tuple[str, str]] = [("fence", "封闭施工围挡"), ("road", "场内施工道路"), ("gate", "施工大门(配洗车池)")]
    if stage.get("excavation_pits"):
        legend_used.append(("pit", "基坑开挖及支护边线"))
        for pit in stage["excavation_pits"]:
            px0, py0 = mx(pit["x"]), my(pit["y"])
            px1, py1 = mx(pit["x"] + pit["w"]), my(pit["y"] + pit["h"])
            draw.rectangle([px0, py0, px1, py1], fill=th["pit_bg"], outline=th["pit_edge"], width=2 * S)
            draw_dashed_rect(draw, px0 + 6 * S, py0 + 6 * S, px1 - 6 * S, py1 - 6 * S, th["pit_edge"], width=2 * S, dash=12 * S, gap=7 * S)
            if pit.get("label"):
                draw_label_pill(draw, (px0 + px1) / 2, py0 + 22 * S, pit["label"], f_small, th["pit_edge"], th["pit_bg"], bold=use_bold)

    # 2. 场内施工道路（环形/支线）
    for r in model.get("roads") or []:
        pts = [(mx(p[0]), my(p[1])) for p in r["points"]]
        rw = max(14 * S, int(float(r.get("width_m", 6.0)) * px_per_m))
        if len(pts) >= 2:
            # 先画路边暗色底边，再画路面浅灰，再画中虚线
            draw.line(pts, fill=th["road_edge"], width=rw + 4 * S, joint="curve")
            draw.line(pts, fill=th["road_fill"], width=rw, joint="curve")
            # 拐角圆滑补齐
            rad_c = rw / 2
            for px, py in pts:
                draw.ellipse([px - rad_c, py - rad_c, px + rad_c, py + rad_c], fill=th["road_fill"])
            for p0, p1 in zip(pts, pts[1:]):
                draw_dashed_line(draw, p0[0], p0[1], p1[0], p1[1], th["road_center"], width=max(2, S), dash=12 * S, gap=10 * S)
            if r.get("label") and len(pts) >= 2:
                lx = (pts[0][0] + pts[1][0]) / 2
                ly = (pts[0][1] + pts[1][1]) / 2
                draw_label_pill(draw, lx, ly, r["label"], f_small, th["subtext"], th["road_fill"], pad_x=4 * S, pad_y=2 * S)

    # 3. 拟建建筑物轮廓
    if model.get("buildings"):
        legend_used.append(("building", "拟建建筑物轮廓"))
    for b in model.get("buildings") or []:
        bx0, by0 = int(mx(b["x"])), int(my(b["y"]))
        bx1, by1 = int(mx(b["x"] + b["w"])), int(my(b["y"] + b["h"]))
        # 基础阶段拟建楼栋用浅虚线示意轮廓，主体/装饰阶段用实心斜线建筑块
        if stage_key == "foundation":
            draw_hatched_rect(draw, bx0, by0, bx1, by1, th["bldg_fill"], th["bldg_edge"], th["bldg_hatch"], step=18 * S, width=2 * S)
        else:
            draw_hatched_rect(draw, bx0, by0, bx1, by1, th["bldg_fill"], th["bldg_edge"], th["bldg_hatch"], step=12 * S, width=3 * S)
        lbl = b.get("label", "拟建建筑")
        sub = b.get("sublabel", "")
        if sub:
            draw_label_pill(draw, (bx0 + bx1) / 2, (by0 + by1) / 2 - 14 * S, lbl, f_bldg, th["text"], th["bldg_fill"], bold=use_bold)
            draw_label_pill(draw, (bx0 + bx1) / 2, (by0 + by1) / 2 + 16 * S, sub, f_small, th["subtext"], th["bldg_fill"])
        else:
            draw_label_pill(draw, (bx0 + bx1) / 2, (by0 + by1) / 2, lbl, f_bldg, th["text"], th["bldg_fill"], bold=use_bold)

    # 4. 临时设施与三区布置（公共区 + 阶段专属区）
    zones = (model.get("common_zones") or []) + (stage.get("zones") or [])
    seen_zcat = set()
    for z in zones:
        cat = str(z.get("category") or "生产区")
        if cat not in seen_zcat:
            seen_zcat.add(cat)
            legend_used.append((f"zone:{cat}", f"{cat}临建"))
        zbg, zedge, zhatch = th["zone_colors"].get(cat, th["zone_colors"]["生产区"])
        zx0, zy0 = int(mx(z["x"])), int(my(z["y"]))
        zx1, zy1 = int(mx(z["x"] + z["w"])), int(my(z["y"] + z["h"]))
        if dark_bid:
            rev = cat in ("办公区", "生活区")
            draw_hatched_rect(draw, zx0, zy0, zx1, zy1, zbg, zedge, zhatch, step=16 * S if rev else 22 * S, width=2 * S, reverse=rev)
        else:
            draw.rectangle([zx0, zy0, zx1, zy1], fill=zbg, outline=zedge, width=2 * S)
        # 居中白底垫片写临建名，保证清晰不压底纹
        lbl = z.get("label", "临建")
        draw_label_pill(draw, (zx0 + zx1) / 2, (zy0 + zy1) / 2, lbl, f_zone, th["text"], zbg if not dark_bid else (255, 255, 255), pad_x=5 * S, pad_y=3 * S)

    # 5. 封闭施工围挡（粗虚线 + 角点立柱）
    draw_dashed_rect(draw, sx0, sy0, sx1, sy1, th["fence"], width=4 * S, dash=18 * S, gap=9 * S)
    # 围挡立柱小方块点缀
    for px_c, py_c in [(sx0, sy0), (sx1, sy0), (sx1, sy1), (sx0, sy1)]:
        draw.rectangle([px_c - 4 * S, py_c - 4 * S, px_c + 4 * S, py_c + 4 * S], fill=th["fence"])

    # 6. 大门与洗车池
    for g in model.get("gates") or []:
        gx, gy = mx(g["x"]), my(g["y"])
        gw = float(g.get("width_m", 8.0)) * px_per_m
        orient = g.get("orient", "horizontal")
        if orient == "horizontal":
            draw.rectangle([gx - gw / 2, gy - 7 * S, gx + gw / 2, gy + 7 * S], fill=(255, 255, 255), outline=th["gate"], width=3 * S)
            # 门扇开启示意弧/斜线
            draw.line([(gx - gw / 2, gy), (gx - gw * 0.15, gy - 12 * S)], fill=th["gate"], width=2 * S)
            draw.line([(gx + gw / 2, gy), (gx + gw * 0.15, gy - 12 * S)], fill=th["gate"], width=2 * S)
            draw_label_pill(draw, gx, gy + 24 * S, g.get("label", "主大门"), f_lbl, th["gate"], (255, 255, 255), border=th["gate"], bold=use_bold)
            if g.get("has_wash_bay"):
                draw.rectangle([gx - 18 * S, gy - 28 * S, gx + 18 * S, gy - 10 * S], fill=(255, 255, 255), outline=th["gate"], width=2 * S)
                draw_centered_text(draw, gx, gy - 19 * S, "洗车池", f_micro, th["gate"])
        else:
            draw.rectangle([gx - 7 * S, gy - gw / 2, gx + 7 * S, gy + gw / 2], fill=(255, 255, 255), outline=th["gate"], width=3 * S)
            # 竖向大门标签置于门内侧左上方，绝不压东侧道路或溢出右边框
            g_lbl = g.get("label", "次大门")
            lw_g, _ = text_size(draw, g_lbl, f_lbl)
            lx_g = gx - lw_g / 2 - 18 * S if gx > (sx0 + sx1) / 2 else gx + lw_g / 2 + 18 * S
            draw_label_pill(draw, lx_g, gy - 26 * S, g_lbl, f_lbl, th["gate"], (255, 255, 255), border=th["gate"], bold=use_bold)

    # 7. 大型施工机械（阶段专属）
    seen_mtype = set()
    for m in stage.get("machines") or []:
        mtype = m.get("type", "tower_crane")
        mx_px, my_px = mx(m["x"]), my(m["y"])
        mlabel = m.get("label", "机械")
        if mtype == "tower_crane":
            if mtype not in seen_mtype:
                seen_mtype.add(mtype)
                legend_used.append(("tower_crane", "塔吊及回转半径"))
            r_m = float(m.get("radius_m", 50.0))
            r_px = r_m * px_per_m
            # 覆盖半径虚线圆
            draw_dashed_circle(draw, mx_px, my_px, r_px, th["crane_rad"], width=2 * S, segments=84)
            # 塔吊旋转臂示意线（45度方向）
            ang = math.radians(float(m.get("arm_angle_deg", -35)))
            ax1 = mx_px + r_px * math.cos(ang)
            ay1 = my_px + r_px * math.sin(ang)
            draw.line([(mx_px, my_px), (ax1, ay1)], fill=th["crane"], width=3 * S)
            # 塔身方框 + 十字
            s_box = 11 * S
            draw.rectangle([mx_px - s_box, my_px - s_box, mx_px + s_box, my_px + s_box], fill=(255, 255, 255), outline=th["crane"], width=3 * S)
            draw.line([(mx_px - s_box, my_px - s_box), (mx_px + s_box, my_px + s_box)], fill=th["crane"], width=2 * S)
            draw.line([(mx_px - s_box, my_px + s_box), (mx_px + s_box, my_px - s_box)], fill=th["crane"], width=2 * S)
            draw_label_pill(draw, mx_px, my_px - 26 * S, f"{mlabel}(R={r_m:.0f}m)", f_small, th["crane"], (255, 255, 255), border=th["crane"], bold=use_bold)
        elif mtype == "hoist":
            if mtype not in seen_mtype:
                seen_mtype.add(mtype)
                legend_used.append(("hoist", "施工电梯"))
            bw_h, bh_h = 14 * S, 10 * S
            draw.rectangle([mx_px - bw_h, my_px - bh_h, mx_px + bw_h, my_px + bh_h], fill=th["hoist"], outline=th["hoist"], width=2 * S)
            draw_label_pill(draw, mx_px, my_px + 24 * S, mlabel, f_small, th["hoist"], (255, 255, 255), border=th["hoist"], bold=use_bold)
        elif mtype == "mobile_crane":
            if mtype not in seen_mtype:
                seen_mtype.add(mtype)
                legend_used.append(("mobile_crane", "汽车吊/履带吊"))
            r_m = float(m.get("radius_m", 24.0))
            draw_dashed_circle(draw, mx_px, my_px, r_m * px_per_m, th["mobile_crane"], width=2 * S, segments=56)
            cr = 12 * S
            draw.polygon([(mx_px, my_px - cr), (mx_px + cr, my_px + cr), (mx_px - cr, my_px + cr)], fill=(255, 255, 255), outline=th["mobile_crane"], width=3 * S)
            draw_label_pill(draw, mx_px, my_px - 24 * S, f"{mlabel}(R={r_m:.0f}m)", f_small, th["mobile_crane"], (255, 255, 255), border=th["mobile_crane"], bold=use_bold)
        elif mtype == "pump":
            if mtype not in seen_mtype:
                seen_mtype.add(mtype)
                legend_used.append(("pump", "混凝土泵车/地泵"))
            pr = 11 * S
            draw.ellipse([mx_px - pr, my_px - pr, mx_px + pr, my_px + pr], fill=(255, 255, 255), outline=th["pump"], width=3 * S)
            draw_centered_text(draw, mx_px, my_px, "泵", f_pump, th["pump"], bold=use_bold)
            draw_label_pill(draw, mx_px, my_px + 24 * S, mlabel, f_small, th["pump"], (255, 255, 255), border=th["pump"])

    # 8. 指北针（主图左上角清爽留白处，支持 north_angle_deg 真实旋转）与比例尺（主图左下角）
    draw_north_arrow(draw, (map_x0 + 42) * S, (map_y0 + 74) * S, 28 * S, th, f_h2, S, angle_deg=north_angle_deg)
    draw_scale_bar(draw, (map_x0 + 26) * S, (map_y0 + map_h - 26) * S, px_per_m, th, f_small, S)

    # 9. 右侧独立规范图例栏
    leg_x0 = (map_x0 + map_w + gap_map_leg) * S
    leg_y0 = map_y0 * S
    leg_x1 = (W - margin_x) * S
    leg_y1 = (map_y0 + map_h) * S
    draw.rectangle([leg_x0, leg_y0, leg_x1, leg_y1], fill=th["legend_bg"], outline=th["border"], width=2 * S)
    draw.rectangle([leg_x0, leg_y0, leg_x1, leg_y0 + 52 * S], fill=th["road_fill"] if dark_bid else (232, 240, 252), outline=th["border"], width=2 * S)
    draw_centered_text(draw, (leg_x0 + leg_x1) / 2, leg_y0 + 26 * S, "图  例", f_h2, th["text"], bold=use_bold)

    iy = leg_y0 + 82 * S
    row_step = 56 * S
    sym_x0 = leg_x0 + 22 * S
    sym_x1 = leg_x0 + 82 * S
    txt_x = leg_x0 + 98 * S

    for lkey, ltxt in legend_used:
        if iy > leg_y1 - 150 * S:
            break
        if lkey == "fence":
            draw_dashed_line(draw, sym_x0, iy, sym_x1, iy, th["fence"], width=4 * S, dash=12 * S, gap=6 * S)
        elif lkey == "road":
            draw.rectangle([sym_x0, iy - 9 * S, sym_x1, iy + 9 * S], fill=th["road_fill"], outline=th["road_edge"], width=2 * S)
            draw_dashed_line(draw, sym_x0 + 4 * S, iy, sym_x1 - 4 * S, iy, th["road_center"], width=max(1, S), dash=8 * S, gap=6 * S)
        elif lkey == "gate":
            draw.rectangle([sym_x0 + 8 * S, iy - 9 * S, sym_x1 - 8 * S, iy + 9 * S], fill=(255, 255, 255), outline=th["gate"], width=3 * S)
        elif lkey == "pit":
            draw.rectangle([sym_x0, iy - 11 * S, sym_x1, iy + 11 * S], fill=th["pit_bg"], outline=th["pit_edge"], width=2 * S)
            draw_dashed_rect(draw, sym_x0 + 4 * S, iy - 7 * S, sym_x1 - 4 * S, iy + 7 * S, th["pit_edge"], width=max(1, S), dash=6 * S, gap=4 * S)
        elif lkey == "building":
            draw_hatched_rect(draw, int(sym_x0), int(iy - 11 * S), int(sym_x1), int(iy + 11 * S), th["bldg_fill"], th["bldg_edge"], th["bldg_hatch"], step=10 * S, width=2 * S)
        elif lkey.startswith("zone:"):
            cat = lkey.split(":", 1)[1]
            zbg, zedge, zhatch = th["zone_colors"].get(cat, th["zone_colors"]["生产区"])
            if dark_bid:
                draw_hatched_rect(draw, int(sym_x0), int(iy - 11 * S), int(sym_x1), int(iy + 11 * S), zbg, zedge, zhatch, step=12 * S, width=2 * S, reverse=cat in ("办公区", "生活区"))
            else:
                draw.rectangle([sym_x0, iy - 11 * S, sym_x1, iy + 11 * S], fill=zbg, outline=zedge, width=2 * S)
        elif lkey == "tower_crane":
            cx_s = (sym_x0 + sym_x1) / 2
            draw_dashed_circle(draw, cx_s, iy, 16 * S, th["crane_rad"], width=max(1, S), segments=28)
            draw.rectangle([cx_s - 6 * S, iy - 6 * S, cx_s + 6 * S, iy + 6 * S], fill=(255, 255, 255), outline=th["crane"], width=2 * S)
        elif lkey == "hoist":
            cx_s = (sym_x0 + sym_x1) / 2
            draw.rectangle([cx_s - 12 * S, iy - 8 * S, cx_s + 12 * S, iy + 8 * S], fill=th["hoist"])
        elif lkey == "mobile_crane":
            cx_s = (sym_x0 + sym_x1) / 2
            draw.polygon([(cx_s, iy - 11 * S), (cx_s + 11 * S, iy + 10 * S), (cx_s - 11 * S, iy + 10 * S)], fill=(255, 255, 255), outline=th["mobile_crane"], width=2 * S)
        elif lkey == "pump":
            cx_s = (sym_x0 + sym_x1) / 2
            draw.ellipse([cx_s - 11 * S, iy - 11 * S, cx_s + 11 * S, iy + 11 * S], fill=(255, 255, 255), outline=th["pump"], width=2 * S)
            draw_centered_text(draw, cx_s, iy, "泵", f_micro, th["pump"])

        _, lh = text_size(draw, ltxt, f_lbl)
        draw_text_styled(draw, (txt_x, iy - lh / 2), ltxt, f_lbl, th["text"])
        iy += row_step

    # 图例栏底部本阶段关键参数摘要（无公司/人名，符合暗标）
    sum_y = leg_y1 - 132 * S
    draw.line([(leg_x0, sum_y), (leg_x1, sum_y)], fill=th["border"], width=2 * S)
    stage_meta = next((s for s in validated["stage_summaries"] if s["key"] == stage_key), {})
    info_lines = [
        f"阶段：{stage_name}",
        f"场地：{sw_m:.0f}m × {sh_m:.0f}m",
        f"机械：{stage_meta.get('machine_count', 0)} 台套",
        f"临建：{stage_meta.get('temp_area_m2', 0):.0f} m²",
    ]
    for idx_i, il in enumerate(info_lines):
        draw_text_styled(draw, (leg_x0 + 22 * S, sum_y + (16 + idx_i * 28) * S), il, f_small, th["subtext"])

    # 底部说明栏
    fy = (map_y0 + map_h + 36) * S
    f_txt = (
        f"施工阶段：{stage_name}    场地尺寸：{sw_m:.0f}m × {sh_m:.0f}m    "
        f"出入口：{validated['gates_count']}处    场内道路最小宽度：{validated['min_road_width_m']:.1f}m"
    )
    draw_text_styled(draw, (map_x0 * S, fy - 10 * S), f_txt, f_info, th["text"], bold=use_bold)

    if clean_canvas_only:
        # 仅裁切纯净主图区域（不含右侧图例与标题，供 AI 渲染彩平图后二次精确叠框与图例）
        crop_box = (map_x0 * S, map_y0 * S, (map_x0 + map_w) * S, (map_y0 + map_h) * S)
        cropped = img.crop(crop_box).resize((map_w, map_h), Image.Resampling.LANCZOS)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        cropped.save(out_path, dpi=(300, 300))
    else:
        final_img = img.resize((W, H), Image.Resampling.LANCZOS)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        final_img.save(out_path, dpi=(300, 300))

    return {
        "stage_key": stage_key,
        "stage_name": stage_name,
        "output": str(out_path),
        "map_box_1x": [map_x0, map_y0, map_x0 + map_w, map_y0 + map_h],
        "site_box_1x": [sx0_1x, sy0_1x, sx0_1x + site_w_px, sy0_1x + site_h_px],
        "px_per_m_1x": px_per_m_1x,
        "north_angle_deg": north_angle_deg,
        "canvas_size_1x": [W, H],
    }


def main() -> int:
    configure_stdio()
    ap = argparse.ArgumentParser(description="渲染三阶段工程施工总平面布置图（PNG，300 DPI）")
    ap.add_argument("--validated", required=True, help="layout_engine.py 生成的 layout_validated.json")
    ap.add_argument("--out-dir", required=True, help="输出 PNG 目录")
    ap.add_argument("--dark-bid", action="store_true", help="按暗标纯黑白规范渲染（0彩色像素、全常规宋体、零身份信息）")
    ap.add_argument("--base-image", help="可选：招标文件/图纸提供的原平面布置图路径（PNG/JPG/PDF）")
    ap.add_argument("--stage", help="可选：仅渲染指定阶段 key（默认渲染全部阶段）")
    ap.add_argument("--clean-map-only", action="store_true", help="仅导出纯净场地图区 PNG（供明标彩平图 AI 图生图参考底图）")
    ap.add_argument("--font", help="可选：显式指定中文字体路径（如 .ttf/.ttc），跨平台无宋体环境推荐传入")
    ap.add_argument("--allow-errors", action="store_true", help="允许上游 layout_validated.json 存在校验错误时仍强制出图")
    ap.add_argument("--prefix", default="", help="输出文件名前缀")
    args = ap.parse_args()

    validated = json.loads(Path(args.validated).read_text(encoding="utf-8-sig"))
    if validated.get("errors") and not args.allow_errors:
        print("错误：上游 layout_validated.json 存在未修复的校验错误，已拒绝渲染：", file=sys.stderr)
        for err in validated["errors"]:
            print(f"  - {err}", file=sys.stderr)
        print("请先修复 layout_model.json 并重跑 layout_engine.py，或显式传入 --allow-errors。", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bimg = Path(args.base_image) if args.base_image else None

    stages = validated["model"]["stages"]
    keys = [args.stage] if args.stage else list(stages.keys())
    prefix = f"{args.prefix}-" if args.prefix else ""
    mode_tag = "暗标黑白" if args.dark_bid else "明标彩色"

    meta_out = []
    for k in keys:
        if k not in stages:
            print(f"错误：未找到指定阶段 key `{k}`（可选：{', '.join(stages.keys())}）。", file=sys.stderr)
            return 2
        sname = stages[k].get("name") or k
        suffix = "彩平底图参考" if args.clean_map_only else mode_tag
        fname = f"{prefix}{sname}施工总平面布置图（{suffix}）.png"
        res = render_stage(
            validated, k, out_dir / fname,
            dark_bid=args.dark_bid, base_image=bimg,
            clean_canvas_only=args.clean_map_only,
            font_path=args.font,
        )
        meta_out.append(res)
        print(f"→ {res['output']}")

    (out_dir / "render_manifest.json").write_text(json.dumps(meta_out, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
