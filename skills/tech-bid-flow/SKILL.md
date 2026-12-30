---
name: tech-bid-flow
description: >-
  Use this skill when the user wants to run the end-to-end engineering technical bid (施工组织设计/技术标) workflow from tender inputs to final deliverable, resume an existing bid project from its checkpoint, integrate construction schedules and site layout plans into chapter drafting, or run PDCA review and revision loops. Coordinates tech-bid-outline (outlining), tech-bid-schedule (CPM schedule & Gantt/AOA network), tech-bid-layout (3-stage site layout & colored site plan), tech-bid-format (Word formatting), tech-bid-commitment (commitments), and tech-bid-review (final content & cross-file audit) with human confirmation gates.
---

# 技术标全流程总控（tech-bid-flow）

按工程技术标标准人机分工流程图推进整本标书编制，统筹 `tech-bid-outline`（列框架）、`tech-bid-schedule`（进度计划）、`tech-bid-layout`（平面布置）、`tech-bid-format`（调格式与物理审计）、`tech-bid-commitment`（独立承诺）与 `tech-bid-review`（定稿终审）全套七件套技能，确保全程口径统一、上下文不跑偏、PDCA 闭环可控。

## 核心原则

1. **开工先查态，防跑偏**：每次启动或跨会话续作，第一步运行 `python scripts/bid_flow_helper.py status "<项目目录>"`，并先读取项目根目录 `README.md` 与 `02_extracted/项目数据卡.md`，从当前真实阶段接续。
2. **三道硬闸门**：
   - **闸门一（框架确认）**：`tech-bid-outline` 交付框架并通过人工确认锁版前，**严禁撰写正文**。
   - **闸门二（计划/平布入卡）**：进度计划与施工总平面布置图未回填锁定进《项目数据卡.md》前，不臆造工期节点与临建数据；若用户明确指示先写其余章节，须显式保留 `[待插入图件]` 占位。
   - **闸门三（PDCA 审改确认）**：每轮 PDCA 先出分级问题清单，由用户确认修改范围后定点改稿并重跑机审与 Word 合成。
3. **上下文轻量化**：正文分章落盘至 `05_chapters/<两位序号>_<章名>.md`；每完成一个阶段或每批写完 2–3 章，立即更新项目根目录 `README.md` 并建议用户压缩或开启新会话清理上下文（如支持 `/compact` 的 Agent 可执行 `/compact`）。
4. **目标严守原文、创优只写争创（商务红线）**：质量、安全、工期、环保、文明施工等一切履约目标**严格按招标文件原文口径编写，严禁私自拔高任何目标**；凡招标文件未作强制要求的创建类目标（如优质工程、标准化工地、示范工地等），一律写为**“争创”**，严禁写“确保达到 / 全面达到 / 保证获得”。
5. **目标页数预设与开工主动确认（必问项）**：每次开始编制技术标前，**必须主动向用户确认目标总页数**：
   - 若招标文件对页数有明确上限或下限规定，严格遵循招标文件硬指标；
   - **若招标文件对页数无明确要求，默认推荐预设为：暗标按 `700` 页控制、明标按 `2000` 页控制**（用户可按项目实际微调）；确认后锁定写入《项目数据卡.md》与 `README.md`，并在阶段 3 按各章评分权重拆解每章目标页数与字数配额。

## 四阶段总控流程

### 阶段 0：建档或断点恢复
- **新项目启动**：先向用户确认明标/暗标及**目标总页数预设**（招标无要求时默认暗标 `700` 页、明标 `2000` 页），运行初始化脚本生成 7 个标准子目录（`01_inputs`～`07_output`）与初版 `README.md`：
  ```bash
  python scripts/bid_flow_helper.py init "<项目工作目录>" --name "<项目名称>" --bid-mode <dark|open> [--target-pages <页数>]
  ```
  引导用户将招标文件、清单、图纸、答疑放入 `01_inputs/`，并记录本次个性化微调要求。
- **既有项目续作**：运行 `status` 命令并读取 `README.md`，定位当前所处阶段与未完成事项。

### 阶段 1：调用 `tech-bid-outline` 生成与自查框架
- 读取并执行 `../tech-bid-outline/SKILL.md`（不重复复制其细则）。
- 产出落盘：`02_extracted/项目数据卡.md`、`03_outline/技术标框架大纲.md`、`03_outline/技术标框架大纲.docx`、`03_outline/框架自查报告.md`。
- 同步更新 `README.md`，在**【闸门一】**暂停等待用户批注或确认锁版；用户锁版后提示执行 `/compact`。

### 阶段 2：编制（或接入）进度计划与施工总平面布置
- **进度计划（`tech-bid-schedule`）**：若用户未直接提供成品计划，读取并调用 `../tech-bid-schedule/SKILL.md`，产出 `04_plans/` 下的横道图 PNG、双代号时标网络计划图 PNG（暗标纯黑白/明标彩色）、`进度计划表.md/.xlsx` 及 `项目数据卡_进度回填片段.md`；
- **平面布置（`tech-bid-layout`）**：若用户未直接提供成品总平图，读取并调用 `../tech-bid-layout/SKILL.md`，先核查招标/图纸是否提供底图，再产出 `04_plans/` 下的三阶段平面布置图 PNG（暗标纯黑白/明标彩色+由用户选定模型渲染的彩平图）、`临时用地面积表.md/.xlsx` 及 `项目数据卡_平布回填片段.md`；
- 若用户已自行做好计划/平布放入 `04_plans/`，直接提取其总工期、关键线路、阶段里程碑、劳动力/机械高峰值、临建三区与场地道路布置口径；
- 以上口径全部**回填并锁死进 `02_extracted/项目数据卡.md`**（同步更新 `README.md`）。

### 阶段 3：结合资料库分章成稿 + 合成初稿 Word
- 严格遵照 [chapter-writing-standards.md](./references/chapter-writing-standards.md) 分章撰写，每章独立写入 `05_chapters/<两位序号>_<章名>.md`：
  1. 每章开工前只读 `02_extracted/项目数据卡.md` 与该章大纲节选；
  2. 按需从用户技术标资料库（若用户提供了本地历史标书资料库目录）检索对应专业工艺片段，结合本项目清单与计划/平布参数重写，**严禁整本载入资料库**；
  3. 严守正文编号、特点/重点/难点多级标题样式、附表唯一复用及暗标脱敏约束；每完成 2–3 章更新 `README.md` 并建议 `/compact`。
  4. **高并发提速策略（大页数标书推荐，按宿主能力自适应）**：若当前 AI Agent 支持多子代理/工作流并发（例如 `run_workflow` 或并行 subagents），可用并发池按章并行撰写（常规管理章用轻量高速模型、核心技术章用主力模型）加速成稿；若当前宿主仅支持单线程对话，则按章逐批串行落盘至 `05_chapters/`，每写完 2–3 章刷新 `README.md` 断点即可平滑推进。任何标题层级、样式映射或版式微调均采用确定性 Python 脚本秒级后处理，不重跑大模型写稿。
- 全部章节完成后，按 [skill-handoff-contract.md](./references/skill-handoff-contract.md) 读取并调用 `../tech-bid-format/SKILL.md`（使用 `normalize_hierarchy.py`、`build_bid_docx.py` 与 `audit_bid_docx.py`）合成 `07_output/<项目名>-技术标初稿.docx` 并输出 `06_review/排版校验报告.md`。
- 若《评标办法前附表》还要求独立提交承诺文件（如综合部分/商务部分的《履职尽责承诺》《服务承诺》《优惠承诺》等），读取并调用 `../tech-bid-commitment/SKILL.md`，将承诺 Markdown 落盘至 `05_commitments/`、经 `audit_commitment.py` 机审后通过 `tech-bid-format --mode template --no-pagebreak-h1` 输出独立 `.docx` 至 `07_output/`。

### 阶段 4：PDCA 审改循环（直至定稿）
- 严格遵循 [pdca-review-guide.md](./references/pdca-review-guide.md) 推进：
  - **Plan**：以《项目数据卡.md》评分权重、暗标/废标红线与第八节微调口径为本轮验收基准。
  - **Do**：先执行自动化机审（暗标项目务必加 `--dark-bid`），输出 `06_review/PDCA机审报告.md`：
    ```bash
    python scripts/bid_flow_helper.py check "<项目工作目录>" --dark-bid --strict
    ```
    再切换“挑剔评委视角”逐条对照评分表核查，形成分级问题清单 `06_review/PDCA审改清单_vN.md`（P0 红线 / P1 扣分项 / P2 润色项）。
  - **Check（【闸门三】）**：将分级问题清单提交用户勾选或补充修改意见。
  - **Act**：仅定点修改用户确认章节对应的 `05_chapters/*.md` → 重跑 `check` 确认 P0 清零 → 调用 `tech-bid-format`（`build_bid_docx.py` 与 `audit_bid_docx.py`）重新合成 `.docx` 并核查 `06_review/排版校验报告.md` 中的分页、空行与超 1/3 空白页预警 → 同步更新 `README.md` 变更日志。
  - **终稿交付前独立终审门禁（第 5 环：`tech-bid-review`）**：定稿前读取并调用 `../tech-bid-review/SKILL.md`，对照招标文件、资信标、清单、图纸对 `07_output/<项目名>-技术标.docx` 执行 C1–C7 内容合规终审（采分点覆盖、45 项住建部禁限工艺、废止规范、工期单位与防拔高、暗标身份与 WPS 元数据、分包、安全员人数一致性、全文前后矛盾）及图表率统计，产出 `06_review/技术标定稿审核报告.md`（或 `.html`），与 `tech-bid-format` 的物理排版审计形成双检闭环，确认“致命/重大”项全部销项后方可交付。

## 参考资料与工具
- 分章成稿内容与口径规范：[chapter-writing-standards.md](./references/chapter-writing-standards.md)
- PDCA 审改循环与完稿评审手册：[pdca-review-guide.md](./references/pdca-review-guide.md)
- 七 Skill 协同接力契约：[skill-handoff-contract.md](./references/skill-handoff-contract.md)
- 工作台初始化、断点盘点与机审工具：[bid_flow_helper.py](./scripts/bid_flow_helper.py)
