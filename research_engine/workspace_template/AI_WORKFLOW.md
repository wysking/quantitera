# QuantItera 研究入口（通用 AI 助手协议 · v6.0）

本文件属于私有工作空间。不要把个人数据发到公开引擎仓库。

1. 先读取 `exports/manifest.json` 和 `exports/current_state.json`（推荐通过 `quantitera mirror --workspace <path>` 生成只读镜像包或 Google 原生桥接 `google_bridge/Code.gs` + Drive/Gmail 稳定读取；不再推荐易断连的远程 GitHub MCP）。讨论资产时必须读取该资产及相关 `all` 条目的 `review_feedback`（含近 90 天按 `review_id` 去重的 `window_90d_summary.verdict_counts` 与 `error_lessons`）；按需读其 `detail_path`。`forward_observations` 单列展示，不挤占活跃决策窗。
2. 再读 `exports/mechanisms.json` 的对应资产：研究假说、期限、原始证据、事前预期、反证、竞争解释、证伪条件与下一观察。来源引用不等于本次已经独立下载核实；预期差不等于因果，价格走势不能代替事前预期。
3. 下一轮研究明确说明得到支持/反驳的部分、错误与证据缺口、仍适用机制及需继续检验的新假设。复杂经济判断由研究者或对话助手完成；程序只做有明确条件和成熟数据的对照。
4. 正式研究形成判断后，保存为 `inbox/<唯一编号>.json`。格式：`{"version":1,"operation":"save_decision","inputs":{...}}`。`inputs` 值用字符串，填写 `reference`/`asset`/`conclusion` 及 `record_kind=research`，并登记 `review_at` 和 `review_spec`；建议同时提供 `facts`、`invalidation` 和 `source_refs`。标准 `horizon` 仅 6 枚举：`intraday`、`short_term`、`event_window`、`cycle`、`structural`、`unspecified`。严禁使用中文弯引号替代 JSON 双引号。
5. `review_spec` 为 JSON 对象字符串，顶层仅允许 `kind`（`market`/`research`/`policy`）、`checks`、`milestones`、`errors`、`evidence_gaps`、`mechanisms`、`next_hypotheses`、`competing_explanations`。`checks` 声明同标的 `symbol`/`venue`/`currency`/`return_kind`、`history_key`、`claim`、`metric`、`start`/`end`、`operator`、`threshold`（支持 `close_return_pct`/`close_level` 及 `gte`/`lte`）；`milestones` 为 `[{"date":"YYYY-MM-DD","condition":"..."}]`。
6. `record_evidence` 保存经济证据，`event`/`expectation`/`mechanism_evidence` 分开，必须有原始来源、观察期间、发布时间、捕获/可获知时间、单位与版本。机制定义在 `config/research.json`；证据不直接转换成模型权重。
7. `review_queue` 中的 `due` 是新到期，`awaiting_evaluation` 仍待评价。L1 客观硬核验（结构化 `checks` 完备即结案）不被 L2 机构级归因备注（`l2_attribution_notes`）阻塞。人工复盘使用 `record_review`，`status` 为 `reviewed` 或 `awaiting_evaluation`，可选 `verdict` 仅 6 枚举：`supported` / `refuted` / `mixed` / `disciplined_hold` / `policy_confirmed` / `inconclusive`；`review_result` 仅允许 7 个字符串数组键：`supported`/`refuted`/`errors`/`evidence_gaps`/`mechanisms`/`next_hypotheses`/`competing_explanations`。
8. 核对 `outbox` 同编号 `status=succeeded`，再读 `current_state`/`review_queue` 确认反馈与任务状态。提交成功不等于处理完成。引擎不推断成交、不改变投资策略、不授予交易权限（`execution_allowed=false`）。
9. 使用私人模型时核对输入 `research_context` 和 `manifest.model_feedback_matches_workspace`。新可检验机制通过私人已有候选系统登记；普通来源数量、价格涨跌或待检验假设不授予权重。
10. `refresh` 自动更新 `exports/research_performance` 和 `live_portfolio_performance` 的 JSON / Markdown；也可单独执行 `performance`。研究统计不把政策、工作流、未知分类或代理窗口当成判断命中率；实盘统计不把持仓盈亏、回测和模拟当成累计收益。
