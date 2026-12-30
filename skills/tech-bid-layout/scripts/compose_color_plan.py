#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""明标彩平图双引擎协同与二次宋体图框图例叠加工具：
1. 子命令 gpt-render：使用 OpenAI GPT 图像模型（默认 gpt-image-1）基于精准工程参考图做图生图彩平渲染；
   （需环境变量 OPENAI_API_KEY，可选 OPENAI_BASE_URL）；
2. 子命令 overlay：将任意生图模型（内置 image-generator 或 GPT 图像模型）渲染的彩平底图，
   精确嵌入标准 1920×1260 宋体工程图框中，复用 render_layout 同源比例尺与旋转指北针，
   默认在对应米制坐标二次叠加清晰宋体建筑/临建/大门/塔吊小标牌，彻底消除 AI 生图中文乱码与图例缺失问题！

用法：
    # 1) 调用 GPT 图像模型渲染纯净彩平底图
    python compose_color_plan.py gpt-render --ref 主体阶段-彩平底图参考.png --out 主体阶段-gpt彩平底图.png --stage-name 主体阶段

    # 2) 将内置模型或 GPT 模型产出的彩平底图叠加专业宋体图框、标牌、指北针与图例
    python compose_color_plan.py overlay --validated layout_validated.json --stage structure --color-bg 主体阶段-彩平底图.png --out 主体阶段施工总平面布置图（彩平图）.png
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent))
import render_layout as rl  # noqa: E402


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


DEFAULT_PROMPT_TEMPLATE = (
    "Architectural top-down 2D orthographic colored site plan rendering (建筑施工总平面彩平图, 90-degree flat nadir view, "
    "no perspective distortion) strictly preserving the exact layout, building footprints, site boundary fence, internal roads, "
    "gates, temporary facilities, and construction cranes from the reference diagram for the {stage_name} stage. "
    "Upgrade visual quality into a refined Chinese urban planning colored site plan style: crisp architectural roof textures "
    "with soft drop shadows, clean asphalt grey roads with subtle lane markings, realistic landscaped green turf and neat trees "
    "around perimeter, realistic yellow/red tower cranes with crisp circular working radius dashed rings, tidy modular blue-white "
    "temporary site office roofs, bright daylight, ultra clean vector-like presentation. "
    "CRITICAL: Keep ALL text labels minimal or omit garbled text completely (text and legend will be overlaid programmatically). "
    "No watermark, no company logo, no title block."
)


def _multipart_body(fields: dict[str, str], files: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    boundary = f"----TechBidLayoutBoundary{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for k, v in fields.items():
        chunks.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
    for field_name, filename, data, ctype in files:
        header = (
            f"--{boundary}\r\n"
            f"Content-Disposition: form-data; name=\"{field_name}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: {ctype}\r\n\r\n"
        ).encode("utf-8")
        chunks.append(header + data + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def cmd_gpt_render(args) -> int:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        print(
            "[未配置 OPENAI_API_KEY] 请先在环境变量设置 OPENAI_API_KEY（如需代理可同时设置 OPENAI_BASE_URL），"
            "或改用内置生图模型（image-generator）渲染彩平图。",
            file=sys.stderr,
        )
        return 2

    base_url = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    ref_path = Path(args.ref)
    if not ref_path.is_file():
        print(f"参考底图不存在：{ref_path}", file=sys.stderr)
        return 2

    prompt = args.prompt or DEFAULT_PROMPT_TEMPLATE.format(stage_name=args.stage_name)
    fields = {
        "model": args.model,
        "prompt": prompt,
        "size": args.size,
        "quality": args.quality,
    }
    body, ctype = _multipart_body(fields, [("image[]", ref_path.name, ref_path.read_bytes(), "image/png")])
    req = urllib.request.Request(
        f"{base_url}/images/edits",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": ctype,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"GPT 图像接口请求失败 HTTP {e.code}: {err_body[:500]}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"GPT 图像接口请求异常：{e}", file=sys.stderr)
        return 1

    item = (payload.get("data") or [{}])[0]
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if item.get("b64_json"):
        out_path.write_bytes(base64.b64decode(item["b64_json"]))
    elif item.get("url"):
        with urllib.request.urlopen(item["url"], timeout=120) as r2:
            out_path.write_bytes(r2.read())
    else:
        print(f"GPT 接口未返回图像数据：{payload}", file=sys.stderr)
        return 1

    print(f"→ {out_path}")
    return 0


def cmd_overlay(args) -> int:
    """用精准工程图版面作为外框与图例，把 AI 渲染的彩平底图无损嵌入主图区，并叠加同源宋体标牌、指北针与比例尺。"""
    validated = json.loads(Path(args.validated).read_text(encoding="utf-8-sig"))
    if validated.get("errors") and not args.allow_errors:
        print("错误：上游 layout_validated.json 存在未修复的校验错误，已拒绝叠加合成。", file=sys.stderr)
        return 2
    color_bg_path = Path(args.color_bg)
    if not color_bg_path.is_file():
        print(f"彩平底图不存在：{color_bg_path}", file=sys.stderr)
        return 2

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    resolved_font = rl.find_songti_path(args.font)

    # 先渲染一份标准明标工程图框架图到临时路径以获取完全一致的标题、右侧图例、底栏及同源比例尺参数
    tmp_frame = out_path.parent / f".tmp_frame_{args.stage}_{uuid.uuid4().hex[:8]}.png"
    meta = rl.render_stage(
        validated, args.stage, tmp_frame,
        dark_bid=False, clean_canvas_only=False, font_path=resolved_font,
    )
    frame = Image.open(tmp_frame).convert("RGB")
    try:
        tmp_frame.unlink()
    except OSError:
        pass

    mx0, my0, mx1, my1 = meta["map_box_1x"]
    mw, mh = mx1 - mx0, my1 - my0
    sx0, sy0, sx1, sy1 = meta["site_box_1x"]
    px_per_m = float(meta["px_per_m_1x"])
    north_angle_deg = float(meta.get("north_angle_deg", 0.0) or 0.0)

    ai_img = Image.open(color_bg_path).convert("RGB")
    # 保持满幅填满主图区域（内缩 2px 留出深色外边框）
    fitted = ai_img.resize((mw - 4, mh - 4), Image.Resampling.LANCZOS)
    frame.paste(fitted, (mx0 + 2, my0 + 2))

    draw = ImageDraw.Draw(frame)
    th = rl.get_theme(dark_bid=False)

    # 默认在主图区精确米制坐标二次叠加清晰宋体标牌（建筑、临建、大门、大型机械），彻底根治 AI 生图漏字/错字
    if args.overlay_labels:
        model = validated["model"]
        stage = model["stages"][args.stage]
        f_bldg_lbl = rl.load_font(18, resolved_font)
        f_zone_lbl = rl.load_font(15, resolved_font)
        f_gate_lbl = rl.load_font(16, resolved_font)

        def to_px(xm: float, ym: float) -> tuple[float, float]:
            return (sx0 + xm * px_per_m, sy0 + ym * px_per_m)

        for b in model.get("buildings") or []:
            cx, cy = to_px(float(b["x"]) + float(b["w"]) / 2, float(b["y"]) + float(b["h"]) / 2)
            rl.draw_label_pill(
                draw, cx, cy, str(b.get("label") or "拟建建筑"),
                f_bldg_lbl, th["text"], (255, 255, 255), border=th["bldg_edge"], pad_x=6, pad_y=3, bold=True,
            )

        for z in (model.get("common_zones") or []) + (stage.get("zones") or []):
            cx, cy = to_px(float(z["x"]) + float(z["w"]) / 2, float(z["y"]) + float(z["h"]) / 2)
            cat = str(z.get("category") or "生产区")
            _, zedge, _ = th["zone_colors"].get(cat, th["zone_colors"]["生产区"])
            rl.draw_label_pill(
                draw, cx, cy, str(z.get("label") or "临建"),
                f_zone_lbl, th["text"], (255, 255, 255), border=zedge, pad_x=5, pad_y=2, bold=False,
            )

        for g in model.get("gates") or []:
            gx, gy = to_px(float(g["x"]), float(g["y"]))
            rl.draw_label_pill(
                draw, gx, gy, str(g.get("label") or "施工大门"),
                f_gate_lbl, th["gate"], (255, 255, 255), border=th["gate"], pad_x=5, pad_y=2, bold=True,
            )

        for m in stage.get("machines") or []:
            if m.get("type") == "tower_crane":
                mx_p, my_p = to_px(float(m["x"]), float(m["y"]))
                rad_m = float(m.get("radius_m", 50))
                rl.draw_label_pill(
                    draw, mx_p, my_p - 20, f"{m.get('label', '塔吊')}(R={rad_m:.0f}m)",
                    f_zone_lbl, th["crane"], (255, 255, 255), border=th["crane"], pad_x=4, pad_y=2, bold=True,
                )

    # 顶部标题替换为“（彩平图）”后缀更直观
    title_h = 76
    W = frame.size[0]
    draw.rectangle([0, 0, W, title_h - 2], fill=th["bg"])
    stage_name = meta["stage_name"]
    title_txt = f"{validated['project_name']}{stage_name}施工总平面布置图（彩平图）"
    rl.draw_centered_text(draw, W / 2, title_h / 2, title_txt, rl.load_font(28, resolved_font), th["text"], bold=True)

    # 右上角白底小框 + 与主图同源角度的清晰指北针
    ncx, ncy = mx1 - 58, my0 + 74
    draw.rectangle([ncx - 46, ncy - 56, ncx + 46, ncy + 46], fill=(255, 255, 255), outline=th["border"], width=2)
    rl.draw_north_arrow(draw, ncx, ncy, 26, th, rl.load_font(18, resolved_font), S=1, angle_deg=north_angle_deg)

    # 左下角白底小框 + 与主图完全同源的精确比例尺
    draw.rectangle([mx0 + 14, my1 - 56, mx0 + 260, my1 - 10], fill=(255, 255, 255), outline=th["border"], width=2)
    rl.draw_scale_bar(draw, mx0 + 26, my1 - 28, px_per_m, th, rl.load_font(16, resolved_font), S=1)

    # 重描主图框边线
    draw.rectangle([mx0, my0, mx1, my1], outline=th["border"], width=2)

    frame.save(out_path, dpi=(300, 300))
    print(f"→ {out_path}")
    return 0


def main() -> int:
    configure_stdio()
    ap = argparse.ArgumentParser(description="明标彩平图 GPT 渲染与专业宋体图框二次合成工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("gpt-render", help="使用 OpenAI GPT 图像模型（gpt-image-1）渲染彩平底图")
    p1.add_argument("--ref", required=True, help="render_layout.py --clean-map-only 生成的参考底图 PNG")
    p1.add_argument("--out", required=True, help="输出彩平底图 PNG 路径")
    p1.add_argument("--stage-name", default="主体阶段", help="阶段名称")
    p1.add_argument("--model", default="gpt-image-1", help="OpenAI 图像模型名，默认 gpt-image-1")
    p1.add_argument("--size", default="1536x1024", help="生成分辨率，默认 1536x1024")
    p1.add_argument("--quality", default="high", help="画质：low/medium/high")
    p1.add_argument("--prompt", default="", help="可选自定义提示词")

    p2 = sub.add_parser("overlay", help="将彩平底图二次叠加清晰宋体图框、标牌、标题、指北针、比例尺与图例")
    p2.add_argument("--validated", required=True, help="layout_engine.py 生成的 layout_validated.json")
    p2.add_argument("--stage", required=True, help="阶段 key（如 foundation / structure / decoration）")
    p2.add_argument("--color-bg", required=True, help="AI 生成的彩平底图 PNG")
    p2.add_argument("--out", required=True, help="最终合成彩平图 PNG 路径")
    p2.add_argument("--font", help="可选：显式指定中文字体路径")
    p2.add_argument("--no-overlay-labels", dest="overlay_labels", action="store_false", help="不在彩平底图上叠加建筑/临建/大门宋体小标牌")
    p2.add_argument("--allow-errors", action="store_true", help="允许上游校验有误时仍强制合成")
    p2.set_defaults(overlay_labels=True)

    args = ap.parse_args()
    if args.cmd == "gpt-render":
        return cmd_gpt_render(args)
    return cmd_overlay(args)


if __name__ == "__main__":
    sys.exit(main())
