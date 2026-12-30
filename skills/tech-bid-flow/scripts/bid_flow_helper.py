#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
技术标全流程总控辅助脚本（纯 Python 标准库）：
1. `init`：初始化 01_inputs ~ 07_output 标准目录与初版 README.md（不覆盖已有 README）；
2. `status`：断点恢复状态盘点，自动识别当前阶段与待补充口径；
3. `check`：PDCA 全稿机审（占位符、暗标敏感词、手打标题序号、表格、数字口径一致性、字数/页数估算）。
"""

import argparse
from collections import defaultdict
from datetime import date
import os
import re
import sys

STANDARD_DIRS = (
    "01_inputs",
    "02_extracted",
    "03_outline",
    "04_plans",
    "05_chapters",
    "06_review",
    "07_output",
)

PLACEHOLDER_PATTERNS = (
    r"待人工提供[^\]\r\n]*",
    r"待补充[^\]\r\n]*",
    r"待回填[^\]\r\n]*",
    r"XX工程",
    r"XXX+",
    r"\bTODO\b",
    r"\bTBD\b",
)
PLACEHOLDER_RE = re.compile("|".join(PLACEHOLDER_PATTERNS))

DEFAULT_DARK_FORBIDDEN = (
    "有限公司",
    "有限责任公司",
    "集团有限公司",
    "股份公司",
    "本公司",
    "我公司",
    "贵公司",
    "企业简称",
)

HEADING_LINE_RE = re.compile(r"^(#{1,7})\s+(.+)$")
MANUAL_NUM_RE = re.compile(
    r"^(\d+(?:\.\d+)*(?:[.、．](?!\d)|\s)|（[一二三四五六七八九十0-9]+）|[一二三四五六七八九十]+、|\d+[）)]|[a-zA-Z][.)）]|第[一二三四五六七八九十0-9]+[章节])"
)
WRONG_CN_PREFIX_RE = re.compile(r"^([一二三四五六七八九十]+、|（[一二三四五六七八九十]+）)")
PAREN_LINE_RE = re.compile(r"^（\d+）")
TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{3,}:?\s*\|)+\s*:?-{0,}:?\s*$")

DURATION_RE = re.compile(r"(\d+(?:\.\d+)?\s*(?:日历天|天))")
SCALE_NUM_RE = re.compile(r"(\d+(?:\.\d+)?\s*(?:万亩|亩|万平方米|㎡|平方米|km|公里|米))")
TARGET_INFLATION_RE = re.compile(
    "|".join(
        (
            r"(?<!争创)(?<!力争)(?:确保|保证|承诺|全面达到|实现|达到)[^，。；\n]{0,22}(?:优质工程|优良工程|100%优良|质量优良|鲁班奖|中州杯|大禹奖|省[、/]?市级.{0,8}(?:标准化工地|标化工地|示范工地|优质工程)|安全文明标准化工地|文明施工标准化工地|绿色施工示范工地|扬尘治理示范工地|标准化示范工地)",
            r"(?<!争创)(?<!力争)(?:优良率达到|优良率[≥>=]|优良率不低于|观感质量得分率达到|观感质量得分率[≥>=])",
            r"(?:轻伤率控制在0|(?<!争创)(?<!力争)(?:确保|保证|承诺|实现)[^，。；\n]{0,24}(?:零轻伤|零重伤|零违章|零污染|零投诉|零破坏))",
        )
    )
)


def configure_stdio():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def list_files_non_hidden(folder):
    if not os.path.isdir(folder):
        return []
    result = []
    for name in sorted(os.listdir(folder)):
        if name.startswith(".") or name.startswith("~$"):
            continue
        full = os.path.join(folder, name)
        if os.path.isfile(full):
            result.append(full)
    return result


DEFAULT_PAGES_DARK = 700
DEFAULT_PAGES_OPEN = 2000


def cmd_init(project_dir, name, bid_date, bid_mode="", target_pages=None):
    abs_dir = os.path.abspath(project_dir)
    os.makedirs(abs_dir, exist_ok=True)
    created_dirs = []
    for sub in STANDARD_DIRS:
        p = os.path.join(abs_dir, sub)
        if not os.path.exists(p):
            os.makedirs(p, exist_ok=True)
            created_dirs.append(sub)

    if target_pages is not None and target_pages > 0:
        pages_note = f"{target_pages} 页（已指定目标页数）"
    elif bid_mode == "dark":
        pages_note = f"{DEFAULT_PAGES_DARK} 页（暗标默认预设；如招标文件有要求则以招标为准，开工前经用户确认）"
    elif bid_mode == "open":
        pages_note = f"{DEFAULT_PAGES_OPEN} 页（明标默认预设；如招标文件有要求则以招标为准，开工前经用户确认）"
    else:
        pages_note = f"[开工前须主动向用户确认；招标文件无要求时默认预设：暗标 {DEFAULT_PAGES_DARK} 页 / 明标 {DEFAULT_PAGES_OPEN} 页]"

    mode_label = "暗标" if bid_mode == "dark" else ("明标" if bid_mode == "open" else "待确认（明标/暗标）")

    readme_path = os.path.join(abs_dir, "README.md")
    today = date.today().isoformat()
    if os.path.exists(readme_path):
        readme_status = "已存在（已跳过，未覆盖）"
    else:
        proj_title = name.strip() or os.path.basename(abs_dir)
        bid_line = f"- **关联标期**：{bid_date}\n" if bid_date else ""
        content = f"""# {proj_title} — 技术标编制总控

- **项目根目录**：`{abs_dir}\\`
- **创建时间**：{today}
- **最后更新**：{today}（已初始化 7 个标准工作目录，待确认目标页数并启动阶段 1 框架编制）
- **明/暗标与目标页数**：{mode_label} ｜ {pages_note}
{bid_line}
---

## 一、任务目标与核心要求

1. **核心目标**：依托 7-Skill 协同流程（`tech-bid-outline` → `tech-bid-schedule` / `tech-bid-layout` → `tech-bid-flow` → `tech-bid-commitment` → `tech-bid-format` → `tech-bid-review`），高效率完成本项目技术标编制与双检终稿交付。
2. **目标页数控制**：{pages_note}
3. **硬性规格与约束**：`[待提取招标文件后锁入《项目数据卡.md》]`
4. **验收标准**：一级标题与评分因素一字不差、二级标题拆句原话照搬、全文数据与《项目数据卡.md》零冲突、通过物理排版与 C1–C7 终审双检。

---

## 二、现有资料 / 目录结构盘点与核心提炼

- `01_inputs/`：招标文件、清单、图纸、答疑（待放入）
- `02_extracted/`：`招标关键信息摘录.md`、`项目数据卡.md`
- `03_outline/`：`技术标框架大纲.md`、`技术标框架大纲.docx`、`框架自查报告.md`
- `04_plans/`：施工进度计划（横道图/双代号时标网络图/计划表）与三阶段施工总平面布置图（阶段 2 产出或放入）
- `05_chapters/`：分章定稿 Markdown（`01_*.md`、`02_*.md`……）
- `06_review/`：PDCA 机审报告、排版校验报告与 C1–C7 定稿审核报告
- `07_output/`：最终可交付 Word（`.docx`）

---

## 三、已确认需求与设计约定

- [ ] **目标总页数确认**：{pages_note}
- [ ] **本项目个性化微调**：`[无微调则沿用默认基线：特点 4–6 条 / 重点 6–8 条 / 难点 2–4 条 / 正文仅附表用表]`
- [ ] **【闸门一】技术标框架大纲人工确认锁版**

---

## 四、执行步骤与进度追踪

| 阶段 | 步骤内容 | 主要产出 | 状态 | 更新时间 |
| :--- | :--- | :--- | :--- | :--- |
| 0. 建档与输入资料 | 初始化目录、确认页数预设并放入输入资料 | `01_inputs/*`、`README.md` | 🔄 进行中 | {today} |
| 1. 生成与自查框架 | 调用 `tech-bid-outline` 出数据卡与框架 | `项目数据卡.md`、大纲 `.md/.docx` | ⏳ 待办 | - |
| 2. 进度计划与总平布置 | 调用 `tech-bid-schedule` 与 `tech-bid-layout` 生成图/表并回填数据卡 | `04_plans/*`、更新数据卡 | ⏳ 待办 | - |
| 3. 分章成稿与初稿合成 | 结合资料库分章写稿并套用模板输出初稿 | `05_chapters/*`、`07_output/*.docx` | ⏳ 待办 | - |
| 4. PDCA 审改与双检定稿 | 机审+排版校验+`tech-bid-review` C1–C7 终审 | `排版校验报告.md`、定稿审核报告、定稿 `.docx` | ⏳ 待办 | - |

---

## 五、注意事项与红线约束

1. 开工前必须与用户确认目标总页数（招标无要求时默认暗标 700 页、明标 2000 页）；动笔写正文前先锁死《项目数据卡.md》，严禁中途更换口径；
2. 每次完成阶段或批改后立即更新本 `README.md` 并建议运行 `/compact` 清理上下文。

---

## 六、变更与更新日志

- **{today}**：初始化项目工作目录与总控 `README.md`。
"""
        with open(readme_path, "w", encoding="utf-8") as f:
            f.write(content)
        readme_status = f"已创建：{readme_path}"

    print(f"项目目录：{abs_dir}")
    print(f"页数预设：{pages_note}")
    print(f"目录检查：新建 {len(created_dirs)} 个目录（{', '.join(created_dirs) if created_dirs else '全部已存在'}）")
    print(f"总控文档：{readme_status}")


def cmd_status(project_dir):
    abs_dir = os.path.abspath(project_dir)
    if not os.path.isdir(abs_dir):
        raise FileNotFoundError(f"项目目录不存在：{abs_dir}")

    readme_exists = os.path.isfile(os.path.join(abs_dir, "README.md"))
    inputs = list_files_non_hidden(os.path.join(abs_dir, "01_inputs"))
    extracted = list_files_non_hidden(os.path.join(abs_dir, "02_extracted"))
    outlines = list_files_non_hidden(os.path.join(abs_dir, "03_outline"))
    plans = list_files_non_hidden(os.path.join(abs_dir, "04_plans"))
    chapters = [f for f in list_files_non_hidden(os.path.join(abs_dir, "05_chapters")) if f.lower().endswith(".md")]
    reviews = list_files_non_hidden(os.path.join(abs_dir, "06_review"))
    outputs = [f for f in list_files_non_hidden(os.path.join(abs_dir, "07_output")) if f.lower().endswith(".docx")]

    data_card_path = os.path.join(abs_dir, "02_extracted", "项目数据卡.md")
    has_data_card = os.path.isfile(data_card_path)
    pending_placeholders = 0
    if has_data_card:
        with open(data_card_path, "r", encoding="utf-8-sig") as f:
            dc_text = f.read()
        pending_placeholders = len(re.findall(r"待人工提供|待回填|待补充", dc_text))

    outline_md = any(os.path.basename(p).endswith(".md") and "自查" not in os.path.basename(p) for p in outlines)
    outline_docx = any(os.path.basename(p).endswith(".docx") for p in outlines)
    outline_review = any("自查" in os.path.basename(p) for p in outlines)

    total_chapter_chars = 0
    for ch in chapters:
        with open(ch, "r", encoding="utf-8-sig") as f:
            total_chapter_chars += len(re.sub(r"\s+", "", f.read()))

    if outputs or (chapters and any("PDCA" in os.path.basename(r) or "排版校验" in os.path.basename(r) for r in reviews)):
        stage = "阶段 4：PDCA 审改与定稿阶段"
        next_step = "运行 `check` 机审并对照评分表完成分级审改清单，定点修订后更新最终 .docx。"
    elif chapters:
        stage = "阶段 3：分章成稿进行中"
        next_step = "对照《项目数据卡.md》与《技术标框架大纲.md》补全剩余章节，全部完成后合成初稿 Word。"
    elif outline_md and plans:
        stage = "阶段 2/3 交界：已放入计划/平布，准备回填数据卡并分章写稿"
        next_step = "将 04_plans/ 中的工期节点与临建口径回填锁入《项目数据卡.md》，确认锁版后开始分章成稿。"
    elif outline_md:
        stage = "阶段 1 完成 → 停在【闸门一：人工确认框架】（待确认锁版并接入 04_plans 计划/平布）"
        next_step = "请用户审阅 03_outline/ 下的框架（.docx/.md）与自查报告；确认锁版后放入进度计划与总平图。"
    elif inputs or extracted:
        stage = "阶段 1：已备输入/摘录，待生成框架与项目数据卡"
        next_step = "调用 `tech-bid-outline` 生成《项目数据卡.md》与《技术标框架大纲》。"
    else:
        stage = "阶段 0：项目刚初始化（待放入输入资料）"
        next_step = "将招标文件、清单、图纸放入 01_inputs/（或指定外部路径），再启动 `tech-bid-outline`。"

    print(f"# 项目断点状态盘点：{os.path.basename(abs_dir)}")
    print(f"- **项目路径**：`{abs_dir}`")
    print(f"- **总控 README.md**：{'✅ 已存在' if readme_exists else '⚠️ 缺失（建议按项目总控规范补建）'}")
    print(f"- **01_inputs 输入资料**：{len(inputs)} 个文件")
    print(f"- **02_extracted 数据卡**：{'✅ 已有《项目数据卡.md》' if has_data_card else '❌ 尚未生成'}"
          + (f"（含 {pending_placeholders} 处待回填/补充标记）" if has_data_card else ""))
    print(f"- **03_outline 框架产物**：MD={'✅' if outline_md else '❌'} ｜ Word(.docx)={'✅' if outline_docx else '❌'} ｜ 自查报告={'✅' if outline_review else '❌'}")
    print(f"- **04_plans 计划与平布**：{len(plans)} 个文件")
    print(f"- **05_chapters 正文章节**：{len(chapters)} 个章节文件（去空白总计约 {total_chapter_chars} 字）")
    print(f"- **06_review 审查报告**：{len(reviews)} 个文件")
    print(f"- **07_output 成品文档**：{len(outputs)} 个 .docx 文件")
    print(f"- **当前推断阶段**：**{stage}**")
    print(f"- **建议下一步**：{next_step}")


def _read_locked_target_pages(abs_dir):
    for rel in ("README.md", os.path.join("02_extracted", "项目数据卡.md")):
        p = os.path.join(abs_dir, rel)
        if not os.path.isfile(p):
            continue
        try:
            txt = open(p, "r", encoding="utf-8-sig").read()
        except Exception:
            continue
        m = re.search(r"(?:目标总页数|目标页数控制|明/暗标与目标页数)[^\n]{0,30}?(\d{2,4})\s*页", txt)
        if m:
            val = int(m.group(1))
            if 20 <= val <= 10000:
                return val
    return None


def cmd_check(project_dir, dark_bid=False, forbidden_words="", allow_extra_tables=False, output_path=None, target_pages=None, strict=False):
    abs_dir = os.path.abspath(project_dir)
    if not os.path.isdir(abs_dir):
        raise FileNotFoundError(f"项目目录不存在：{abs_dir}")

    chapters_dir = os.path.join(abs_dir, "05_chapters")
    chapter_files = [f for f in list_files_non_hidden(chapters_dir) if f.lower().endswith(".md")]
    scan_mode = "正文章节（05_chapters/*.md）"

    if not chapter_files:
        outline_fallback = os.path.join(abs_dir, "03_outline", "技术标框架大纲.md")
        if os.path.isfile(outline_fallback):
            chapter_files = [outline_fallback]
            scan_mode = "大纲预检（05_chapters 暂无文件，仅预检 03_outline/技术标框架大纲.md）"
        else:
            raise FileNotFoundError("未找到可检查的 05_chapters/*.md 或 03_outline/技术标框架大纲.md")

    extra_words = [w.strip() for w in forbidden_words.split(",") if w.strip()] if forbidden_words else []
    dark_words = list(dict.fromkeys(list(DEFAULT_DARK_FORBIDDEN) + extra_words))

    placeholder_hits = []
    dark_hits = []
    manual_heading_hits = []
    wrong_cn_prefix_hits = []
    h4_paren_collision_hits = []
    h3_unformatted_short_hits = []
    target_inflation_hits = []
    table_hits = []
    duration_map = defaultdict(set)
    scale_map = defaultdict(set)
    chapter_stats = []
    total_chars = 0

    for fpath in chapter_files:
        fname = os.path.basename(fpath)
        with open(fpath, "r", encoding="utf-8-sig") as f:
            lines = f.read().splitlines()

        non_ws_chars = sum(len(re.sub(r"\s+", "", l)) for l in lines)
        total_chars += non_ws_chars
        chapter_stats.append((fname, non_ws_chars))
        cur_h_lvl = 0

        for lno, raw in enumerate(lines, 1):
            s = raw.strip()
            if not s:
                continue

            # 1. 占位符检测
            for m in PLACEHOLDER_RE.finditer(s):
                placeholder_hits.append((fname, lno, m.group(0), s[:90]))

            # 2. 暗标敏感词检测
            for word in dark_words:
                if word in s:
                    dark_hits.append((fname, lno, word, s[:90]))

            # 3. 标题手打序号检测与层级跟踪
            hm = HEADING_LINE_RE.match(s)
            if hm:
                cur_h_lvl = len(hm.group(1))
                htext = hm.group(2).strip()
                if MANUAL_NUM_RE.match(htext):
                    manual_heading_hits.append((fname, lno, cur_h_lvl, htext))
            else:
                # 3b. 正文错级中文序号（如六级误用 一、 / （一））
                if WRONG_CN_PREFIX_RE.match(s):
                    wrong_cn_prefix_hits.append((fname, lno, s[:80]))
                # 3c. 四级编号碰撞（#### 下正文行首又出现 （1））
                if cur_h_lvl == 4 and PAREN_LINE_RE.match(s):
                    h4_paren_collision_hits.append((fname, lno, s[:80]))
                # 3d. 未套用四级标题（### 下短行 （1）未升为 ####）
                if cur_h_lvl == 3 and PAREN_LINE_RE.match(s) and "。" not in s and len(s) <= 65:
                    h3_unformatted_short_hits.append((fname, lno, s[:80]))

            # 3e. 疑似私自拔高目标/违规绝对化承诺检测（招标未要求创建目标须写“争创”）
            for tm in TARGET_INFLATION_RE.finditer(s):
                seg = tm.group(0)
                if "争创" in seg or "力争" in seg:
                    continue
                target_inflation_hits.append((fname, lno, seg, s[:90]))

            # 4. Markdown 表格检测
            if TABLE_SEP_RE.match(s):
                table_hits.append((fname, lno))

            # 5. 数字口径抽检
            for dm in DURATION_RE.finditer(s):
                token = re.sub(r"\s+", "", dm.group(1))
                duration_map[token].add(fname)
            for sm in SCALE_NUM_RE.finditer(s):
                token = re.sub(r"\s+", "", sm.group(1))
                scale_map[token].add(fname)

    # 汇总报告
    out_lines = [
        f"# PDCA 全稿机审报告：{os.path.basename(abs_dir)}",
        "",
        f"- **检查范围**：{scan_mode}（共 {len(chapter_files)} 个文件，去空白总字数约 {total_chars} 字）",
        f"- **暗标模式**：{'开启（严格检查身份敏感词）' if dark_bid else '未显式开启（仅作敏感词提醒）'}",
        f"- **表格模式**：{'已放开正文自定义表格' if allow_extra_tables else '默认严格（除附表外正文不设其他表）'}",
        "",
        "## 一、核心风险汇总",
        "",
        f"- **占位符/待回填残留**：{len(placeholder_hits)} 处",
        f"- **{'【P0】' if dark_bid else ''}暗标身份敏感词命中**：{len(dark_hits)} 处",
        f"- **【P0】正文错级中文序号（`一、` / `（一）`）**：{len(wrong_cn_prefix_hits)} 处",
        f"- **【P1】标题手打序号违规**：{len(manual_heading_hits)} 处",
        f"- **【P1】四级编号碰撞（`####` 下重复 `（n）`）**：{len(h4_paren_collision_hits)} 处",
        f"- **【P1】未套用四级标题（`###` 下短 `（n）`）**：{len(h3_unformatted_short_hits)} 处",
        f"- **【P1】疑似私自拔高目标/未写争创的创建承诺**：{len(target_inflation_hits)} 处",
        f"- **正文 Markdown 表格检出**：{len(table_hits)} 个",
        "",
    ]

    out_lines.append("## 二、明细排查结果")
    out_lines.append("")

    out_lines.append("### 2.1 占位符与待回填项")
    if placeholder_hits:
        for fn, lno, tok, ctx in placeholder_hits[:40]:
            out_lines.append(f"- `{fn}:{lno}` 命中 `{tok}` → {ctx}")
    else:
        out_lines.append("- ✅ 未发现占位符或待回填残留。")
    out_lines.append("")

    out_lines.append("### 2.2 暗标身份敏感词检测")
    if dark_hits:
        for fn, lno, tok, ctx in dark_hits[:40]:
            tag = "P0-暗标违规" if dark_bid else "敏感词提示"
            out_lines.append(f"- [{tag}] `{fn}:{lno}` 命中 `{tok}` → {ctx}")
    else:
        out_lines.append("- ✅ 未命中常见公司/身份敏感词。")
    out_lines.append("")

    out_lines.append("### 2.3 标题纯净度与层级规范检测")
    if manual_heading_hits:
        for fn, lno, lvl, txt in manual_heading_hits[:40]:
            out_lines.append(f"- [手打序号] `{fn}:{lno}` H{lvl}：`{txt}`")
    if wrong_cn_prefix_hits:
        for fn, lno, ctx in wrong_cn_prefix_hits[:40]:
            out_lines.append(f"- [P0-正文错级序号] `{fn}:{lno}` → `{ctx}`")
    if h4_paren_collision_hits:
        for fn, lno, ctx in h4_paren_collision_hits[:40]:
            out_lines.append(f"- [P1-四级编号碰撞] `{fn}:{lno}` → `{ctx}`")
    if h3_unformatted_short_hits:
        for fn, lno, ctx in h3_unformatted_short_hits[:40]:
            out_lines.append(f"- [P1-未套用四级标题] `{fn}:{lno}` → `{ctx}`")
    if not (manual_heading_hits or wrong_cn_prefix_hits or h4_paren_collision_hits or h3_unformatted_short_hits):
        out_lines.append("- ✅ 所有 1–7 级标题纯净无手打序号，且无错级/碰撞/漏套标题样式。")
    out_lines.append("")

    out_lines.append("### 2.3b 目标合规与防擅自拔高检测（严守招标原文/创建目标写争创）")
    if target_inflation_hits:
        for fn, lno, tok, ctx in target_inflation_hits[:40]:
            out_lines.append(f"- [P1-疑似拔高目标] `{fn}:{lno}` 命中 `{tok}` → {ctx}")
    else:
        out_lines.append("- ✅ 未检出私自拔高目标或将未要求创建目标写成“确保/全面达到”的高危表述。")
    out_lines.append("")

    out_lines.append("### 2.4 正文表格核查")
    if table_hits:
        note = "（已开启允许额外表格，仍建议核对样式）" if allow_extra_tables else "（请逐一核对是否为招标附表唯一复用，否则按要求删除）"
        out_lines.append(f"- 共检出 {len(table_hits)} 个表格 {note}：")
        for fn, lno in table_hits[:40]:
            out_lines.append(f"  - `{fn}:{lno}`")
    else:
        out_lines.append("- ✅ 未检出 Markdown 表格。")
    out_lines.append("")

    out_lines.append("### 2.5 关键数字口径一致性抽检（用于人工一眼核对前后冲突）")
    if duration_map:
        out_lines.append("- **工期相关数字**：" + "；".join(
            f"`{k}`（见 {', '.join(sorted(v))}）" for k, v in sorted(duration_map.items())
        ))
    else:
        out_lines.append("- **工期相关数字**：未抽到明确“XX日历天/天”表述。")
    if scale_map:
        top_scales = sorted(scale_map.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:15]
        out_lines.append("- **高频规模/面积/长度数值**：" + "；".join(
            f"`{k}`（见 {len(v)} 个文件）" for k, v in top_scales
        ))
    out_lines.append("")

    out_lines.append("## 三、章节篇幅分布统计（按约 700 字/页粗估）")
    out_lines.append("")
    out_lines.append("| 章节文件 | 去空白字数 | 占比 | 粗估页数 |")
    out_lines.append("| :--- | ---: | ---: | ---: |")
    for fn, cnt in chapter_stats:
        pct = (cnt / total_chars * 100) if total_chars else 0.0
        est_pages = cnt / 700.0
        out_lines.append(f"| `{fn}` | {cnt} | {pct:.1f}% | {est_pages:.1f} |")
    est_total_pages = total_chars / 700.0
    out_lines.append(f"| **合计** | **{total_chars}** | **100.0%** | **{est_total_pages:.1f}** |")
    locked_pages = _read_locked_target_pages(abs_dir) if not (target_pages and target_pages > 0) else None
    if target_pages and target_pages > 0:
        effective_target, target_src = target_pages, "命令行指定目标"
    elif locked_pages:
        effective_target, target_src = locked_pages, "项目文档锁定目标"
    else:
        effective_target = DEFAULT_PAGES_DARK if dark_bid else DEFAULT_PAGES_OPEN
        target_src = "暗标默认预设" if dark_bid else "明标默认预设"
    pct_done = (est_total_pages / effective_target * 100.0) if effective_target else 0.0
    out_lines.append("")
    out_lines.append(
        f"- **目标页数达成进度（{target_src} {effective_target} 页）**：当前粗估 `{est_total_pages:.1f}` 页（达成率 `{pct_done:.1f}%`，差额 `{est_total_pages - effective_target:+.1f}` 页；精确页数请以 Word/WPS 打开最终 `.docx` 为准）。"
    )

    report_text = "\n".join(out_lines) + "\n"
    target_out = output_path or os.path.join(abs_dir, "06_review", "PDCA机审报告.md")
    out_parent = os.path.dirname(os.path.abspath(target_out))
    if out_parent and not os.path.exists(out_parent):
        os.makedirs(out_parent, exist_ok=True)
    with open(target_out, "w", encoding="utf-8") as f:
        f.write(report_text)

    print(f"已完成 PDCA 机审：{target_out}")
    print(
        f"汇总：占位符={len(placeholder_hits)}, 暗标词={len(dark_hits)}, 错级序号={len(wrong_cn_prefix_hits)}, "
        f"手打标题={len(manual_heading_hits)}, 四级碰撞={len(h4_paren_collision_hits)}, "
        f"漏套四级={len(h3_unformatted_short_hits)}, 拔高目标={len(target_inflation_hits)}, 表格={len(table_hits)}, 总字数={total_chars}"
    )
    if strict:
        has_p0 = bool(placeholder_hits or wrong_cn_prefix_hits or (dark_bid and dark_hits))
        has_p1 = bool(manual_heading_hits or h4_paren_collision_hits or target_inflation_hits)
        if has_p0 or has_p1:
            sys.exit(1)


def main():
    configure_stdio()
    parser = argparse.ArgumentParser(description="技术标全流程总控辅助工具（init / status / check）。")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="初始化标准 7 目录工作台与初版 README.md")
    p_init.add_argument("project_dir", help="项目工作目录路径")
    p_init.add_argument("--name", default="", help="项目名称")
    p_init.add_argument("--bid-date", default="", help="开标日期（YYYY-MM-DD，可选）")
    p_init.add_argument("--bid-mode", choices=["dark", "open", ""], default="", help="明/暗标类型（dark 默认 700 页，open 默认 2000 页）")
    p_init.add_argument("--target-pages", type=int, default=None, help="自定义目标总页数（覆盖暗标700/明标2000默认预设）")

    p_st = sub.add_parser("status", help="盘点项目当前进度阶段与各目录产出")
    p_st.add_argument("project_dir", help="项目工作目录路径")

    p_chk = sub.add_parser("check", help="对正文章节执行 PDCA 自动化机审")
    p_chk.add_argument("project_dir", help="项目工作目录路径")
    p_chk.add_argument("--dark-bid", action="store_true", help="开启暗标严格敏感词检查")
    p_chk.add_argument("--forbidden-words", default="", help="附加禁用词，逗号分隔（如企业简称、人员名）")
    p_chk.add_argument("--allow-extra-tables", action="store_true", help="允许正文使用自定义表格")
    p_chk.add_argument("--target-pages", type=int, default=None, help="目标总页数（优先读取 README/数据卡锁定值，否则默认暗标 700 / 明标 2000）")
    p_chk.add_argument("--strict", action="store_true", help="存在 P0/P1 违规时返回非 0 退出码")
    p_chk.add_argument("-o", "--output", default=None, help="自定义输出报告路径")

    args = parser.parse_args()
    if args.cmd == "init":
        cmd_init(args.project_dir, args.name, args.bid_date, bid_mode=args.bid_mode, target_pages=args.target_pages)
    elif args.cmd == "status":
        cmd_status(args.project_dir)
    elif args.cmd == "check":
        cmd_check(
            args.project_dir,
            dark_bid=args.dark_bid,
            forbidden_words=args.forbidden_words,
            allow_extra_tables=args.allow_extra_tables,
            output_path=args.output,
            target_pages=args.target_pages,
            strict=args.strict,
        )


if __name__ == "__main__":
    main()
