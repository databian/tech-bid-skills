---
name: tech-bid-outline
description: >-
  Use this skill when the user wants to generate or review a technical bid (施工组织设计/技术标) outline from engineering bidding documents, BOQ, drawings, or addenda, extract technical scoring criteria into exact Level-1/Level-2 headings, create the locked Project Data Card (项目数据卡.md), or run an AI outline self-review before drafting. Can run standalone or as the outline phase of a multi-skill technical bid workflow.
---

# 技术标框架大纲编制（tech-bid-outline）

根据工程招标文件（及工程量清单、图纸、答疑文件）生成或复核技术标框架大纲，锁定项目硬指标口径，完成 AI 框架自查并交付人工确认。

## 协同边界与原则

1. **职责边界**：本 Skill 只负责「输入解析 → 项目数据卡 → 框架大纲生成/复核 → AI 框架自查 → 人工确认闸门」。**不在此阶段撰写正文**，**不做最终 Word 排版**（排版交由格式 Skill 处理，但本 Skill 产出的标题与附表标记必须满足其格式接口）。
2. **上下文控制铁律**：
   - 严禁将整本招标文件或范本全文直接读入对话上下文。
   - 必须先通过 [extract_bid_info.py](./scripts/extract_bid_info.py) 定向抽取评分表、前附表硬指标与附表表头，再基于轻量中间产物工作。
   - 框架交付并经人工确认后，提醒用户核心结果已落盘至《项目数据卡.md》与《技术标框架大纲.md》，建议使用 `/compact` 清理上下文后再进入写作或下一流程。
3. **项目微调与页数预设机制**：每次启动前**必须主动向用户确认**明标/暗标、目标总页数及个性化微调（特点/重点/难点条数、是否允许正文额外建表）。其中**目标总页数若招标文件无明确要求，默认推荐预设为：暗标按 `700` 页控制、明标按 `2000` 页控制**（招标有明确限制则严格按招标执行），经用户确认后显式锁定写入《项目数据卡.md》第一、八节。

## 标准执行步骤

### 步骤 1：确认作业模式与输入资料
- **开工先读总控**：若项目工作目录下已存在 `README.md`，先读取核对项目目标、已确认约定、红线与当前阶段；若是新项目，在完成资料盘点后同步初始化项目 `README.md`。
- **模式 A（从零建框架）**：依据招标文件、清单、图纸说明及答疑，全新生成一/二/三级标题框架。
- **模式 B（复核已有框架）**：用户已提供初稿或一二级标题（`.docx` 或 `.md`）时，**严禁擅自修改一级和二级标题**；若发现与评标办法存在字面差异，仅在《框架自查报告》中标注预警，待用户确认后再改。重点核查并补全/优化三级标题、评分点覆盖与跨章呼应。
- 向用户确认本项目的目标总页数（招标文件无明确要求时，主动按默认预设询问：**暗标按 `700` 页控制、明标按 `2000` 页控制**）及个性化微调要求（无微调则沿用默认基线）。

### 步骤 2：定向抽取招标与初稿信息
- **提取招标文件关键信息**（`.docx` 在 Windows/macOS/Linux 均直接秒级解析；老格式 `.doc` 自动转换依赖 **Windows 本机 Word/WPS COM**，macOS/Linux 环境请先用 LibreOffice `soffice --headless --convert-to docx` 或人工另存为 `.docx` 后再解析；若为 `.pdf` 且本地缺解析库，先按提示分段读取“投标人须知前附表”“评标办法前附表”“投标文件格式/附表”关键页，或请用户另存为 `.docx`）：
  ```bash
  python scripts/extract_bid_info.py bid "<招标文件路径>" -o "<项目工作目录>/02_extracted/招标关键信息摘录.md"
  ```
- **提取已有初稿标题树**（仅模式 B，或需参考同类范本结构时执行）：
  ```bash
  python scripts/extract_bid_info.py headings "<技术标docx路径>" --max-level 3 -o "<项目工作目录>/02_extracted/已有标题树.md"
  ```
- 如需参考同类工程的三级标题颗粒度，可用 `headings` 命令按需抽取用户模板库中对应专业范本（若用户提供了本地历史技术标模板库目录），严禁整文件读取含大体积图片的 `.docx`。

### 步骤 3：生成《项目数据卡.md》（唯一事实口径）
- 参照 [project-data-card-template.md](./references/project-data-card-template.md) 创建 `<项目工作目录>/02_extracted/项目数据卡.md`。
- 必须钉死以下口径，后续全书撰写严禁中途改口：
  1. 基本概况、质量/安全文明目标、暗标/明标与目标总页数（招标有要求按招标；无要求按用户确认的预设：暗标默认 `700` 页 / 明标默认 `2000` 页）；
  2. 工期安排与关键节点（进度计划未提供时标注 `[待人工提供后回填]`）；
  3. 主要工程量与核心分部分项清单；
  4. 危大及超危大工程初筛清单；
  5. 临建与总平面口径（总平图未提供时标注 `[待人工提供后回填]`）；
  6. 评标办法技术标评分权重表；
  7. 招标文件附表清单及**表头文字换行原样**；
  8. 本项目个性微调记录。

### 步骤 4：生成或复核《技术标框架大纲.md》并输出 Word 版
- 严格遵循 [title-rules-and-examples.md](./references/title-rules-and-examples.md) 生成 `<项目工作目录>/03_outline/技术标框架大纲.md`：
  - **一级标题（`#`）**：与评标办法前附表技术标“评分因素”**一字不差**；附表部分作为独立一级标题置于文末。
  - **二级标题（`##`）**：将对应“评分标准”整句按语义拆分，**原话照搬**（剔除 `(0-0.5)` 等分值括号）；多项并列内容逐项拆为二级标题。
  - **三级标题（`###`）**：按“通用条款拆解型 + 工程定制展开型 + 难点建议闭环型 + 附表呼应位”展开；第 1 章施工方案、第 2 章质量保证措施、第 3 章安全技术方案的核心分项必须前后呼应；“对施工难点有科学合理的建议”下的三级标题与第 1 章施工难点逐条闭环。
  - **格式接口规范**：所有 `#` / `##` / `###` 标题行保持纯文字，**严禁手打 `1.` / `1.1.` / `1.1.1.` 序号**（由 Word 样式自动编号生成），也不要在标题行夹带标签；分值、写作要点、特性条目预设（特点 4–6 / 重点 6–8 / 难点 2–4 条）、附表复用说明与分页提醒，统一用引用块 `> ` 写在标题下方。
- **套用模板输出 Word 版**：生成或修订 Markdown 大纲后，**必须运行 [render_outline_docx.py](./scripts/render_outline_docx.py) 套用模板（默认 [default-template.docx](./resources/default-template.docx) 或用户指定的项目模板）输出标准 Word 版《技术标框架大纲.docx》**，严格复用模板内置标题样式，严禁新建样式或手动修改段落格式：
  ```bash
  python scripts/render_outline_docx.py "<项目工作目录>/03_outline/技术标框架大纲.md" -o "<项目工作目录>/03_outline/技术标框架大纲.docx"
  ```

### 步骤 5：AI 框架自查（AI 审查框架）
- 切换“挑剔评标专家”视角，逐条核对 [outline-self-review-checklist.md](./references/outline-self-review-checklist.md)。
- 输出 `<项目工作目录>/03_outline/框架自查报告.md`（并在对话中给出简明结论清单），在交付前自行修复除模式 B 一二级标题外的所有遗漏与不一致问题。

### 步骤 6：人工确认闸门
- 暂停推进，明确请用户审阅《项目数据卡.md》与《技术标框架大纲》（含 `.docx` Word 版与 `.md` 源码）。
- 引导用户在框架文件中直接添加批注或提出调整意见；**未获用户确认锁版前，不得进入正文编写**。
- 框架交付或锁版后，**同步更新项目根目录 `README.md`**（最新状态、进度表与变更日志），并提示用户运行 `/compact` 释放上下文，准备接入进度计划与施工总平面布置图进入下一阶段。

## 参考资料
- 标题编制铁律、范例与默认基线参数：[title-rules-and-examples.md](./references/title-rules-and-examples.md)
- 《项目数据卡.md》标准模板：[project-data-card-template.md](./references/project-data-card-template.md)
- AI 框架自查核对清单：[outline-self-review-checklist.md](./references/outline-self-review-checklist.md)
- 招标信息与标题树抽取工具：[extract_bid_info.py](./scripts/extract_bid_info.py)
- 框架大纲 Word 模板渲染工具：[render_outline_docx.py](./scripts/render_outline_docx.py)
- 默认 Word 样式模板：[default-template.docx](./resources/default-template.docx)
