#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""明标彩平图双引擎协同与二次宋体图框图例叠加工具：
1. 子命令 gpt-render：使用 OpenAI GPT 图像模型（默认 gpt-image-1）基于精准矢量参考图做图生图彩平渲染；
   （需环境变量 OPENAI_API_KEY，可选 OPENAI_BASE_URL）；
2. 子命令 overlay：将任意生图模型（内置 image-generator 或 GPT 图像模型）渲染的彩平底图，
   精确嵌入标准 1920×1260 宋体工程图框中，保留右侧规范图例栏、指北针、比例尺、单行主标题与底部参数栏，
   彻底消除 AI 生图中文乱码与图例缺失问题！

用法：
    # 1) 调用 GPT 图像模型渲染纯净彩平底图
    python compose_color_plan.py gpt-render --ref 主体阶段-彩平底图参考.png --out 主体阶段-gpt彩平底图.png --stage-name 主体阶段

    # 2) 将内置模型或 GPT 模型产出的彩平底图叠加专业宋体图框、指北针与图例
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
    """用精准矢量版面作为外框与图例，把 AI 渲染的彩平底图无损嵌入主图区，并叠加清晰宋体指北针与比例尺。"""
    validated = json.loads(Path(args.validated).read_text(encoding="utf-8"))
    color_bg_path = Path(args.color_bg)
    if not color_bg_path.is_file():
        print(f"彩平底图不存在：{color_bg_path}", file=sys.stderr)
        return 2

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # 先渲染一份标准明标矢量框架图到临时路径以获取完全一致的标题、右侧图例与底栏
    tmp_frame = out_path.parent / f".tmp_frame_{args.stage}.png"
    meta = rl.render_stage(validated, args.stage, tmp_frame, dark_bid=False, clean_canvas_only=False)
    frame = Image.open(tmp_frame).convert("RGB")
    try:
        tmp_frame.unlink()
    except OSError:
        pass

    mx0, my0, mx1, my1 = meta["map_box_1x"]
    mw, mh = mx1 - mx0, my1 - my0

    ai_img = Image.open(color_bg_path).convert("RGB")
    # 保持满幅填满主图区域（内缩 2px 留出深色外边框）
    fitted = ai_img.resize((mw - 4, mh - 4), Image.Resampling.LANCZOS)
    frame.paste(fitted, (mx0 + 2, my0 + 2))

    # 在彩平图主图区右上角二次叠加清晰规范的宋体指北针，左下角叠加真实比例尺（带半透明白底衬托）
    draw = ImageDraw.Draw(frame)
    th = rl.get_theme(dark_bid=False)
    sw_m = float(validated["site"]["width_m"])
    sh_m = float(validated["site"]["height_m"])
    avail_w = mw - 130
    avail_h = mh - 132
    px_per_m = min(avail_w / sw_m, avail_h / sh_m)

    # 顶部标题替换为“（彩平图）”后缀更直观
    title_h = 76
    W = frame.size[0]
    draw.rectangle([0, 0, W, title_h - 2], fill=th["bg"])
    stage_name = meta["stage_name"]
    title_txt = f"{validated['project_name']}{stage_name}施工总平面布置图（彩平图）"
    rl.draw_centered_text(draw, W / 2, title_h / 2, title_txt, rl.load_font(28), th["text"], bold=True)

    # 右上角白底小框 + 清晰指北针
    ncx, ncy = mx1 - 58, my0 + 74
    draw.rectangle([ncx - 42, ncy - 56, ncx + 42, ncy + 40], fill=(255, 255, 255), outline=th["border"], width=2)
    rl.draw_north_arrow(draw, ncx, ncy, 28, th, rl.load_font(20), S=1)

    # 左下角白底小框 + 精确比例尺
    draw.rectangle([mx0 + 14, my1 - 56, mx0 + 260, my1 - 10], fill=(255, 255, 255), outline=th["border"], width=2)
    rl.draw_scale_bar(draw, mx0 + 26, my1 - 28, px_per_m, th, rl.load_font(16), S=1)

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

    p2 = sub.add_parser("overlay", help="将彩平底图二次叠加清晰宋体图框、标题、指北针、比例尺与图例")
    p2.add_argument("--validated", required=True, help="layout_engine.py 生成的 layout_validated.json")
    p2.add_argument("--stage", required=True, help="阶段 key（如 foundation / structure / decoration）")
    p2.add_argument("--color-bg", required=True, help="AI 生成的彩平底图 PNG")
    p2.add_argument("--out", required=True, help="最终合成彩平图 PNG 路径")

    args = ap.parse_args()
    if args.cmd == "gpt-render":
        return cmd_gpt_render(args)
    return cmd_overlay(args)


if __name__ == "__main__":
    sys.exit(main())
