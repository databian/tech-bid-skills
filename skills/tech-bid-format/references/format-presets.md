# 排版模式、内置预设与 JSON 配置说明

`build_bid_docx.py` 支持 **`template`（模板原样模式）** 与 **`dark-bid`（暗标定制模式）** 两种核心模式，覆盖绝大多数工程技术标的明标与暗标交付需求。

---

## 一、两种工作模式对比

| 维度 | `template`（默认模板原样模式） | `dark-bid`（暗标定制模式） |
| :--- | :--- | :--- |
| 适用场景 | 常规明标、业主/公司指定固定 Word 样式模板 | 招标文件对字体、颜色、行距、空格、多级编号有强约束的暗标 |
| `styles.xml` / `numbering.xml` | **100% 字节原样保留**，绝不改动或新建样式 | 按 `--preset` 或 `--config` 重写 `Normal`、`heading 1..7` 与多级列表 |
| 段落内联属性 | 零内联字体/间距/缩进覆盖（仅插 `pageBreakBefore`） | 同步清理 `docDefaults` 与段落直接格式，杜绝加粗/斜体/彩色 |
| 页眉 / 页脚 / 页码 | 原样保留模板中的页眉页脚与分节定义 | 强制删除 `headerReference`/`footerReference` 及相关 XML 部件 |
| 文档属性（作者/公司） | 保留模板基础结构 | 清空 `core.xml` 与 `app.xml` 中的作者、修改者、公司、主管等字段 |
| 空格处理（`--strip-spaces`） | 默认保留（仅剥离 Markdown 强调符号） | `strict-dark` 默认清除半角/全角/NBSP/Tab 空格；常规暗标可选 |
| 图片色彩（`--ensure-bw-images`） | 保持原图色彩 | 默认开启：自动将彩色图转为 8 位灰度 PNG，确保 100% 黑白 |

---

## 二、内置暗标预设清单（`--preset`）

### 1. `strict-dark`（严苛暗标预设，适用于全黑零空格 1–7 级编号暗标）
对应典型严苛暗标条款（全违即 0 分）：
- **纸张与边距**：A4 纵向（`11906 × 16838 dxa`），上下 `3.0 cm`（`1701 dxa`），左右 `2.0 cm`（`1134 dxa`）；
- **字体与颜色**：全部采用 `宋体` 四号常规（`14 pt` / `sz=28`），全黑 `#000000`，禁止加粗、斜体、下划线、字符底纹；
- **行距与缩进**：固定行距 `25 pt`（`500 dxa`），段前段后 `0` 磅，禁止空行；正文左对齐 + 首行缩进 `2 字符`；标题左对齐 + `0` 缩进；
- **空格禁令**：`strip_spaces = true`，全文清除空格，且多级编号后缀设为 `suff=nothing`（序号后零空格、零制表符）；
- **7 级编号体系**：
  - 1 级：`chineseCountingThousand` → `%1、`（一、二、三、）
  - 2 级：`chineseCountingThousand` → `（%2）`（（一）（二））
  - 3 级：`decimal` → `%3.`（1. 2.）
  - 4 级：`decimal` → `（%4）`（（1）（2））
  - 5 级：`decimal` → `%5）`（1）2））
  - 6 级：`lowerLetter` → `%6.`（a. b.）
  - 7 级：`lowerLetter` → `%7)`（a) b)）
- **表格与插图**：黑色全边框居中表格，单元格五号（`10.5 pt` / `sz=21`）宋体全黑；插图居中、自动灰度化、行距 `auto` 防裁切。

### 2. `cn-standard-dark`（通用标准暗标预设）
适用于大多数常见暗标项目（未禁用空格、字体略放宽或采用 `1./1.1./1.1.1.`）：
- **纸张与边距**：A4 纵向，上下 `2.54 cm`、左右 `3.17 cm`（标准 A4 适度页边距）；
- **字体与颜色**：`宋体` 四号常规（`14 pt`），全黑 `#000000`，禁加粗/斜体/下划线/彩色；
- **行距与缩进**：固定行距 `24 pt`（`480 dxa`），正文首行缩进 `2 字符`，标题零缩进；
- **空格与脱敏**：`strip_spaces = false`（不粗暴删英文/数值间隙空格），删除页眉页脚与作者元数据，插图自动灰度化；
- **7 级编号体系**：`1.` → `1.1.` → `1.1.1.` → `（1）` → `1）` → `a.` → `a)`（`suff=nothing`）。

---

## 三、自定义 `--config <format.json>` Schema 与示例

当《项目数据卡.md》第八节给出特定项目的个性暗标格式要求（例如“统一仿宋四号、固定行距 28 磅、页边距 2.5cm”或自定义 1–7 级编号体系），将其写为 JSON 文件并通过 `--config` 传入，**未写明的字段自动继承 `--preset` 或默认基线**（若招标要求各级标题使用互不相同的独立字体/字号，请改用 `template` 模式直接套用预先配好样式的 Word 模板）。

```json
{
  "page_width_cm": 21.0,
  "page_height_cm": 29.7,
  "margin_top_cm": 3.0,
  "margin_bottom_cm": 3.0,
  "margin_left_cm": 2.0,
  "margin_right_cm": 2.0,
  "font_family": "宋体",
  "font_size_pt": 14.0,
  "table_font_size_pt": 10.5,
  "color": "000000",
  "line_spacing_pt": 25.0,
  "line_rule": "exact",
  "body_first_line_chars": 200,
  "strip_spaces": true,
  "remove_headers_footers": true,
  "scrub_metadata": true,
  "ensure_bw_images": true,
  "pagebreak_h1": true,
  "pagebreak_appendix": true,
  "levels": [
    {"numFmt": "chineseCountingThousand", "lvlText": "%1、", "suff": "nothing"},
    {"numFmt": "chineseCountingThousand", "lvlText": "（%2）", "suff": "nothing"},
    {"numFmt": "decimal", "lvlText": "%3.", "suff": "nothing"},
    {"numFmt": "decimal", "lvlText": "（%4）", "suff": "nothing"},
    {"numFmt": "decimal", "lvlText": "%5）", "suff": "nothing"},
    {"numFmt": "lowerLetter", "lvlText": "%6.", "suff": "nothing"},
    {"numFmt": "lowerLetter", "lvlText": "%7)", "suff": "nothing"}
  ]
}
```

### 字段说明
- `font_size_pt`：以磅（pt）为单位，脚本自动换算为 Word XML 半磅值（`int(pt * 2)`，如 `14.0 -> 28`，`10.5 -> 21`）。
- `line_spacing_pt` + `line_rule`：`line_rule` 支持 `"exact"`（固定值）或 `"atLeast"`（最小值），脚本换算为 twips（`int(pt * 20)`）。
- `levels`：长度不超过 7 的数组，依次映射 Word `heading 1`～`heading 7`；常用 `numFmt` 包括 `"decimal"`、`"chineseCountingThousand"`、`"lowerLetter"`、`"upperLetter"`。
- CLI 优先级：命令行显式参数（如 `--strip-spaces` / `--no-strip-spaces`、`--no-pagebreak-h1`）优先级高于 JSON 配置与预设默认值。
