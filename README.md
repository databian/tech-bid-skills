# Engineering Tech-Bid Skills（工程技术标编制四件套 Agent Skills）

一套面向**工程类招投标（施工组织设计 / EPC 总承包技术标 / 独立承诺文件）**的 AI Agent 协同技能包，遵循开放的 **Agent Skills (`SKILL.md`)** 规范与 **Antigravity / Claude Code Plugin** 结构，可被 Antigravity、Claude Code、Codex、Cursor、Windsurf、OpenCode 等主流 AI Agent 一键安装与调用。

---

## 一、包含的 4 个核心 Skill

| Skill 名称 | 核心定位 | 关键能力与自带脚本 |
| :--- | :--- | :--- |
| **`tech-bid-flow`** | 全流程总控编排 | 串联大纲 → 数据卡锁定 → 进度/总平接入 → 分章并发成稿 → Word 排版 → PDCA 审改闭环与断点续跑（`bid_flow_helper.py`） |
| **`tech-bid-outline`** | 技术标框架大纲 | 抽取招标文件评标办法前附表，一级标题一字不差映射评分项、二级标题逐条细化，生成锁定事实的《项目数据卡》与套用样式的 Word 大纲（`extract_bid_info.py`、`render_outline_docx.py`） |
| **`tech-bid-format`** | 模板/暗标 Word 排版与审计 | 支持 `template`（零破坏原样复用模板样式）与 `dark-bid`（内置 `strict-dark` 严苛暗标预设：宋体四号、固定行距 25 磅、1–7 级暗标编号、零空格、零空行、黑白灰图、清零身份元数据），内置 XML 合规与层级规范脚本（`normalize_hierarchy.py`、`build_bid_docx.py`、`audit_bid_docx.py`） |
| **`tech-bid-commitment`** | 独立承诺文件编制 | 按评标办法前附表编制《履职尽责承诺》《服务承诺》《优惠承诺》等独立 Word 文件；严守**最低风险底线**（不私自拔高招标目标、非强制创优一律写“争创”、罚款金额与时限严格对齐招标文件原文、禁止单向吃亏条款），内置机审脚本（`audit_commitment.py`） |

### 协同工作流

```mermaid
flowchart LR
    A[招标文件 / 清单 / 图纸] --> B[tech-bid-outline<br/>大纲 + 项目数据卡]
    B -->|人工确认框架| C[tech-bid-flow<br/>分章成稿 + PDCA审改]
    C --> D[tech-bid-format<br/>模板/暗标 Word 合成与审计]
    A --> E[tech-bid-commitment<br/>履职尽责/服务等独立承诺]
    E --> D
```

---

## 二、如何安装给你的 AI Agent 使用

### 方式 1：一行命令一键安装（推荐，支持 Claude Code / Codex / Cursor / Antigravity / Windsurf 等）

已发布至 GitHub 公开仓库 [`databian/tech-bid-skills`](https://github.com/databian/tech-bid-skills)，运行以下命令即可一键安装：

```bash
npx skills add databian/tech-bid-skills
```

### 方式 2：作为 Antigravity 插件整体安装

将本仓库整个目录克隆或解压至 Antigravity 插件目录即可作为一个完整插件启用：

- **Windows**：`%USERPROFILE%\.gemini\config\plugins\tech-bid-skills\`
- **macOS / Linux**：`~/.gemini/config/plugins/tech-bid-skills/`

### 方式 3：作为独立 Skills 放入任意项目或全局目录

将本仓库 `skills/` 下的 4 个文件夹复制到对应 Agent 的 skills 目录即可自动发现：

- **项目级通用目录**：`<你的工作区>/.agents/skills/`（或 `.claude/skills/`、`.cursor/skills/`）
- **Antigravity 全局目录**：`~/.gemini/config/skills/`
- **Claude Code 全局目录**：`~/.claude/skills/`
- **Codex 全局目录**：`~/.codex/skills/`

---

## 三、运行环境要求

- **Python 3.9+**
- 部分 Word/图片处理脚本使用 `lxml` 与 `Pillow`（其余文本解析、审计与 XML 校验均使用 Python 标准库）：

```bash
pip install lxml pillow
```

---

## 四、快速上手提示词示例

安装完成后，直接在你的 Agent 对话框里这样说即可触发对应技能：

1. **生成技术标框架大纲（Word 版）**：
   > “请用 `tech-bid-outline` 解析这个目录下的招标文件，生成技术标大纲（套用模板输出 Word）和项目数据卡。”
2. **启动全流程技术标编制**：
   > “请用 `tech-bid-flow` 启动本项目施工组织设计编制，总页数目标 XXX 页，按暗标要求推进。”
3. **Markdown 转严苛暗标 Word 并做合规机审**：
   > “请用 `tech-bid-format` 把这几个章节 Markdown 按 `strict-dark` 暗标规则合成 Word，并跑一遍零空格、零空行、零身份元数据校验。”
4. **编制低风险独立承诺文件**：
   > “请用 `tech-bid-commitment` 对照招标文件评标办法前附表和专用合同条件，起草《履职尽责承诺》和《服务承诺》，严格按招标最低要求与原文罚款金额编写，不私自拔高目标。”

---

## 五、核心内置铁律（开箱即享）

- **唯一事实数据源**：所有规模、工期、质量/安全目标与资源参数统一锁死在《项目数据卡》，杜绝前后章节数据打架。
- **目标绝不私自拔高**：非招标文件强制要求的创优奖项/标化工地一律自动写作“争创”。
- **暗标零容忍机审**：自动核查零空格、零空行、零加粗斜体彩色、零页眉页脚页码目录封面、1–7 级多级列表规范及文档属性身份脱敏。
- **商务风控底线**：独立承诺文件严禁自创超合同罚款与单向吃亏条款。

## License

MIT
