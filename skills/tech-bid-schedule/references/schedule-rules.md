# 工程进度计划编制细则与模型字段规范

## 一、`schedule_model.json` 标准结构

```json
{
  "project_name": "某工程施工总承包项目",
  "project_type": "building",
  "tender_duration": 360,
  "duration_unit": "日历天",
  "bid_open_date": "2026-12-25",
  "start_date": "",
  "start_offset_days": 15,
  "avoid_holidays": true,
  "auto_close_tails": true,
  "milestones": [
    {"name": "主体结构封顶", "task_id": "T04", "target_day": 195}
  ],
  "tasks": [
    {"id": "T01", "name": "施工准备", "phase": "准备阶段", "duration": 15, "predecessors": []},
    {"id": "T02", "name": "土方与基坑支护", "phase": "基础阶段", "duration": 30, "predecessors": ["T01"]},
    {"id": "T03", "name": "基础及地下室结构", "phase": "基础阶段", "duration": 45, "predecessors": ["T02"]},
    {"id": "T04", "name": "主体结构施工", "phase": "主体阶段", "duration": 100, "predecessors": ["T03"]},
    {"id": "T05", "name": "二次结构与砌体工程", "phase": "装饰阶段", "duration": 45, "predecessors": ["T04"]},
    {"id": "T06", "name": "室内外装饰装修工程", "phase": "装饰阶段", "duration": 90, "predecessors": ["T05"]},
    {"id": "T07", "name": "给排水与暖通安装", "phase": "机电安装", "duration": 75, "predecessors": ["T04"]},
    {"id": "T08", "name": "建筑电气与消防安装", "phase": "机电安装", "duration": 80, "predecessors": ["T04"]},
    {"id": "T09", "name": "联合调试", "phase": "收尾阶段", "duration": 15, "predecessors": ["T06", "T07", "T08"]},
    {"id": "T10", "name": "工程预验收", "phase": "收尾阶段", "duration": 10, "predecessors": ["T09"]},
    {"id": "T11", "name": "工程验收", "phase": "收尾阶段", "duration": 10, "predecessors": ["T10"]}
  ]
}
```

### 字段说明

| 字段 | 必填 | 说明 |
|---|---|---|
| `project_name` | 是 | 项目名称（暗标中写招标文件明示的工程名称，严禁带投标人名） |
| `project_type` | 否 | `building` / `municipal` / `farmland_epc` / `epc_general` |
| `tender_duration` | 是 | 招标文件总工期数值（整数） |
| `duration_unit` | 否 | 默认 `"日历天"`，严格按招标文件原文填写 |
| `start_date` | 二选一 | 招标文件明确指定的开工日期（`YYYY-MM-DD`）；不填则按 `bid_open_date` 推算 |
| `bid_open_date` | 二选一 | 开标日期（`YYYY-MM-DD`），自动后推 `start_offset_days`（默认 15 天）并避开节假日与周末 |
| `milestones` | 否 | 招标强制节点列表，支持 `target_day`（第 N 日历天）或 `target_date`（`YYYY-MM-DD`） |
| `tasks` | 是 | 工作列表；每项含 `id`、`name`、`phase`、`duration`（正整数）、`predecessors`（紧前工作 ID 数组） |

## 二、双代号时标网络图绘制规范（JGJ/T 121-2015）

1. **单起点、单终点铁律**：
   - 全图唯一开始节点 `①`（位于 `t = 0`），唯一结束节点 `Ⓝ`（位于 `t = 总工期`）；
   - 非关键工作若无明确后续工序，尾部必须归口连接至「联合调试」或「工程预验收」之前，不得悬空或另立终点。
2. **可选标准收尾/起头工作**：
   - `施工准备`：建议作为唯一前置工作统一起头（通常占总工期 3%–5%，约 10–20 日历天）；
   - `联合调试`：涉及机电、给排水、消防、智能化、灌溉泵站/输配电等联动系统时必设（约 10–20 日历天）；
   - `工程预验收`：自检消缺、资料归档与预验收（约 7–15 日历天）；
   - `工程验收`：唯一收尾终结工作（约 5–15 日历天）。
3. **节点编号规则**：
   - 所有圆圈节点严格按“时间升序 + 同列虚箭线拓扑序”连续编号 `1..N`，确保每一条实箭线和虚箭线均满足 `开始节点号 i < 结束节点号 j`。
4. **工序数量与图面可读性建议**：
   - 总进度计划建议控制在 **10–22 项核心工作**（总控级），既能清晰展示关键线路、穿插流水与自由时差波浪线，又能在 A4/A3 版面中保持极高的汉字清晰度；如需更细的专项施工进度，另行编制分部进度计划。
