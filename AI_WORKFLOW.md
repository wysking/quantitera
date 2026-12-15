# QuantItera AI 助手操作手册（v6.0）

适用于开源引擎 `quantitera` 的所有私有工作空间。底层原则：`execution_allowed=false`、个人数据只留私有工作空间、不编造净值或实盘收益。

## 表达方式

直接说重点、不寒暄、篇幅随问题轻重。表格按需出（仅在多资产看盘、定时简报或讨论调仓时用），单问行情、聊逻辑、纯复盘或改架构时直接用文字讲清楚。不需要每轮末尾贴免责复读栏，仅在数据过期或涉及具体仓位动作时顺口标明口径。

## 读取入口

- 推荐用 `quantitera mirror --workspace <path> --export-dir <dir>` 生成 3 份只读镜像（`Quant-1-协议与指令.md`、`Quant-2-核心状态与最新回执.md`、`Quant-3-研究报告与个人闭环.md`），配合 Google 原生桥接（`google_bridge/Code.gs` + Drive/Gmail）供 AI 助手稳定读取。
- 研究前依次读取：`exports/manifest.json`、`exports/current_state.json`、`exports/mechanisms.json`、`exports/review_queue.json`。
- `current_state.json` 中各资产的 `review_feedback` 已按 `review_id` 去重统计近 90 天 L1 复盘分布（`window_90d_summary.verdict_counts`）和 `refuted`/`mixed` 错题教训（`error_lessons`），并把 `v6_forward_observation` 单独隔离，不挤占活跃决策窗。

## 写入白名单（`inbox/<request_id>.json`）

新建只追加文件，格式 `{"version":1,"operation":"...","inputs":{...}}`。`inputs` 全部为字符串，使用英文双引号 `"`，不要传 `summary` / `decision_date` 等只读回显字段。

- **`save_decision`**：常用键 `reference`、`asset`（或 `assets` JSON 数组字符串）、`conclusion`、`record_kind`（`research` / `baseline_plan` / `execution_plan` / `constraint`）、`horizon`、`review_at`、`review_spec`、`invalidation`、`source_refs`。
  - `horizon`（6 枚举）：`intraday`、`short_term`、`event_window`、`cycle`、`structural`、`unspecified`
  - `review_spec` 允许键：`kind`（`market` / `research` / `policy`）、`checks`、`milestones`（`[{"date":"YYYY-MM-DD","condition":"..."}]`）、`errors`、`evidence_gaps`、`mechanisms`、`next_hypotheses`、`competing_explanations`
- **`record_review`**：常用键 `reference`、`review_id`、`status`（`reviewed` / `awaiting_evaluation`）、`verdict`、`facts`、`conclusion`、`source_refs`、`review_result`。
  - `verdict`（6 枚举）：`supported`、`refuted`、`mixed`、`disciplined_hold`、`policy_confirmed`、`inconclusive`
  - `review_result` 允许 7 键（字符串数组）：`supported`、`refuted`、`errors`、`evidence_gaps`、`mechanisms`、`next_hypotheses`、`competing_explanations`
- **`record_evidence`**：分开保存 `event` / `expectation` / `mechanism_evidence`，保留来源、观察期、发布时间、捕获时间和单位。
- 回执核对：`outbox/<request_id>.json` 中 `status == "succeeded"` 才算落盘完成。

### 最小合法 JSON 样例（2 个）

1. **日常研判 / 波段观察（`research`，推荐默认）**：
```json
{"version":1,"operation":"save_decision","inputs":{"reference":"decision-20261215-demo-watch-v1","asset":"demo","record_kind":"execution_plan","horizon":"short_term","review_at":"2026-12-18","conclusion":"观察回踩低吸区间与突破确认位，不提前预测方向。","review_spec":"{\"kind\":\"research\",\"milestones\":[{\"date\":\"2026-12-15\",\"condition\":\"盘中观察支撑有效性\"},{\"date\":\"2026-12-18\",\"condition\":\"复核是否执行或取消\"}]}"}}
```
2. **到期自动核价（`market`，`checks` 须含全部 11 键；无 `checks` 会自动降级为 `research`）**：
```json
{"version":1,"operation":"save_decision","inputs":{"reference":"decision-20261215-qqq-check-v1","asset":"nasdaq","record_kind":"research","horizon":"short_term","review_at":"2026-12-18","conclusion":"检验 QQQ 短期收盘站稳目标位。","review_spec":"{\"kind\":\"market\",\"checks\":[{\"claim\":\"QQQ 12-18 收盘 >= 520\",\"history_key\":\"nasdaq\",\"symbol\":\"QQQ\",\"venue\":\"US\",\"currency\":\"USD\",\"return_kind\":\"provider_adjusted_etf_price\",\"metric\":\"close_level\",\"start\":\"2026-12-14\",\"end\":\"2026-12-18\",\"operator\":\"gte\",\"threshold\":520}]}"}}
```
> `checks` 11 键说明：`claim`（描述）、`history_key`（行情键）、`symbol`、`venue`（`US`/`HK`/`CN`）、`currency`、`return_kind`、`metric`（`close_level`/`close_return_pct`）、`start`/`end`（已登记开市交易日 `YYYY-MM-DD`）、`operator`（`gte`/`lte`）、`threshold`（数字）。

## L1 / L2 复盘拆解

- **L1 客观核验**：有结构化 `checks` 且免费行情/利率数据齐全时，直接判定 `supported` / `refuted` / `mixed`。
- **L2 深度归因**：机制级/机构级缺口写入可选字段 `l2_attribution_notes`，不阻塞结案。
- 纯观望、风控纪律或无方向断言的历史条目归为 `disciplined_hold` / `policy_confirmed`。
