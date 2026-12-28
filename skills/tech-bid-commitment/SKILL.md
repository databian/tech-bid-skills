---
name: tech-bid-commitment
description: >-
  Use this skill when drafting, reviewing, or packaging standalone engineering bidding commitment documents (承诺文件), such as 履职尽责承诺, 服务承诺, 优惠承诺, 质量/安全/工期/售后保修/农民工工资/周边协调/合理化建议 commitments extracted from the tender 评标办法前附表. Enforces verbatim scoring headings, bidder-perspective practical measures, strict non-inflated targets (writing 争创 for non-mandated awards), tiered self-penalty clauses, and independent Word (.docx) delivery via tech-bid-format.
---

# 工程投标承诺文件编制（tech-bid-commitment）

站在投标人实战视角，依据招标文件《评标办法前附表》（并可按需结合用户提供的本地历史承诺素材库），快速、合规地编制各类独立承诺文件（如《履职尽责承诺》《服务承诺》《优惠承诺》等），并联动 `tech-bid-format` 套用技术标 Word 模板输出独立可提交 `.docx` 文件。

---

## 四条不可违背的编制铁律

1. **标题抄原话、逐条不漏项**：评委对照《评标办法前附表》逐项打分，一级/二级标题必须直接复述招标文件评分要求原文，严禁自行合并、改写或遗漏任何一项承诺要求。
2. **目标严守招标原文、未要求创建目标一律写“争创”（商务风控红线）**：质量标准、安全目标、总工期、缺陷责任期及法定保修期必须与招标文件及《项目数据卡.md》原文**严格一致**，严禁私自拔高（例如招标要求“合格”不写“确保优良/优良率≥85%”，招标要求“不发生人员伤亡”不写“轻伤率 0‰”）；凡招标文件未强制要求的创优、标化工地、示范工地等创建目标，**一律写作“争创……”**，不得写“确保达到/全面达到”。
3. **承诺必须有措施、有约束力、有法律兜底**：每条承诺必须落到具体岗位、时间节点、动作与量化指标；凡评分标准出现“违约处罚/自罚措施”字样的，**必须写明档位自洽的分级违约金金额**；文末必须保留“按招标文件和依法签订的合同承担责任，不以本承诺减轻或替代原有合同义务”兜底声明，避免与合同冲突或擅自放弃法定权利。
4. **明暗标严格分流、独立成册**：
   - **明标综合部分**（最常见，如“综合部分：履职尽责承诺 / 服务承诺”）：独立成文件，带 `致：<招标人全称>` 抬头与正式落款（`特此承诺！`、`投标人（盖章）：`、`法定代表人或其委托代理人（签字）：`、`日期：    年    月    日` 留空待签），调用 `tech-bid-format` 的 `--mode template --no-pagebreak-h1` 套用技术标模板输出 `.docx`。
   - **暗标部分**（仅当招标明确将承诺纳入暗标时）：全文脱敏（禁用公司名、人名、企业标识，不留单位落款），调用 `tech-bid-format --mode dark-bid` 输出。

---

## 标准 6 步编制流程

### 步骤 1：定向摘录承诺评分条款与项目口径
1. 先读取项目根目录 `README.md` 与 `02_extracted/项目数据卡.md`（若已建档）；从招标文件《评标办法前附表》（尤其是“综合部分/商务部分/其他评审”）及《投标文件格式》中**原样摘录**所有需要提交的承诺名称、分值、细则及招标人全称、工期、质量、安全、缺陷责任期与保修期口径。
2. 确认需要拆分为几份独立文件（例如本项拆为《履职尽责承诺》和《服务承诺》两份独立文件），以及明标/暗标属性。

### 步骤 2：映射 12 类主题并确定文件形态
- 对照 [commitment-types-and-scoring-map.md](./references/commitment-types-and-scoring-map.md) 的「评分点 → 12 类承诺对照表」，确认每份承诺文件归属的主题类别、必含要素与形态（单条款响应式五段式 vs 整册成套式）。

### 步骤 3：按需查阅本地 79 份承诺素材库（严禁整库灌入）
- 参照 [commitment-library-index.md](./references/commitment-library-index.md)，若用户本地有历史承诺素材库，仅从对应主题目录抽选 **2–3 份同类型项目**（房建 / EPC / 园区 / 高标准农田）横向借鉴措施颗粒度与句式，严禁将整库读入上下文。

### 步骤 4：结合本项目实况搭骨架、填实质措施
- Markdown 源文件统一落盘至 `<项目工作目录>/05_commitments/<两位序号>_<承诺名>.md`：
  - 所有 `#` / `##` / `###` 标题保持**纯净零手打序号**（由 Word 模板样式自动编号），标题文字紧贴评分条款原文；
  - 实质措施必须紧密结合本项目《项目数据卡.md》的真实规模、工区/片区划分、监理标段、农时/季节、资源配置与难点痛点，彻底去模板化。

### 步骤 5：补全分级自罚条款并运行承诺专用机审
- 参照 [penalty-and-phrasing-library.md](./references/penalty-and-phrasing-library.md) 补齐分事项自罚违约金档位（同一标书内不同承诺文件的处罚金额须前后自洽）、合同责任兜底语及留空落款。
- 运行 [audit_commitment.py](./scripts/audit_commitment.py) 执行全项机审（必查：评分关键词覆盖、自罚金额存在性、**防拔高目标/创优写争创**、旧项目名串味拦截、手打序号与明暗标落款检查）：
  ```powershell
  python scripts/audit_commitment.py "<项目工作目录>/05_commitments/02_服务承诺.md" `
    --tenderer "<招标人全称>" `
    --required-topics "工程质量保障,安全文明施工,工期保障,售后保修,降低发包人" `
    -o "<项目工作目录>/06_review/承诺机审报告_服务承诺.md"
  ```

### 步骤 6：套用技术标模板输出独立 Word 并闭环归档
- 调用 `../tech-bid-format/scripts/build_bid_docx.py` 输出独立 `.docx`（明标推荐 `--mode template --no-pagebreak-h1`，严格复用技术标模板原生样式不新建样式）：
  ```powershell
  python ../tech-bid-format/scripts/build_bid_docx.py `
    --input-md "<项目工作目录>/05_commitments/01_履职尽责承诺.md" `
    --mode template --no-pagebreak-h1 `
    -o "<项目工作目录>/07_output/<项目名>-履职尽责承诺.docx"
  ```
- 运行 `tech-bid-format/scripts/audit_bid_docx.py` 校验模板字节一致性与分页版面，同步更新项目根目录 `README.md`；项目定稿后可归档至用户自定义的历史承诺素材库持续复用。

---

## 参考资料与工具索引
- 12 类承诺主题写法、评分对照表与法定口径：[commitment-types-and-scoring-map.md](./references/commitment-types-and-scoring-map.md)
- 自罚（违约金）分档库、句式库与 13 条避坑清单：[penalty-and-phrasing-library.md](./references/penalty-and-phrasing-library.md)
- 本地 79 份历史承诺素材库检索与归档指南：[commitment-library-index.md](./references/commitment-library-index.md)
- 承诺文件专用机审工具：[audit_commitment.py](./scripts/audit_commitment.py)


---

## 商务风控底线（最低要求与原文罚款对齐）

- **严守招标文件最低要求**：若招标文件合同条款已明确在岗天数、请假审批权限、人员更换时限、保修响应时限等具体数值，承诺内容**不得单方面加严**（如不得私自提高考勤天数、缩短法定撤换/响应周期、承诺免费赠送或无限垫资）。
- **罚款金额与比例严格对齐原文**：承诺文件中涉及违约金、罚款金额或扣款比例时，**招标文件写多少就写多少**；招标文件未设具体金额的，仅写“按招标文件及合同约定承担违约责任”，严禁自创高于合同的罚款金额，严禁出现“就高不就低”“按最有利于发包人原则执行”等单向吃亏表述。
