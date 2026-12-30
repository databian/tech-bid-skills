# 持续进化与反馈入库规范

本技能设计为「规则库 + 流程 + 案例经验」三层可迭代结构。每次审标沉淀的新意见都要入库，避免同一问题反复出现。

## 一、反馈分类与落点

| 用户反馈类型 | 落点 | 是否需改脚本 |
|---|---|---|
| 新增禁限工艺、过时规范、地方加严要求 | `assets/rules.json` 的 `banned_technologies` / `outdated_standards` | 否，立即生效 |
| 新增暗标词（公司简称、人名模式、地名、自称） | `assets/rules.json` → `identity` | 否，立即生效 |
| 误报（命中不该报的内容） | 若属白名单 → 用户白名单文件；若属关键词过宽 → 收窄关键词或扩充 `GENERIC_META`；若属否定语境 → 扩充 `NEGATION_RE` | 少数情况需改脚本 |
| 漏报（没查出真实问题） | 先补关键词/规则，再补 `references/` 中的核查要点；若需新算法，在 `scan_bid.py` 新增 `check_cN_*` 函数并在 `run()` 注册 | 视情况 |
| 报告格式/字段调整 | `scripts/make_report.py` 与 `assets/report-template.md` | 是 |
| 审核口径、判定等级、单位口径变化 | `SKILL.md` 与 `references/audit-checklist.md` | 否 |
| 典型踩坑案例（须脱敏项目与单位名） | `CHANGELOG.md` + 规则备注 | 否 |

## 二、每次审核结束时的固定动作

1. 主动询问：“本次审核有无误报、漏报，或本单位/本地区新增的禁限工艺与暗标要求？”
2. 将确认后的变更写入对应文件；**禁止凭猜测入库**，新政策须核实官方来源（住建部公告、国家标准全文公开系统、招标文件原文）。
3. 递增 `assets/rules.json` 的 `version` 和 `updated`，在 `CHANGELOG.md` 顶部追加条目（日期、版本、变更类型、具体内容、脱敏案例）。
4. 复跑一次扫描验证规则 JSON 语法和扫描结果无异常：`python scripts/scan_bid.py --bid "<测试标书.docx>" --out "<临时目录>/findings.json"`。
5. 同步更新至团队仓库或开源技能包，确保全组规则版本一致。

## 三、规则条目格式（追加到 `banned_technologies`）

```json
{
  "id": "B3-01",
  "batch": "自定义/地方",
  "category": "禁止",
  "type": "施工工艺",
  "domain": "通用",
  "name": "工艺标准名称",
  "keywords": ["关键词1", "关键词2"],
  "limit": "限制类填写限制条件和范围，禁止类可省略",
  "alternative": "可替代工艺/设备/材料"
}
```

- `keywords` 要兼顾全称与常见简称，但**不要过宽**（如不要只写“脚手架”“焊接”）。
- `category` 仅取 `禁止` 或 `限制`；禁止类命中判致命，限制类命中判重大并需人工复核。

## 四、案例库格式（追加到 `CHANGELOG.md`）

```markdown
### v1.x.x | YYYY-MM-DD | 案例：某房建/市政工程项目（脱敏）
- 现象：技术标将工期写成“180天”（招标要求“180日历天”），且安全管理人员人数与资信标差 1 人。
- 根因：套用旧项目模板，未做全文口径统一。
- 规则/流程调整：……
```

## 五、分享与团队同步

- **单机/项目级安装**：将本技能目录放置于工作区 `.agents/skills/tech-bid-review/`（或对应 Agent 全局 skills 目录），即可被 Antigravity、Claude Code、Codex、Cursor 等自动发现。
- **团队统一规则**：随团队 Git 仓库或 `npx skills add` 统一分发 `tech-bid-skills` 技能包；每次 `rules.json` 升版后提醒成员拉取更新，审核报告中的“规则版本”字段可用于核对全员是否使用同一版规则。
