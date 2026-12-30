---
name: tech-bid-review
description: >-
  Use this skill when auditing or reviewing a finalized engineering technical bid (施工组织设计/技术标定稿审核/暗标清标) against tender documents, BOQ, drawings, and credit/commercial files. Checks scoring criteria and L1/L2 heading coverage (C1), MOHURD banned/restricted technologies and outdated standards (C2), project overview/targets/duration units and anti-inflation compliance (C3), dark-bid identity leakage and OOXML/WPS metadata (C4), subcontracting compliance (C5), safety staff consistency with credit bid (C6), full-text internal consistency (C7), plus chart-to-page ratio statistics and structured Markdown/HTML audit reports.
---

# 技术标定稿审核（tech-bid-review）

对技术标定稿执行 **C1–C7 七项内容合规与跨文件一致性终审**，并统计**图表率**（辅助指标），产出可追溯的《技术标定稿审核报告》（Markdown / 单文件 HTML）与整改销项清单。

> **与 `tech-bid-format` 的分工协同**：
> - `tech-bid-format`（`audit_bid_docx.py`）负责**物理格式与排版暗标审计**（零空格、零空行、`<w:tab/>`、字体字号行距页边距、1–7 级自动编号、超 1/3 空白页预警）。
> - `tech-bid-review`（本技能）负责**定稿内容合规 + 跨文件一致性总审**（采分点覆盖、住建部 45 项禁限工艺、废止规范、目标口径与防擅自拔高、暗标身份与 WPS/Word 元数据清查、分包、资信标安全员人数核对、全文前后矛盾、图表率）。
> - 二者在 `tech-bid-flow` 阶段 4 共同构成终稿交付前的**双检闭环**。

## 一、输入与角色识别

| 角色 | 文件 | 是否必需 | 说明 |
|---|---|---|---|
| 技术标 | 施工组织设计 / 技术标 / 暗标 | 必需 | 审核对象，支持多册或含附图 |
| 招标文件 | 招标文件 / 评标办法 / 投标人须知 | 强烈建议 | 采分点、工期单位、目标、分包条款、暗标要求的唯一基准 |
| 资信标 | 资信标 / 商务标 / 拟派人员表 | 建议 | 核对安全管理人员岗位、人数、资格（暗标不得带人名） |
| 工程量清单 | 清单 / BOQ | 如有 | 核对工程特征、做法、材料与工艺描述 |
| 施工图纸 | 施工图 / 设计说明 | 如有 | 核对工程概况、结构形式、特殊工艺 |

角色按文件名自动识别；识别不准时通过 `extract_bid.py --roles '{"文件名":"技术标"}'` 指定。
支持 `.docx` / `.pdf` / `.xlsx` / `.txt` / `.md`；`.doc`、扫描版 PDF、图片图纸须先转换为可提取文本格式或 OCR。

## 二、标准审核流程

以下命令均在**本技能根目录**（或将 `scripts/` 替换为本技能 `scripts/` 实际路径）下执行，使用本机 `python`（Python 3.9+）。

### 步骤 1：确认项目口径（开工前必问，除非文件已明示）

1. **明标还是暗标**：暗标执行 C4 严格清查；明标仅做提示性检查。
2. **暗标白名单**：从招标文件提取「工程名称、建设地点、招标人」等允许出现的内容；用户可另提供白名单文件（每行一条）。
3. **招标文件关键基准**：总工期与单位（如“日历天”）、质量目标、安全目标、文明施工目标、是否允许分包。
4. **规则版本**：告知当前 `assets/rules.json` 版本号；如用户有本单位禁限工艺清单或地方规定，先追加到规则库再扫描。

### 步骤 2：抽取结构化文本

```bash
python scripts/extract_bid.py --dir "<资料目录>" --out "<工作目录>/extracted.json"
```

- PDF 优先使用 `pymupdf`，缺失时自动回退 `pdftotext`；
- DOCX 直接解析 OOXML，自动映射 `word/styles.xml`（兼容 Word/WPS 中文模板的数字 `styleId`）与中文暗标章节号，同时抽取**文档属性（`core.xml` / `app.xml` / WPS `custom.xml`）、页眉页脚、批注脚注、标题层级与表格行**。

### 步骤 2.5：统计图表率（辅助指标）

图表率 =（图片数量 + 表格数量）÷ 文件总页数，用于反映技术标图文充实度，不设违规等级、不计入 C1–C7 判定。

```bash
python scripts/calc_chart_rate.py --file "<技术标.docx>" --out "<工作目录>/chart_rate.json"
# 批量目录：--dir "<资料目录>"；可选 --unique-images（重复图片去重）、--exclude-header-footer（排除页眉页脚图片）
```

- DOCX 精确统计：图片 = 有效 `a:blip` + 有效 `v:imagedata`（按出现次数，空 VML 占位不计）；表格 = 全部 `w:tbl`（含嵌套）；页数 = `docProps/app.xml/Pages`（另报唯一图片文件数与顶层表格数供备选口径）。
- PDF 估算：页数取页面树（精确），图片按页内图像对象计，表格用 `pymupdf.find_tables()` 版面识别、跨页续表按 1 个计；有 Word 源文件时以 Word 为准。
- 详细口径与报告写法见 [chart-rate-guide.md](./references/chart-rate-guide.md)。

### 步骤 3：确定性规则初筛

```bash
python scripts/scan_bid.py --extracted "<工作目录>/extracted.json" \
  --dark-bid --allowlist "<白名单.txt>" --out "<工作目录>/findings.json"
```

也可直接传文件扫描：`--bid "<技术标.docx>" --tender "<招标文件.pdf>" --credit "<资信标.docx>"`。
脚本输出 `findings`（初筛问题）与 `auxiliary`（大纲、评标办法原文、规范编号、工期与目标摘录、防拔高命中、安全人员对照、主题证据），**只做不漏报的确定性初筛，不代表最终结论**。

### 步骤 4：深度复核（脚本之外必须由审核者完成）

逐项对照 [audit-checklist.md](./references/audit-checklist.md)，并结合 `findings.json` 的 `auxiliary` 字段完成 7 项复核：

1. **C1 采分点**：把招标文件评标办法的采分点逐条与技术标**一级、二级标题**比对，标出缺项、漏项、名称不符、顺序错乱；脚本仅做编号断档与字面初筛，不得据此断言“无缺项”。
2. **C2 禁限工艺与过时规范**：禁止类命中即整改；限制类结合限制条件与工程实际判断；否定语境（“严禁采用…”）核销；核实全部引用规范是否为现行版本，注意 GB 55 系列全文强制通用规范已接管旧标准强条。
3. **C3 概况、目标与防拔高**：
   - 核对工程名称、建设地点、规模、结构形式、总工期、开竣工日期、质量/安全/文明施工目标与招标文件一致；
   - **工期单位严格遵循招标文件原文口径**（如招标文件写“日历天”，全文不得写成“天”）；
   - **严禁擅自拔高目标**：检查 `C3-INFLATE` 告警，凡招标文件未强制要求的创优奖项、标化工地、示范工地或过苛指标（如“零轻伤/零违章”），一律写为**“争创 / 力争”**，不得擅自承诺“确保达到/保证获得”。
4. **C4 暗标身份**：对 `findings` 中全部命中逐条人工确认（含 `docProps/custom.xml` 的 WPS 指纹字段），并补充正则难覆盖的隐性身份（企业简称、特定业绩、专有工法名、企业标志图片、水印、字体特征）；详见 [dark-bid-guide.md](./references/dark-bid-guide.md)。
5. **C5 分包**：招标文件禁止分包时，全文不得出现分包名称、拟分包范围、分包管理、分包队伍等内容；“不进行分包”等否定表述可保留但需确认无歧义。
6. **C6 人员配备**：以资信标拟派**专职安全生产管理人员**为准，核对人数、岗位、C 证/注册安全工程师等资格；**暗标技术标只核对岗位、人数、资格，不得出现人名**。
7. **C7 前后矛盾**：按 [consistency-matrix.md](./references/consistency-matrix.md) 核对工期、建设目标、施工部署、施工顺序、进度节点、劳动力/材料/机械投入计划、平面布置之间的口径一致性；文字逻辑矛盾需通读判断，不能只依赖数值扫描。

### 步骤 5：生成报告并沉淀反馈

```bash
python scripts/make_report.py --findings "<工作目录>/findings.json" \
  --chart-rate "<工作目录>/chart_rate.json" \
  --out "<工作目录>/技术标定稿审核报告.md" --project "<项目名>" --dark-bid
# 需要发给同事传阅时改用 --html 输出单文件 HTML
```

在报告基础上补充：审核结论（可直接定稿 / 整改后复核 / 退回重编）、C1 采分点逐条对照表、人工复核结论、具体整改位置与替换文本。最后**主动询问用户**：本次是否有误报、漏报或新增内部规则？按 [iteration-guide.md](./references/iteration-guide.md) 入库并更新版本号与 `CHANGELOG.md`。

## 三、判定分级与处置

| 等级 | 含义 | 典型情形 | 处置 |
|---|---|---|---|
| 致命 | 直接导致废标 / 暗标判定违规 | 暗标出现公司名/人名、禁止类工艺、禁止分包却出现真实分包内容、工期不响应 | 必须修改，复核通过后方可定稿 |
| 重大 | 高风险扣分、商务风控隐患或重大不一致 | “日历天”写成“天”、目标低于招标要求或擅自拔高未写“争创”、过时规范、WPS/Word 文档属性泄密、人员数量不一致、工期自相矛盾 | 必须修改 |
| 一般 | 影响评审观感或存在扣分风险 | 一级/二级标题缺漏或编号断档、采分点表述不清 | 建议修改 |
| 提示 | 需人工确认，可能是误报 | 限制类工艺、否定语境、弱信号词、目录字面未命中 | 逐条核销并登记误报 |

## 四、防误报红线（务必遵守）

- **否定语境**：命中禁限工艺或分包词时，先看前后文是否为“严禁/不得/不采用/替代”等禁用说明，不可直接判违规。
- **白名单优先**：招标文件已明示的工程名称、建设地点、招标人名称允许出现，不得报为暗标泄密；但投标人注册地、企业业绩、项目经理姓名一律不得出现。
- **限制类 ≠ 禁止类**：限制类只在限定条件与范围内禁用，须列出限制条件请审核人结合工程实际判定。
- **暗标人名核对口径**：技术标与资信标比对安全管理人员时，比对的是岗位、人数、资格，不是姓名；技术标出现姓名本身就是 C4 致命问题。
- **全模式不截断 + 全文计数**：C4 暗标身份与 C5 分包已全量遍历全部模式（不再因首个命中截断），每模式汇报代表位置及全文总命中次数；定稿清标时须对照总次数在 Word 中逐处检索销项。
- **不得虚构依据**：引用规范废止信息、禁限目录条目时以 `assets/rules.json` 中登记的文件文号为准；新政策须联网核实住建部或国家标准全文公开系统后再入库。
- **图表率只作参考**：图表率 > 100% 或偏低均不构成违规，不得据此判定扣分或废标；PDF 版面识别的表格数须标注为估算值。

## 五、持续进化与协同

- **反馈入库**：收到用户意见后，按 [iteration-guide.md](./references/iteration-guide.md) 区分「规则词库 / 审核流程 / 报告格式 / 案例经验」，更新 `assets/rules.json` 或 `references/`，在 `CHANGELOG.md` 记录版本与原因。规则库改动无需改脚本，下次扫描立即生效。
- **协同闭环**：与 `tech-bid-outline`（大纲）、`tech-bid-schedule`（进度计划）、`tech-bid-layout`（平面布置）、`tech-bid-flow`（总控）、`tech-bid-format`（排版与物理暗标审计）、`tech-bid-commitment`（独立承诺，并列交付）组成工程技术标全流程七件套。

## 六、参考资源索引

| 资源 | 何时读取 |
|---|---|
| [audit-checklist.md](./references/audit-checklist.md) | 执行 7 项审核、需要细项判定标准与常见坑时 |
| [dark-bid-guide.md](./references/dark-bid-guide.md) | 暗标身份信息清查、白名单、WPS 元数据与误报排除 |
| [consistency-matrix.md](./references/consistency-matrix.md) | 核查前后矛盾、施工部署与人材机投入逻辑 |
| [iteration-guide.md](./references/iteration-guide.md) | 收到用户反馈、维护规则库与案例库 |
| [chart-rate-guide.md](./references/chart-rate-guide.md) | 计算图表率、图片/表格/页数统计口径、PDF 差异与报告写法 |
| [calc_chart_rate.py](./scripts/calc_chart_rate.py) | 一键统计 DOCX/PDF 的图片数、表格数、页数与图表率 |
| [rules.json](./assets/rules.json) | 禁限工艺两批 45 项全表、过时规范对照、身份词库、防拔高与分包规则 |
| [report-template.md](./assets/report-template.md) | 需要人工编写正式签发版审核报告 / 整改单时 |
