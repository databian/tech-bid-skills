# tech-bid-skills

工程类技术标（施工组织设计 / EPC 技术标）AI Agent 全流程协同技能包，覆盖**大纲 → 进度图 → 平面图 → 写作 → 排版 → 承诺 → 终审** 7 个环节，兼容 Antigravity、Claude Code、Codex、Cursor 等主流 Agent。

## 包含的 7 个 Skill

| Skill | 做什么 |
| :--- | :--- |
| **`tech-bid-flow`** | 全流程总控：开工确认页数预设（默认暗标 700 页 / 明标 2000 页）、串联各环节与断点续跑 |
| **`tech-bid-outline`** | 解析招标文件，一级标题原样映射评分项，生成《项目数据卡》与套样式 Word 大纲 |
| **`tech-bid-schedule`** | 推算开工日、CPM 拓扑校验，输出宋体 300 DPI **横道图 + 双代号时标网络图 PNG + 计划表** |
| **`tech-bid-layout`** | 有底图叠绘 / 无底图自绘，输出 **基础/主体/装饰三阶段 PNG**（明标支持选模型出彩平图）与临建表 |
| **`tech-bid-format`** | Markdown 转 Word，支持模板原样复用与严苛暗标（零空格、零空行、1–7 级编号、黑白图、清元数据） |
| **`tech-bid-commitment`** | 编制《履职尽责承诺》《服务承诺》等独立文件，严守招标最低要求与原文罚则，不拔高目标 |
| **`tech-bid-review`** | 定稿终审（C1–C7：评分项、45 项禁限工艺、废止规范、暗标身份/WPS 元数据、前后矛盾）+ 图表率 |

## 协同流程

```mermaid
flowchart LR
    A["招标文件 / 清单 / 图纸"] --> B["tech-bid-outline<br/>大纲 + 数据卡"]
    B --> S["tech-bid-schedule<br/>进度计划图"]
    B --> L["tech-bid-layout<br/>三阶段平面图"]
    S --> C["tech-bid-flow<br/>分章成稿与审改"]
    L --> C
    C --> D["tech-bid-format<br/>Word 排版审计"]
    D --> F["tech-bid-review<br/>C1-C7 终审"]
    F --> G1["技术标终稿"]

    A --> E["tech-bid-commitment<br/>独立承诺文件"]
    E --> G2["承诺文件终稿（并列交付）"]
```

## 安装

**方式 1：一键安装（推荐，需 Node.js ≥ 22.20）**

```bash
npx skills add databian/tech-bid-skills
```

**方式 2：手动安装**

- **作为插件**：克隆本仓库到 `~/.gemini/config/plugins/tech-bid-skills/`（Antigravity）或按 Claude Code 插件加载。
- **作为独立 Skills**：复制 `skills/` 下的 7 个目录到项目的 `.agents/skills/`（或 `~/.claude/skills/`、`~/.codex/skills/`、`~/.gemini/config/skills/`）。

## 环境依赖

- **Python 3.9+**，安装核心与可选依赖：
  ```bash
  pip install lxml pillow          # 必装：Word 排版与 PNG 出图
  pip install openpyxl pymupdf     # 可选：导出 Excel 与解析 PDF
  ```
- **跨平台提示**：Linux 无中文字体时可安装 `fonts-noto-cjk` 或传 `--font`；`.doc` 自动转 `.docx` 及 Word 实页数校验仅限 Windows，macOS/Linux 请先转为 `.docx`。

## 常用触发示例

- “用 `tech-bid-outline` 解析这个招标文件，生成 Word 大纲和项目数据卡。”
- “用 `tech-bid-schedule` 根据总工期和开标日，出横道图、双代号时标网络图和计划表。”
- “用 `tech-bid-layout` 画基础/主体/装饰三阶段平面布置图（暗标黑白 / 明标出彩平图前先让我选模型）。”
- “用 `tech-bid-flow` 启动本项目技术标编制，先确认明/暗标和目标页数。”
- “用 `tech-bid-format` 按严苛暗标规则把章节 Markdown 合成 Word 并做合规检查。”
- “用 `tech-bid-commitment` 按评标办法起草低风险的《履职尽责承诺》和《服务承诺》。”
- “用 `tech-bid-review` 对技术标终稿做 C1–C7 定稿审核并统计图表率。”

## License

MIT
