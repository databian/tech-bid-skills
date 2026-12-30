# Engineering Tech-Bid Skills（工程技术标编制与审核七件套 Agent Skills）

一套面向**工程类招投标（施工组织设计 / EPC 总承包技术标 / 进度计划图与双代号时标网络图 / 三阶段总平面布置图与彩平图 / 独立承诺文件 / 定稿终审清标）**的 AI Agent 全流程协同技能包，遵循开放的 **Agent Skills (`SKILL.md`)** 规范与 **Antigravity / Claude Code Plugin** 结构，可被 Antigravity、Claude Code、Codex、Cursor、Windsurf、OpenCode 等主流 AI Agent 一键安装与调用。

---

## 一、包含的 7 个核心 Skill

| Skill 名称 | 核心定位 | 关键能力与自带脚本 |
| :--- | :--- | :--- |
| **`tech-bid-flow`** | 全流程总控编排 | 串联大纲 → 开工目标页数确认（招标无要求时默认**暗标 700 页 / 明标 2000 页**）→ 进度与总平接入 → 分章并发成稿 → Word 排版 → PDCA 审改 → 终稿双检门禁与断点续跑（`bid_flow_helper.py`） |
| **`tech-bid-outline`** | 技术标框架大纲 | 抽取招标文件评标办法前附表，一级标题一字不差映射评分项、二级标题逐条细化，生成锁定事实的《项目数据卡》与套用样式的 Word 大纲（`extract_bid_info.py`、`render_outline_docx.py`） |
| **`tech-bid-schedule`** | 施工进度计划编制与出图 | 按招标要求或“开标日+15天顺延避节假日”推算开工日，运行 CPM 关键路径法并强制单起点/单终点校验（自动归口悬空非关键尾工作至预验收/联合调试前），识别跨季窗口，输出全宋体大字号 300 DPI **横道图 PNG + 双代号时标网络计划图 PNG + 计划表（MD/XLSX）**，支持暗标纯黑白（`schedule_engine.py`、`render_schedule.py`） |
| **`tech-bid-layout`** | 施工总平面布置与彩平图 | 自动核查招标/图纸是否提供底图（有则脱敏叠绘、无则自绘），强制校验房建 6 大必含要素（大门、场内道路、指北针、围挡、大型机械含塔吊覆盖圆、图例），输出全宋体大字号 300 DPI **基础/主体/装饰三阶段 PNG**（暗标纯黑白 0 彩色像素；明标彩色 + 生成前由用户选定内置模型或 GPT 模型渲染的高颜值**彩平图**二次叠宋体图框）与临时用地面积表（`layout_engine.py`、`render_layout.py`、`compose_color_plan.py`） |
| **`tech-bid-format`** | 模板/暗标 Word 排版与物理审计 | 支持 `template`（零破坏原样复用模板样式）与 `dark-bid`（内置 `strict-dark` 严苛暗标预设：宋体四号、固定行距 25 磅、1–7 级暗标编号、零空格、零空行、黑白灰图、清零身份元数据），内置 XML 合规与层级规范脚本（`normalize_hierarchy.py`、`build_bid_docx.py`、`audit_bid_docx.py`） |
| **`tech-bid-commitment`** | 独立承诺文件编制 | 按评标办法前附表编制《履职尽责承诺》《服务承诺》《优惠承诺》等独立 Word 文件；严守**最低风险底线**（不私自拔高招标目标、非强制创优一律写“争创”、罚款金额与时限严格对齐招标文件原文、禁止单向吃亏条款），内置机审脚本（`audit_commitment.py`） |
| **`tech-bid-review`** | 定稿内容合规与跨文件终审 | 覆盖 **C1–C7 七项定稿审核**（采分点与标题结构、住建部第一/二批 45 项禁限工艺与废止规范、工期“日历天/天”口径与防擅自拔高目标、暗标身份词及 Word/WPS `custom.xml` 指纹清查、分包条款、资信标安全管理人员人数核对、全文前后矛盾）+ **图表率统计**，输出 Markdown / 单文件 HTML 终审报告（`extract_bid.py`、`calc_chart_rate.py`、`scan_bid.py`、`make_report.py`） |

### 全流程协同工作流

```mermaid
flowchart LR
    A["招标文件 / 清单 / 图纸 / 资信标"] --> B["tech-bid-outline<br/>大纲 + 项目数据卡 + 页数预设确认"]
    B -->|人工确认框架| S["tech-bid-schedule<br/>横道图 + 双代号时标网络图 + 计划表"]
    B -->|人工确认框架| L["tech-bid-layout<br/>三阶段平面图 + 彩平图 + 临建表"]
    S -->|里程碑/跨季回填数据卡| C["tech-bid-flow<br/>分章成稿 + PDCA审改"]
    L -->|临建/机械参数回填数据卡| C
    C --> D["tech-bid-format<br/>模板/暗标 Word 合成与物理审计"]
    D --> F["tech-bid-review<br/>技术标 C1-C7 终审 + 图表率"]
    A --> F
    F -->|致命/重大清零| G1["技术标终稿交付"]

    A --> E["tech-bid-commitment<br/>履职尽责/服务等独立承诺 + 专项机审"]
    E -->|调用 tech-bid-format 模板成稿| G2["独立承诺文件交付（并列终稿）"]
```

---

## 二、如何安装给你的 AI Agent 使用

### 方式 1：一行命令一键安装（推荐，支持 Claude Code / Codex / Cursor / Antigravity / Windsurf 等）

已发布至 GitHub 公开仓库 [`databian/tech-bid-skills`](https://github.com/databian/tech-bid-skills)，运行以下命令即可一键安装（需本机 Node.js ≥ 22.20；若 Node 版本偏低或离线环境，请改用方式 2/3）：

```bash
npx skills add databian/tech-bid-skills
```

### 方式 2：作为 Antigravity 插件整体安装

将本仓库整个目录克隆或解压至 Antigravity 插件目录即可作为一个完整插件启用：

- **Windows**：`%USERPROFILE%\.gemini\config\plugins\tech-bid-skills\`
- **macOS / Linux**：`~/.gemini/config/plugins/tech-bid-skills/`

### 方式 3：作为独立 Skills 放入任意项目或全局目录

将本仓库 `skills/` 下的 7 个文件夹复制到对应 Agent 的 skills 目录即可自动发现：

- **项目级通用目录**：`<你的工作区>/.agents/skills/`（或 `.claude/skills/`、`.cursor/skills/`）
- **Antigravity 全局目录**：`~/.gemini/config/skills/`
- **Claude Code 全局目录**：`~/.claude/skills/`
- **Codex 全局目录**：`~/.codex/skills/`

---

## 三、运行环境与跨平台说明

- **Python 3.9+**（Windows / macOS / Linux 通用；全部脚本统一 `utf-8-sig` 读写，兼容带 BOM 文件）
- **核心必装依赖**：`lxml` 与 `Pillow`（支撑 Word XML 排版合成、暗标审计与 300 DPI 工程进度/总平出图）；
- **可选扩展依赖**：
  - `openpyxl`：导出进度计划表与临时用地面积表 `.xlsx`；
  - `pymupdf`（推荐，兼容 `pdfplumber` / `pypdf` 或系统 `pdftotext`）：直接抽取/审阅 PDF 招标文件与技术标、统计 PDF 图表率、将 PDF 总平底图转 PNG。

```bash
pip install lxml pillow
# 可选：导出 Excel 计划/临建表 & 解析 PDF 招标文件/底图
pip install openpyxl pymupdf
```

- **中文字体要求（跨平台出图）**：`render_schedule.py`、`render_layout.py`、`compose_color_plan.py` 会自动探测 Windows/macOS/Linux 常见宋体与 Noto CJK 字体；若在精简 Linux 容器中缺少中文字体，脚本会明确提示而非静默乱码，可安装 `fonts-noto-cjk` 或通过 `--font /path/to/songti.ttf` 指定字体。
- **Windows 专属能力与 macOS/Linux 降级**：
  - 老格式 `.doc` 自动转 `.docx`（`extract_bid_info.py`）与 Word 实页数/空白页扫描（`audit_bid_docx.py --word-com`）依赖 Windows 本机 Word/WPS COM；
  - macOS / Linux 用户请先使用 LibreOffice（`soffice --headless --convert-to docx`）或手动另存为 `.docx`，排版审计自动执行纯 XML 层校验（零空格、零空行、零 Tab、黑白图、1–7 级编号与身份元数据）。
- **无特定宿主工具自动降级**：`tech-bid-flow` / `tech-bid-layout` 在不支持并发工作流、`/compact`、内置生图模型或 `agent-cast` 的 Agent 宿主中，均已提供串行分章、原生 `OPENAI_API_KEY` 直连或高清彩色工程图降级方案，开箱可跑。

---

## 四、快速上手提示词示例

安装完成后，直接在你的 Agent 对话框里这样说即可触发对应技能：

1. **生成技术标框架大纲（Word 版）**：
   > “请用 `tech-bid-outline` 解析这个目录下的招标文件，生成技术标大纲（套用模板输出 Word）和项目数据卡。”
2. **编制施工进度计划三件套**：
   > “请用 `tech-bid-schedule` 根据招标总工期和开标日期推算开工日，生成施工进度横道图、双代号时标网络计划图（暗标黑白/明标彩色）和进度计划表。”
3. **绘制三阶段施工总平面布置图与彩平图**：
   > “请用 `tech-bid-layout` 先检查图纸有没有总平底图，绘制基础/主体/装饰三阶段施工总平面布置图和临时用地面积表；明标时请先让我选生图模型再出彩平图。”
4. **启动全流程技术标编制**：
   > “请用 `tech-bid-flow` 启动本项目施工组织设计编制，先和我确认明/暗标与目标页数预设，再分阶段推进。”
5. **Markdown 转严苛暗标 Word 并做物理合规审计**：
   > “请用 `tech-bid-format` 把这几个章节 Markdown 按 `strict-dark` 暗标规则合成 Word，并跑一遍零空格、零空行、零身份元数据校验。”
6. **编制低风险独立承诺文件**：
   > “请用 `tech-bid-commitment` 对照招标文件评标办法前附表和专用合同条件，起草《履职尽责承诺》和《服务承诺》，严格按招标最低要求与原文罚款金额编写，不私自拔高目标。”
7. **技术标终稿 C1–C7 全项定稿审核与图表率统计**：
   > “请用 `tech-bid-review` 对这份技术标终稿对照招标文件和资信标做暗标定稿审核，排查禁限工艺、废止规范、暗标身份与 WPS 元数据、分包、前后矛盾，并输出带图表率的 Markdown 与 HTML 审核报告。”

---

## 五、核心内置铁律（开箱即享）

- **开工目标页数主动确认**：每次开编前主动与用户锁定页数；招标文件无要求时默认 **暗标按 700 页控制、明标按 2000 页控制**。
- **唯一事实数据源**：所有规模、工期、开竣工日期、季节性窗口、临建面积与机械参数全部从进度/平布脚本回填锁死在《项目数据卡》，杜绝前后章节数据打架。
- **工程专业出图全宋体大字号**：横道图、双代号时标网络图（单起点/单终点/波浪线/垂直虚箭线）与三阶段平面图（6 大必含要素）统一宋体大字号、舒适横版比例，暗标严格 0 彩色像素。
- **目标绝不私自拔高**：非招标文件强制要求的创优奖项/标化工地一律自动写作“争创”，`tech-bid-commitment` 与 `tech-bid-review` 双重拦截擅自拔高目标。
- **物理 + 内容双检闭环**：`tech-bid-format` 严审物理格式（零空格、零空行、1–7 级编号、黑白灰图、空白页），`tech-bid-review` 严审内容合规（45 项住建部禁限目录、废止规范、WPS `custom.xml` 硬件指纹、资信标人数一致性、分包与前后矛盾）。

## License

MIT
