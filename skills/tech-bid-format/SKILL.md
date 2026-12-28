---
name: tech-bid-format
description: >-
  Use this skill when converting engineering technical bid (施工组织设计/技术标) Markdown chapters or drafts into formatted Word (.docx) documents, applying standard template styles without creating new styles, enforcing strict dark-bid (暗标) formatting rules via presets or JSON configs, normalizing 1-7 level heading hierarchies, or auditing Word outputs for pagination, blank pages (>1/3 blank), zero-space/zero-blank-line compliance, and header line breaks.
---

# 技术标格式排版与版面审计（tech-bid-format）

负责工程技术标 3-Skill 协同工作流的最后一环：**标题层级预规范化 → Word（`.docx`）排版合成 → XML 静态与 MS Word 真机排版审计**，将 `05_chapters/*.md`（或单文件 `.md`）稳定交付为符合招标要求的可提交 Word 文档，并输出 `06_review/排版校验报告.md`。

---

## 职责边界与核心铁律

1. **只管排版，不篡改工程内容**：严禁改写技术参数、工期数据或施工工艺正文；仅允许确定性的标题层级升格/降级清理、Markdown 残余符号剥离及按预设脱敏去空格。
2. **双模式严格隔离**：
   - **`template` 模式（默认/明标或标准模板）**：原样字节保留模板 `styles.xml` 与 `numbering.xml`，仅引用模板原生 `styleId`（`Normal`、`heading 1`–`7`、`Table Grid`、`表格`），**绝不新建样式，绝不写段落/字符内联覆盖**。
   - **`dark-bid` 模式（暗标定制）**：按内置预设（如 `strict-dark`、`cn-standard-dark`）或 `--config <format.json>` 统一重写样式表、多级列表、页边距，彻底清除页眉/页脚/页码、批注修订、身份元数据，按需清除全文空格并强转彩色插图为纯黑白灰度。
3. **仅按规则分页与表头保真**：仅在章首一级标题（第 1 章除外）、附表/附录标题或显式 `<!-- pagebreak -->` 前设置 `pageBreakBefore`；Markdown 表格单元格中的 `<br>` / `<br/>` 自动转为 Word 软换行 `<w:br/>`，100% 还原招标附表表头换行。

---

## 标准 4 步工作流

### 步骤 1：核对项目口径与判定排版模式
1. 若项目目录下存在 `README.md` 与 `02_extracted/项目数据卡.md`，先读取核对第一、七、八节格式口径与红线约束。
2. 判定工作模式：
   - 未触发暗标特殊排版覆盖时，使用 `--mode template`（默认自动加载 `../tech-bid-outline/resources/default-template.docx`，或通过 `--template` 指定项目专用模板）。
   - 若《项目数据卡.md》第八节明确了暗标字号/字体/行距/零空格/特定 1–7 级编号（如 `一、/（一）/1./（1）/1）/a./a)`），使用 `--mode dark-bid` 并选用对应 `--preset` 或 `--config <format.json>`（详见 [format-presets.md](./references/format-presets.md)）。

### 步骤 2：（按需）标题层级预规范化
若 `05_chapters/` 存在 `### 工程特点/施工重点/施工难点` 下散落的 `（n）`/`1）`/`一、` 或四级编号碰撞，先执行预览或原地规范化（幂等脚本，已规范章节零改动）：
```powershell
# 先预览改动统计（不写盘）
python scripts/normalize_hierarchy.py "<项目工作目录>/05_chapters" --dry-run

# 确认后原地规范化
python scripts/normalize_hierarchy.py "<项目工作目录>/05_chapters"
```

### 步骤 3：合成 Word（`.docx`）文档
```powershell
# 示例 A：模板原样模式（明标/标准模板）
python scripts/build_bid_docx.py `
  --chapters-dir "<项目工作目录>/05_chapters" `
  --mode template `
  --template "<模板docx路径，可选>" `
  -o "<项目工作目录>/07_output/<项目名>-技术标.docx"

# 示例 B：严苛暗标模式（内置 strict-dark 预设，宋体四号/固定行距25磅/零空格/1-7级暗标编号）
python scripts/build_bid_docx.py `
  --chapters-dir "<项目工作目录>/05_chapters" `
  --mode dark-bid `
  --preset strict-dark `
  -o "<项目工作目录>/07_output/<项目名>-技术标.docx"
```
- 仅输入单个合并 `.md` 文件时，将 `--chapters-dir` 替换为 `--input-md "<文件路径>"`。
- 暗标项目默认开启 `--ensure-bw-images`（自动将彩图转为纯黑灰度图）与 `--pagebreak-h1` / `--pagebreak-appendix`。

### 步骤 4：双层排版审计与闭环同步
运行 [audit_bid_docx.py](./scripts/audit_bid_docx.py) 执行 **Layer 1（纯 XML 静态全检）+ Layer 2（MS Word COM 真机分页/样式/超 1/3 空白页审计）**，结果输出至 `06_review/排版校验报告.md`（参照 [layout-audit-checklist.md](./references/layout-audit-checklist.md) 处置异常页）：
```powershell
# 暗标全量审计 + Word 真机分页与超 1/3 空白页核查
python scripts/audit_bid_docx.py "<项目工作目录>/07_output/<项目名>-技术标.docx" `
  --dark-bid --expect-spaces-zero --word-com `
  --sample-keywords "施工难点,施工方案" `
  -o "<项目工作目录>/06_review/排版校验报告.md"

# 模板原样模式回归审计（校验 styles.xml / numbering.xml 与模板字节一致）
python scripts/audit_bid_docx.py "<项目工作目录>/07_output/<项目名>-技术标.docx" `
  --template "<模板docx路径>" --word-com `
  -o "<项目工作目录>/06_review/排版校验报告.md"
```
> 若当前处于终端沙箱且本机 `Word.Application` COM 被权限拦截，请单条使用非沙箱模式重跑该审计命令。完成后立即同步更新项目根目录 `README.md` 的进度表与变更日志。

---

## 参考资料与脚本索引
- 双模式预设清单与 JSON 配置 Schema：[format-presets.md](./references/format-presets.md)
- 完稿版面审查与超 1/3 空白页处置手册：[layout-audit-checklist.md](./references/layout-audit-checklist.md)
- 1–7 级标题层级秒级规范化工具：[normalize_hierarchy.py](./scripts/normalize_hierarchy.py)
- 通用模板与暗标 Word 合成引擎：[build_bid_docx.py](./scripts/build_bid_docx.py)
- XML 静态 + Word COM 真机审计工具：[audit_bid_docx.py](./scripts/audit_bid_docx.py)
