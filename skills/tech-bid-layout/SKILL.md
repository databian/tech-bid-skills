---
name: tech-bid-layout
description: >-
  Use this skill when planning, validating, or rendering engineering construction site layout plans (施工总平面布置图) for technical bids (施工组织设计/EPC技术标). Checks whether tender/drawing inputs include a base site plan (overlaying on it when present, or generating from scratch when absent), enforces mandatory building site elements (gates, internal roads, north arrow, perimeter fence, major machinery with crane coverage radii, legend), outputs 3-stage PNGs (foundation/structure/decoration) in strict B&W for dark bids or color + AI colored site plan (彩平图) for open bids with explicit user choice between built-in image generator and GPT image model, plus temporary facility area tables and Project Data Card sync snippets.
---

# 工程施工总平面布置（tech-bid-layout）

专用于工程投标技术标（施工组织设计 / EPC 总承包）的**施工总平面布置规划、合规校验与高清 PNG 出图**，与 `tech-bid-outline`、`tech-bid-schedule`、`tech-bid-flow`、`tech-bid-format`、`tech-bid-review` 协同，保证平面图、临时用地面积表、机械参数表与标书正文 100% 一致、零前后矛盾。

## 核心铁律

1. **先查底图，有则叠绘、无则自绘**：开工前先检查招标文件与施工图纸中是否提供了总平面图/红线图；若已提供，以原图作为底图进行脱敏叠绘（`--base-image`）；若未提供，根据《项目数据卡》场地尺寸与建筑轮廓规范自绘。
2. **房建三阶段标准交付（仅输出 PNG）**：房建类项目默认输出**基础阶段、主体阶段、装饰阶段**三张 300 DPI 高清 PNG 平面布置图（全图统一宋体、大字号易读、舒适横版比例 `1.52:1`）；市政/农田水利等线性或片区工程按项目实际切分为驻地场站与导行阶段。
3. **房建 6 大必含要素零缺项**：每张平面布置图必须清晰标示——**大门（配洗车池）、场内道路（≥4m 消防环道）、指北针、封闭围挡、大型施工机械（含塔吊回转半径/汽车吊/施工电梯）、规范图例**；并建议配齐三区分离（办公/生活/生产）、总配电房、消防水池与比例尺。
4. **暗标纯黑白、明标双态输出（先选模型再出彩平图）**：
   - **暗标模式（`--dark-bid`）**：仅输出纯黑白高清工程图 PNG（0 彩色像素、全常规宋体无加粗、支持通过 `base_mask_rects` 指定归一化坐标遮盖原底图设计院签章与身份信息、零企业与人员身份信息），**严禁输出彩平图**。
   - **明标模式**：先输出精准彩色高清工程图三阶段平面布置图 PNG；在渲染**彩平图**前，**必须先询问用户选用哪种生图方案**：
     1. **内置生图模型**（当前宿主支持 `image-generator` / Nano Banana 时，零配置直接基于精准参考底图生成）；
     2. **GPT 图像模型**（通过 `compose_color_plan.py gpt-render` 配置 `OPENAI_API_KEY` 直连 `gpt-image-1`，或在安装了 `agent-cast` 的宿主中协同本机 GPT/Codex 助手）；
     3. **双模型各出一版对比择优**（内置生图模型出一版 + GPT 图像模型出一版，由用户挑选最满意的一版）；
     4. **跨宿主无生图引擎降级**：若当前宿主既无 `image-generator` 也未配置 `OPENAI_API_KEY` / `agent-cast`，直接交付高清彩色工程图三阶段 PNG，并提示用户可自行用参考底图生成彩平底图后再运行 `compose_color_plan.py overlay` 叠框。
   - 无论采用哪种模型生成的彩平底图，最终必须经过 `compose_color_plan.py overlay` **二次叠加清晰大号宋体图框、建筑/临建/大门精确标牌、单行标题、同源旋转指北针、比例尺与右侧规范图例**，彻底杜绝 AI 生图文字乱码！

## 标准五步编制流程

### 步骤 1：核查招标文件与图纸底图
1. 检查 `01_inputs/` 或用户指定目录，确认是否已有平面布置图 / 总平图（PNG / JPG / PDF）；
2. 从招标文件或 `02_extracted/项目数据卡.md` 摘取：项目名称、明/暗标口径、场地红线尺寸（或用地面积）、拟建建筑栋数/层数/轮廓、周边市政道路方位及拟配大型施工机械（塔吊型号及臂长、施工电梯数量等）。

### 步骤 2：构建三阶段平面布置模型 `layout_model.json`
参照 [assets/layout_templates.json](./assets/layout_templates.json) 与 [references/layout-rules.md](./references/layout-rules.md) 编写 `04_plans/layout_model.json`：
- 统一采用真实米制坐标，保证基础/主体/装饰三阶段**建筑轮廓、围挡、大门、场内环道像素级对齐不漂移**；
- 仅在各阶段切换阶段性要素（基础：基坑支护+汽车吊；主体：塔吊覆盖圆+施工电梯+泵车；装饰：拆塔吊保留施工电梯+装饰材料库/砂浆罐）。

### 步骤 3：合规校验与数据表/数据卡回填导出
```bash
python scripts/layout_engine.py \
  --model "<项目目录>/04_plans/layout_model.json" \
  --out-dir "<项目目录>/04_plans" --strict
```
产出文件：
- `layout_validated.json`（校验 6 大必含要素、消防车道宽度、群塔间距防碰撞）；
- `临时用地面积表.md` & `临时用地面积表.xlsx`（可直接插进技术标正文）；
- `项目数据卡_平布回填片段.md`（回填锁死《项目数据卡.md》）。

### 步骤 4：渲染三阶段高清工程平面布置图（PNG）
```bash
# 暗标纯黑白模式（Linux/无宋体系统可通过 --font 指定中文字体路径）
python scripts/render_layout.py \
  --validated "<项目目录>/04_plans/layout_validated.json" \
  --out-dir "<项目目录>/04_plans" --dark-bid [--base-image "<原总平图>"] [--font "<中文字体路径>"]

# 明标彩色模式
python scripts/render_layout.py \
  --validated "<项目目录>/04_plans/layout_validated.json" \
  --out-dir "<项目目录>/04_plans" [--base-image "<原总平图>"] [--font "<中文字体路径>"]
```
生成后必须使用图像查看工具肉眼复核三张 PNG：确认 6 大要素齐全、宋体字清晰无叠字、暗标纯黑白无身份词。

### 步骤 5：明标专属 —— 渲染彩平图（生成前必须让用户选用模型）
仅当项目为**明标**时触发：
1. 先导出纯净场地图区作为图生图参考底图（不含外框和图例，确保空间比例不漂移）：
   ```bash
   python scripts/render_layout.py \
     --validated "<项目目录>/04_plans/layout_validated.json" \
     --out-dir "<项目目录>/04_plans/color_refs" --clean-map-only
   ```
2. **向用户明确询问选用哪个生图引擎**（内置生图模型 / GPT 图像模型 / 两个各出一版对比），以及需要渲染哪几个阶段（默认主体阶段，或基础/主体/装饰三阶段全渲）；
3. 按用户选择调用对应引擎生成彩平底图：
   - **内置生图模型**：调用 `image-generator` 子代理，传入 `color_refs/<阶段>施工总平面布置图（彩平底图参考）.png` 与 [references/layout-rules.md](./references/layout-rules.md) 中的标准正投影彩平 Prompt（生成速度最快，约 20–40 秒）；
   - **GPT 图像模型**：优先通过 `agent-cast` 的 `work` 场景派活给本机 `codex`（原生内置 GPT 图像生成工具，无需另配 `OPENAI_API_KEY`；若已配 `OPENAI_API_KEY` 也可直接执行 `python scripts/compose_color_plan.py gpt-render --ref "<参考底图>" --out "<gpt彩平底图>" --stage-name "<阶段名>"`）；
4. **二次叠加清晰宋体图框、指北针、比例尺与图例**：
   ```bash
   python scripts/compose_color_plan.py overlay \
     --validated "<项目目录>/04_plans/layout_validated.json" \
     --stage structure \
     --color-bg "<选定彩平底图.png>" \
     --out "<项目目录>/04_plans/<阶段>施工总平面布置图（彩平图）.png"
   ```
5. 肉眼视觉复核最终彩平图 PNG，确认文字清晰、建筑与塔吊布局准确后交付至 `04_plans/`。

## 参考资源
- JSON 字段规范、校验标准与彩平图 Prompt 模板：[references/layout-rules.md](./references/layout-rules.md)
- 房建三阶段与线性工程标准要素模板：[assets/layout_templates.json](./assets/layout_templates.json)
