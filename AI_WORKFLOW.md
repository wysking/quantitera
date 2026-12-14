# QuantItera 通用 AI 助手协议（v6.0）

本文件面向公开开源引擎 `quantitera` 的所有私有工作空间。个人账本、真实持仓、密钥与原始聊天结论均仅保存在你的私有工作空间中，严禁提交到公开引擎仓库。

## 1. 读取入口（只读镜像优先）

- 推荐通过 `quantitera mirror --workspace <path> --export-dir <dir>` 生成 3 份只读镜像文档（`Quant-1-协议与指令.md`、`Quant-2-核心状态与最新回执.md`、`Quant-3-研究报告与个人闭环.md`），搭配 Google 原生桥接（`google_bridge/Code.gs` + Drive/Gmail）供 AI 助手稳定读取；不建议依赖易断连的远程 GitHub MCP。
- 研究开始前依次读取：`exports/manifest.json`、`exports/current_state.json`、`exports/mechanisms.json` 与 `exports/review_queue.json`。
- `exports/current_state.json` 中每个资产的 `review_feedback` 已按 `review_id` 去重统计近 90 天 L1 复盘分布（`window_90d_summary.verdict_counts`）与 `refuted`/`mixed` 错题教训（`error_lessons`），并隔离 `v6_forward_observation` 前向观察记录不挤占活跃决策窗。

## 2. 写入协议（标准 JSON 信封）

向 `inbox/<request_id>.json` 新建只追加请求（禁止覆盖已有文件），格式：`{"version":1,"operation":"...","inputs":{...}}`，`inputs` 所有值均为字符串，严禁使用中文弯引号替代 JSON 双引号。

- **`save_decision`**：必填 `reference`、`asset`（或 `assets` JSON 数组字符串）、`conclusion`；建议填写 `record_kind`（`research` / `baseline_plan` / `execution_plan` / `constraint`）、`horizon`、`review_at`、`review_spec`、`invalidation`、`source_refs`。
  - **标准 `horizon`（6 枚举）**：`intraday`、`short_term`、`event_window`、`cycle`、`structural`、`unspecified`。
  - **`review_spec` 顶层合法键**：`kind`（`market` / `research` / `policy`）、`checks`、`milestones`、`errors`、`evidence_gaps`、`mechanisms`、`next_hypotheses`、`competing_explanations`。
- **`record_review`**：必填 `reference`、`review_id`、`facts`、`conclusion`、`source_refs`、`status`（`reviewed` / `awaiting_evaluation`）。
  - **标准 `verdict`（6 枚举）**：`supported`、`refuted`、`mixed`、`disciplined_hold`、`policy_confirmed`、`inconclusive`。
  - **`review_result` 顶层合法 7 键**（均为字符串数组）：`supported`、`refuted`、`errors`、`evidence_gaps`、`mechanisms`、`next_hypotheses`、`competing_explanations`。
- **`record_evidence`**：独立保存 `event` / `expectation` / `mechanism_evidence`，保留来源、观察期间、发布时间、捕获时间与单位。
- 仅当 `outbox/<request_id>.json` 的 `status == "succeeded"` 才算正式入账；研究与账本始终保持 `execution_allowed=false`。

## 3. L1 / L2 复盘拆解原则

- **L1 客观硬核验**：基于结构化 `checks` 与免费行情/利率收盘结果直接判定 `supported` / `refuted` / `mixed`，不阻塞于机构级归因缺失。
- **L2 深度归因备注**：机制级/机构级缺口存入 `l2_attribution_notes`，仅作可选补充，不阻塞结案。
- 纯观望、风控纪律或无方向断言的旧项归为 `disciplined_hold` / `policy_confirmed`，严禁强猜方向。
