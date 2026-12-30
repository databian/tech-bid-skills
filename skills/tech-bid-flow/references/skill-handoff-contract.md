# 7-Skill 协同接力棒契约（outline ↔ schedule/layout ↔ flow ↔ commitment ↔ format ↔ review）

为保证 `tech-bid-outline`（列框架）、`tech-bid-schedule`（进度计划）、`tech-bid-layout`（平面布置）、`tech-bid-flow`（总控）、`tech-bid-commitment`（独立承诺）、`tech-bid-format`（调格式与物理暗标审计）与 `tech-bid-review`（定稿内容终审）各自精简独立又能无缝衔接，七方共同遵守以下文件夹、文件名与文件格式契约。

---

## 一、标准项目工作目录结构

```text
<项目工作目录>/
├── README.md                    # [总控] 项目唯一进度与红线总控（遵循 GEMINI.md 规范）
├── 01_inputs/                   # [人] 招标文件、工程量清单、图纸/地勘、答疑补遗
├── 02_extracted/                # [outline → flow] 定向抽取与唯一事实口径
│   ├── 招标关键信息摘录.md
│   └── 项目数据卡.md            # ★ 全流程唯一事实口径（含第八节个性格式覆盖规则）
├── 03_outline/                  # [outline → flow] 锁定版框架与自查报告
│   ├── 技术标框架大纲.md        # 纯净标题树（无手打序号）+ > 引用说明块
│   ├── 技术标框架大纲.docx      # 套用模板原生样式的框架 Word 版
│   └── 框架自查报告.md
├── 04_plans/                    # [schedule / layout / 人 → flow] 进度计划与施工总平面布置产物
│   ├── 施工进度计划横道图（明标彩色/暗标黑白）.png
│   ├── 双代号时标网络计划图（明标彩色/暗标黑白）.png
│   ├── 进度计划表.md / .xlsx & 项目数据卡_进度回填片段.md
│   ├── 基础/主体/装饰阶段施工总平面布置图（明标彩色/暗标黑白/彩平图）.png
│   └── 临时用地面积表.md / .xlsx & 项目数据卡_平布回填片段.md
├── 05_chapters/                 # [flow → format] 分章定稿 Markdown（按两位数前缀排序）
│   ├── 01_<第一章名>.md
│   ├── 02_<第二章名>.md
│   └── ...
├── 05_commitments/              # [commitment → format] 独立承诺文件 Markdown（明/暗标与正文隔离）
│   ├── 01_<承诺一>.md
│   └── 02_<承诺二>.md
├── 06_review/                   # [flow / format / review] PDCA 审查、排版校验与定稿终审产物
│   ├── PDCA机审报告.md
│   ├── PDCA审改清单_v1.md
│   ├── 排版校验报告.md
│   ├── 技术标定稿审核报告.md    # [review] C1-C7 终审报告（可另出 .html 传阅版）
│   └── chart_rate.json          # [review] 图表率辅助统计
└── 07_output/                   # [format] 最终可交付 Word (.docx)
    └── <项目名>-技术标.docx
```

---

## 二、阶段间接力契约

### 1. `tech-bid-outline` → `tech-bid-schedule` / `tech-bid-layout` → `tech-bid-flow`
- **交付条件**：通过【闸门一：人工确认框架】，且目标总页数（招标无要求时默认暗标 `700` 页 / 明标 `2000` 页）与 `README.md` 已确认锁版。
- **阶段 2 计划与总平接力**：
  - `tech-bid-schedule`（`../tech-bid-schedule/SKILL.md`）：输出 `04_plans/` 下的横道图 PNG、双代号时标网络计划图 PNG、进度计划表及 `项目数据卡_进度回填片段.md`；
  - `tech-bid-layout`（`../tech-bid-layout/SKILL.md`）：先查底图再输出 `04_plans/` 下的三阶段平面布置图 PNG（暗标纯黑白 / 明标彩色 + 用户选定模型渲染的彩平图）、临时用地面积表及 `项目数据卡_平布回填片段.md`；
  - 将两份回填片段锁死进 `02_extracted/项目数据卡.md` 后，进入 `tech-bid-flow` 阶段 3 分章成稿。

### 2. `tech-bid-flow` → `tech-bid-format`
- **输入格式约定（`05_chapters/*.md`）**：
  1. 文件名以两位数字开头（`01_`、`02_`……），按字典序即全书章节顺序；
  2. 所有 `#` / `##` / `###` / `####` 标题行保持**纯文本、零手打序号**，由 `tech-bid-format` 根据模板或《项目数据卡.md》第八节规则统一套用样式与自动编号；
  3. 仅在章首一级标题前或附表前插入显式分页标记（例如独立一行 `<!-- pagebreak -->`），其余位置不插分页符，严禁连续空行；
  4. 图表/附表插入位采用显式标记（如 `<!-- table: 附表一 -->` 或标准 Markdown 表格 / `![图题](相对路径)`），交由 `tech-bid-format` 按模板表格样式居中渲染。
- **排版配置源**：优先读取《项目数据卡.md》第一、七、八节（明标/暗标规则、字体行距、编号体系、页边距、禁加粗/零空格/零空行等），未覆盖项沿用默认模板样式（`tech-bid-outline/resources/default-template.docx` 或用户指定的项目 `.docx` 模板）。
- **标准调用入口（`../tech-bid-format/SKILL.md`）**：
  1. 层级预处理：`python scripts/normalize_hierarchy.py "<项目目录>/05_chapters"`
  2. Word 合成：`python scripts/build_bid_docx.py --chapters-dir "<项目目录>/05_chapters" --mode <template|dark-bid> [--preset strict-dark] -o "<项目目录>/07_output/<项目名>-技术标.docx"`
  3. 排版审计：`python scripts/audit_bid_docx.py "<项目目录>/07_output/<项目名>-技术标.docx" [--dark-bid --expect-spaces-zero] [--word-com] -o "<项目目录>/06_review/排版校验报告.md"`
- **下游交付物**：`07_output/<项目名>-技术标.docx` 及 `06_review/排版校验报告.md`（核查多余空行、分页合规、暗标禁令及超 1/3 空白页预警）。

### 3. `tech-bid-commitment` → `tech-bid-format`（与技术标终稿并列交付，不进入 `tech-bid-review`）
- **适用场景**：评标办法前附表要求提交独立承诺文件（如《履职尽责承诺》《服务承诺》《优惠承诺》等）。
- **输入与产出**：源文件按两位数前缀落盘至 `05_commitments/*.md`（与技术暗标 `05_chapters/` 严格隔离），经 `tech-bid-commitment/scripts/audit_commitment.py` 专项机审零报错后，调用 `tech-bid-format/scripts/build_bid_docx.py --input-md ... --mode template --no-pagebreak-h1` 输出独立 `.docx` 至 `07_output/<项目名>-<承诺名>.docx`，**直接作为独立终稿与技术标并列交付（无需走 `tech-bid-review` 技术标终审）**。

### 4. `tech-bid-format` → `tech-bid-review`（终稿双检闭环）
- **分工边界**：
  - `tech-bid-format`（`audit_bid_docx.py`）：负责**物理排版与格式暗标**（零空格、零空行、`<w:tab/>`、字体字号行距页边距、1–7 级多级编号、超 1/3 空白页）。
  - `tech-bid-review`（`extract_bid.py` + `calc_chart_rate.py` + `scan_bid.py` + `make_report.py`）：负责**定稿内容合规与跨文件一致性终审**（C1 采分点与标题结构、C2 45 项住建部禁限工艺与废止规范、C3 概况/工期单位/防拔高目标、C4 暗标身份词与 Word/WPS 元数据、C5 分包条款、C6 安全员与资信标人数一致性、C7 全文前后矛盾、图表率统计）。
- **标准调用入口（`../tech-bid-review/SKILL.md`）**：
  1. 文本抽取：`python scripts/extract_bid.py --out "<项目目录>/06_review/extracted.json" "<项目目录>/07_output/<项目名>-技术标.docx" "<招标文件>"`
  2. 图表率统计：`python scripts/calc_chart_rate.py --file "<项目目录>/07_output/<项目名>-技术标.docx" --out "<项目目录>/06_review/chart_rate.json"`
  3. 规则初筛：`python scripts/scan_bid.py --extracted "<项目目录>/06_review/extracted.json" --dark-bid --out "<项目目录>/06_review/findings.json"`
  4. 生成报告：`python scripts/make_report.py --findings "<项目目录>/06_review/findings.json" --chart-rate "<项目目录>/06_review/chart_rate.json" --out "<项目目录>/06_review/技术标定稿审核报告.md" --project "<项目名>" --dark-bid`
