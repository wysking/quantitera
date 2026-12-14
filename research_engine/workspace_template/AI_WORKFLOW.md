# QuantItera 工作空间操作手册（v6.0）

适用于私有研究工作空间。底层原则：`execution_allowed=false`、个人数据只留私有工作空间、不编造净值或实盘收益。

## 表达方式

直接说重点、不寒暄、篇幅随问题轻重。表格按需出（仅在多资产看盘、定时简报或讨论调仓时用），单问行情、聊逻辑、纯复盘或改架构时直接用文字讲清楚。不需要每轮末尾贴免责复读栏，仅在数据过期或涉及具体仓位动作时顺口标明口径。

## 读取与复盘流程

1. 读取 `exports/manifest.json`、`exports/current_state.json`、`exports/mechanisms.json`、`exports/review_queue.json`（推荐用 `quantitera mirror --workspace <path>` 生成只读镜像，或搭配 Google 原生桥接 `google_bridge/Code.gs` 读取）。
2. 先看目标资产及 `all` 的 `review_feedback`，重点读近 90 天按 `review_id` 去重的 `window_90d_summary.verdict_counts` 和 `error_lessons` 错题教训；`forward_observations` 单独看，不和人工判断混在一起。
3. 到期项看 `review_queue.json`（`due` 新到期，`awaiting_evaluation` 待评价）。L1 客观条件核验完备即结案，L2 机构级归因备注存入 `l2_attribution_notes`，不阻塞结案。
4. 成绩报告在 `exports/research_performance.{json,md}` 与 `exports/live_portfolio_performance.{json,md}`，`refresh` 会自动更新；模拟、回测和持仓盈亏不算累计账户收益。

## 写入白名单（`inbox/<request_id>.json`）

新建只追加请求 `{"version":1,"operation":"...","inputs":{...}}`。`inputs` 全部为字符串，使用英文双引号 `"`，不要传 `summary` / `decision_date` 等只读回显字段。提交后看 `outbox/<request_id>.json`，`status == "succeeded"` 才算完成。

- **`save_decision`**：`reference`、`asset`（或 `assets` JSON 数组字符串）、`conclusion`、`record_kind`（`research` / `baseline_plan` / `execution_plan` / `constraint`）、`horizon`、`review_at`、`review_spec`、`invalidation`、`source_refs`。
  - `horizon`（6 枚举）：`intraday`、`short_term`、`event_window`、`cycle`、`structural`、`unspecified`
  - `review_spec` 允许键：`kind`（`market` / `research` / `policy`）、`checks`（11 键：`claim`/`history_key`/`symbol`/`venue`/`currency`/`return_kind`/`metric`/`start`/`end`/`operator`/`threshold`，支持 `close_return_pct`/`close_level` 及 `gte`/`lte`）、`milestones`（`[{"date":"YYYY-MM-DD","condition":"..."}]`）、`errors`、`evidence_gaps`、`mechanisms`、`next_hypotheses`、`competing_explanations`
- **`record_review`**：`reference`、`review_id`、`status`（`reviewed` / `awaiting_evaluation`）、`verdict`、`facts`、`conclusion`、`source_refs`、`review_result`。
  - `verdict`（6 枚举）：`supported`、`refuted`、`mixed`、`disciplined_hold`、`policy_confirmed`、`inconclusive`
  - `review_result` 允许 7 键（字符串数组）：`supported`、`refuted`、`errors`、`evidence_gaps`、`mechanisms`、`next_hypotheses`、`competing_explanations`
- **`record_evidence`**：分开记录 `event` / `expectation` / `mechanism_evidence`，保留来源、观察期、发布时间、捕获时间和单位；机制定义放在 `config/research.json`。
