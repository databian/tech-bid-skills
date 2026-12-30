---
name: tech-bid-schedule
description: >-
  Use this skill when creating, verifying, or rendering engineering construction schedules (施工进度计划) for technical bids (施工组织设计/EPC技术标). Extracts tender duration and mandatory milestones, calculates holiday-adjusted start dates (default bid-open + 15 days), runs deterministic CPM calculation with strict single-start and single-end topology validation (auto-closing dangling non-critical tails before pre-acceptance or joint commissioning), detects seasonal construction windows, and outputs Gantt charts (PNG), time-scaled double-code AOA network diagrams (双代号时标网络图 PNG, supporting color or strict dark-bid B&W), Markdown/Excel schedule tables, and Project Data Card sync snippets.
---

# 工程施工进度计划编制（tech-bid-schedule）

专用于工程投标技术标（施工组织设计 / EPC 总承包）的**进度计划编制、CPM 精确校核与三件套自动出图**，与 `tech-bid-outline`、`tech-bid-flow`、`tech-bid-format`、`tech-bid-review` 无缝衔接，保证进度计划图、表与正文数据 100% 同源、零前后矛盾。

## 核心铁律（不可违背）

1. **只画双代号时标网络图**：网络计划图统一输出符合《工程网络计划技术规程》JGJ/T 121-2015 的**双代号时标网络计划图（PNG）**，带顶部双重时间坐标轴（公历年月 + 累计日历天）、关键线路双实线高亮、自由时差波浪线与垂直逻辑虚箭线。
2. **严格单起点、单终点**：网络图**只能有一个开始节点 ①、一个结束节点 Ⓝ**，严禁出现多个结束节点或悬空尾部；当非关键工作没有明确紧后工作时，**必须将其尾部连接到「工程预验收」或「联合调试」之前**（脚本 `--auto-close` 可自动归口并留痕）。
3. **工期单位严守招标原文**：招标文件写“日历天”则图、表、数据卡全文均写“日历天”，严禁混写成“天”；含首尾口径满足 `计划竣工日期 = 计划开工日期 + 总工期 - 1 天`。
4. **AI 排逻辑 + Python 算死日期**：严禁手算日期与时差；一律先编写结构化 `schedule_model.json`，交由 `scripts/schedule_engine.py` 执行 CPM 正逆推算与拓扑校验，再由 `scripts/render_schedule.py` 高清渲染三件套。
5. **暗标纯黑白无身份**：暗标项目必须传 `--dark-bid`，全图强制纯黑白/灰度（零彩色像素）、无公司名称/编制人/图签水印。

## 标准五步编制流程

### 步骤 1：摘取招标文件进度硬指标
从招标文件（或已锁定的 `02_extracted/项目数据卡.md`）中优先摘出以下信息：
- **总工期及单位**（如 `365日历天`）；
- **明确开工日期**（如有）或**开标日期**（如无明确开工日期）；
- **招标强制里程碑节点**（如“某年某月某日前主体封顶”“开工后第 180 日历天具备通水条件”等）；
- **项目业态与工程范围**（房建 / 市政道路管网 / 高标准农田与水利 / 通用 EPC）及明/暗标要求。

### 步骤 2：确定计划开工日期
- 招标文件已明确开工日期 → 严格采用招标原文日期；
- 招标文件未明确开工日期 → 按 **开标日期后推 15 日历天左右，自动顺延避开法定节假日与周末**（由 `schedule_engine.py` 读取 `assets/holidays_cn.json` 自动计算并写明依据）。

### 步骤 3：先推关键线路，再完善非关键工作
参照 [assets/templates.json](./assets/templates.json) 中的业态骨架与 [references/schedule-rules.md](./references/schedule-rules.md) 编写 `schedule_model.json`：
1. **先搭建主关键线路骨架**：根据工程量、结构特点与强制节点分配持续时间，确保关键线路累计持续时间 **精确等于招标总工期**；
2. **合理配置可选收尾/起头工作**：按需纳入标准可选工作项——`施工准备`、`联合调试`、`工程预验收`、`工程验收`；
3. **挂接全部非关键工作**：围绕主关键线路搭接各配套专业与穿插工序；对于无明确后续依赖的非关键工作，将其紧后工作归口连接至 `联合调试` 或 `工程预验收` 之前，杜绝多终点与悬空尾节点。

### 步骤 4：CPM 精确计算、拓扑校验与导出计划表
在技能根目录执行（或在项目工作目录指定脚本绝对路径）：

```bash
python scripts/schedule_engine.py \
  --model "<项目目录>/04_plans/schedule_model.json" \
  --out-dir "<项目目录>/04_plans" \
  --auto-close --strict [--dark-bid]
```

产出文件：
- `computed_schedule.json`：含全部工序 `ES/EF/LS/LF/TF/FF`、关键线路与跨季窗口；
- `进度计划表.md`：标准 Markdown 表格（可直接嵌入技术标正文，供 `tech-bid-format` 渲染）；
- `进度计划表.xlsx`：供人工复核与微调的 Excel 表格；
- `项目数据卡_进度回填片段.md`：含总工期、开竣工日期、主关键线路、跨越冬雨季/春节窗口，用于一键回填锁死《项目数据卡.md》。

> 若校验报 `[错误]`（如总工期差值不为 0、强制里程碑超期或存在环路），必须先修正 `schedule_model.json` 并重跑至零错误。

### 步骤 5：高清出图（横道图 + 双代号时标网络图）与视觉验收
```bash
python scripts/render_schedule.py \
  --computed "<项目目录>/04_plans/computed_schedule.json" \
  --out-dir "<项目目录>/04_plans" \
  [--dark-bid] [--prefix "<项目简称>"]
```

产出两张 300 DPI 高清 PNG 图件（全图统一宋体、大字号高可读、A4/A3 舒适横版比例，顶部单行标题，工期与开竣工日期及图例置于图框下方）：
1. `施工进度计划横道图（明标彩色 / 暗标黑白）.png`
2. `双代号时标网络计划图（明标彩色 / 暗标黑白）.png`

**必须执行视觉自检**：生成后用图像查看工具读取两张 PNG，肉眼确认：① 仅有一个起点 ① 和一个终点 Ⓝ；② 关键线路连续贯通、波浪线与垂直虚箭线清晰；③ 中文工作名称与工期数字无重叠、无截断；④ 暗标图完全为纯黑白且无任何身份信息。

## 与全流程套件衔接
- **上游输入**：`tech-bid-outline` 产出的 `02_extracted/项目数据卡.md` 或招标文件；
- **下游交付**：将 `04_plans/` 下的两张 PNG 图件、`进度计划表.md` 及 `项目数据卡_进度回填片段.md` 交回 `tech-bid-flow` 阶段 2，回填锁定《项目数据卡.md》后再展开分章成稿。

## 参考资源
- JSON 模型字段与编制细则：[references/schedule-rules.md](./references/schedule-rules.md)
- 中国法定节假日与春节窗口表：[assets/holidays_cn.json](./assets/holidays_cn.json)
- 四大工程业态标准骨架库：[assets/templates.json](./assets/templates.json)
