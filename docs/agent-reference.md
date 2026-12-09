# QuantItera Agent & Architect Reference

> **Purpose**: Self-contained technical map for AI coding agents (including XERJ `xerj ask` / `--def` lookups) and quantitative systems architects inspecting `wysking/quantitera`.
> **Related**: [Invariants & Boundaries](invariants-and-boundaries.md) · [Glossary](glossary.md) · [Full Technical Guide](overview.en.md) · [Provenance & Hub Subset](reuse.md)

---

## 1. System Scope & Repository Boundaries

QuantItera is a **pure-Python (3.12+), file-backed autonomous iterative quantitative research engine** designed around a strict split between the **public research kernel** and a **user-owned private workspace**:

- **Public Engine (`research_engine/`)**: Deterministic append-only event ledger, point-in-time evidence and prior-expectation validation, asset-scoped knowledge supersession, automated maturity verification (`market` checks vs. `research`/`policy` review queues), optional local `provider` hooks, and separate research vs. live-account time-weighted return (TWR) scorecards. Requires **no server, database, message queue, or paid API**.
- **Private Workspace (`quantitera init --workspace <dir>`)**: Holds mutable research state (`data/events/`, `inputs/`, `inbox/`, `outbox/`, `exports/`, `config/`), optional private models, and optional GitHub Actions schedules (`workspace_template/.github/workflows/research.yml`).
- **XERJ Corpus Hub Reference Subset (`wysking--quantitera`)**: Indexes only `research_engine/`, `docs/`, `examples/`, `tests/`, and `licenses/`. The separate `quantitera_calendars/` package (which contains source-derived exchange schedule tables) is **intentionally excluded** from the XERJ subset and remains documented in [licenses/README.md](../licenses/README.md) and [NOTICE.md](../NOTICE.md).

---

## 2. Module Map & Primary `--def` Lookup Targets

All 17 public Python modules reside in `research_engine/`. Every non-shim module exposes an explicit `__all__` export list, module docstring, and contract docstrings on public definitions.

| Module | Primary Responsibility | Key `--def` Symbols | Primary Tests |
| :--- | :--- | :--- | :--- |
| [`research_engine/__init__.py`](../research_engine/__init__.py) | Package metadata and version export | `__version__` | [`tests/test_workspace_boundary.py`](../tests/test_workspace_boundary.py) |
| [`research_engine/__main__.py`](../research_engine/__main__.py) | CLI entrypoint and `discuss` packet builder | `initialize`, `discussion`, `main` | [`tests/test_cli_acceptance.py`](../tests/test_cli_acceptance.py) |
| [`research_engine/workspace.py`](../research_engine/workspace.py) | Append-only event ledger, LF JSON writes, operations | `append_event`, `save_decision`, `record_review`, `classify_decision`, `context`, `apply_operation` | [`tests/test_cycle_reused.py`](../tests/test_cycle_reused.py) |
| [`research_engine/processor.py`](../research_engine/processor.py) | Staged `inbox/` request validation and `outbox/` receipts | `RequestFileError`, `validate_request`, `process_one`, `process_pending` | [`tests/test_workspace_provider.py`](../tests/test_workspace_provider.py) |
| [`research_engine/knowledge.py`](../research_engine/knowledge.py) | Schema-v3 normalization, asset-scoped supersession, views | `normalize_decision`, `build_knowledge_views`, `infer_assets`, `infer_topics` | [`tests/test_knowledge_reused.py`](../tests/test_knowledge_reused.py) |
| [`research_engine/reviews.py`](../research_engine/reviews.py) | Timezone-aware maturity and market-close due checks | `UTC8`, `legacy_review_due_at`, `is_review_due` | [`tests/test_reviews_reused.py`](../tests/test_reviews_reused.py) |
| [`research_engine/review_cycle.py`](../research_engine/review_cycle.py) | Scoped verification (`market`/`research`/`policy`) & feedback | `parse_spec`, `parse_result`, `compare`, `assess`, `advance_reviews`, `latest_reviews`, `feedback_for` | [`tests/test_live_loop.py`](../tests/test_live_loop.py), [`tests/test_manual_review_retention.py`](../tests/test_manual_review_retention.py) |
| [`research_engine/evidence.py`](../research_engine/evidence.py) | Point-in-time evidence validation, hashing & visibility | `validate`, `record`, `visible_records`, `stamp` | [`tests/test_economic_reused.py`](../tests/test_economic_reused.py) |
| [`research_engine/expectations.py`](../research_engine/expectations.py) | Ex-ante prior comparisons without averaging conflicts | `event_groups`, `compare`, `EVENT_IDENTITY`, `SOURCE_CONFLICTS` | [`tests/test_economic_reused.py`](../tests/test_economic_reused.py) |
| [`research_engine/mechanisms.py`](../research_engine/mechanisms.py) | Horizon-scoped mechanism cards & digest deduplication | `mechanism_cards`, `export` | [`tests/test_workspace_boundary.py`](../tests/test_workspace_boundary.py) |
| [`research_engine/conflicts.py`](../research_engine/conflicts.py) | Precedence-ordered conflict diagnosis (no directional score) | `VERSION`, `diagnose` | [`tests/test_economic_reused.py`](../tests/test_economic_reused.py) |
| [`research_engine/identity.py`](../research_engine/identity.py) | Market symbol registry and proxy vs. holding guard | `INSTRUMENTS`, `instrument_spec`, `require_identity`, `data_identity` | [`tests/test_cli_acceptance.py`](../tests/test_cli_acceptance.py) |
| [`research_engine/market_data.py`](../research_engine/market_data.py) | Point-in-time OHLC validation and bundle loading | `price_session`, `price_sessions`, `latest_price_session`, `history_view`, `load_bundle`, `digest` | [`tests/test_cli_acceptance.py`](../tests/test_cli_acceptance.py) |
| [`research_engine/calendar.py`](../research_engine/calendar.py) | MIT compatibility forwarder to `quantitera_calendars` | Compatibility shim (`*` re-export; no `__all__`) | [`tests/test_reviews_reused.py`](../tests/test_reviews_reused.py) |
| [`research_engine/integration.py`](../research_engine/integration.py) | Explicit `module:function` private provider interface | `call`, `history`, `optional`, `research_context`, `feedback_revision`, `export`, `model`, `portfolio` | [`tests/test_workspace_provider.py`](../tests/test_workspace_provider.py) |
| [`research_engine/performance.py`](../research_engine/performance.py) | Research track record, exports, and allowlisted `shareable` | `research_performance`, `export`, `shareable`, `render` | [`tests/test_performance.py`](../tests/test_performance.py), [`tests/test_release_tutorial.py`](../tests/test_release_tutorial.py) |
| [`research_engine/live_performance.py`](../research_engine/live_performance.py) | Cash-flow-adjusted TWR, strict risk metrics, private `observed_summary` + `readiness_checklist`, and trade links | `METRICS`, `number`, `money`, `live_portfolio_performance` | [`tests/test_performance.py`](../tests/test_performance.py) |

---

## 3. End-to-End Request, Event & Feedback Lifecycle

```text
inbox/<request_id>.json
   │
   ▼  processor.process_one() — copies data/ + inputs/ + config/ to temp staging dir
workspace.apply_operation()
   ├── save_decision     ──▶ review_cycle.parse_spec()  ──▶ append_event("discussion_decision")
   ├── record_evidence   ──▶ evidence.validate()        ──▶ append_event("economic_evidence")
   ├── record_review     ──▶ review_cycle.parse_result()──▶ append_event("review_completion")
   ├── classify_decision ──▶ validate annotation        ──▶ append_event("knowledge_annotation")
   ├── research_refresh  ──▶ review_cycle.advance_reviews()
   └── status            ──▶ no ledger write
   │
   ▼  Rebuilds derived read-only views (atomic LF JSON writes)
   ├── knowledge.build_knowledge_views() ──▶ exports/knowledge/*.json, retrieval_index.json,
   │                                         current_state.json, review_queue.json, reviews.json, manifest.json
   ├── mechanisms.export()               ──▶ exports/mechanisms.json
   ├── integration.export()              ──▶ exports/workspace.json (when provider is configured)
   └── performance.export() (on refresh) ──▶ exports/research_performance.{json,md},
                                             exports/live_portfolio_performance.{json,md},
                                             exports/shareable/*
   │
   ▼  On staging success: copies data/events + exports back & writes SHA-256 receipt
outbox/<request_id>.json   (replays idempotently; rejects modified request under same ID)
```

---

## 4. CLI Commands & Request Operations

Invoke via `python -m research_engine <command> --workspace <dir>` (or installed console script `quantitera`). Every command accepts `--as-of <ISO-8601-with-tz>` for deterministic evaluation; omitting timezone raises a CLI error.

| CLI Command | Behavior | Required Flags |
| :--- | :--- | :--- |
| `init` | Copies `workspace_template/` into a new or empty directory | `--workspace` |
| `refresh` | Runs `processor.process_pending`, `advance_reviews`, knowledge/mechanism exports, and `performance.export` | `--workspace` |
| `process` | Runs `processor.process_pending` and updates knowledge/mechanism views without rebuilding performance reports | `--workspace` |
| `status` | Rebuilds current knowledge/mechanism/workspace views and returns `exports/current_state.json` path | `--workspace` |
| `discuss` | Runs `research_refresh` first, then outputs `current_research`, `global_research` (`all`), `economic_research`, `workspace_research`, and `research_instructions` | `--workspace`, `--asset` |
| `workspace` | Calls provider `snapshot` and writes `exports/workspace.json` (updates `manifest.json` staleness flags) | `--workspace` |
| `model` | Injects `research_context` and calls provider `asset_model` for one asset | `--workspace`, `--asset` |
| `portfolio` | Exports workspace once, runs `asset_model` for every asset, calls `portfolio_model`, writes `exports/portfolio_model.json` | `--workspace` |
| `performance` | Rebuilds knowledge, mechanisms, workspace, and both performance scorecards | `--workspace` |

Valid `inbox/<id>.json` envelope (`version: 1`, `<= 80,000` bytes, filename `[A-Za-z0-9][A-Za-z0-9_-]{2,63}.json`):
- `save_decision`, `record_review`, `classify_decision`, `record_evidence`, `research_refresh`, `status`. All `inputs` entries are strings (JSON sub-objects such as `review_spec`, `review_result`, `evidence`, `factor_candidates` are passed as serialized JSON strings).

---

## 5. Optional Private `provider` Contract

Configured in `config/research.json` under `"provider": "my_package.module:provide"` (validated against `^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*$`; shell commands are rejected).

- **Standard Operations** (`provide(workspace, clock, operation, **kwargs)`):
  - `history` -> `list[dict]`: read-only historical events merged with `data/events/` (ID mismatch raises collision error).
  - `market_data` -> `dict | None`: market bundle; local `inputs/market.json` series override matching keys while preserving separate `input_path`.
  - `snapshot` -> `dict | None`: must include `"assets": {...}`; `integration.export` stamps `feedback_revision` and checks `model_source_matches_workspace` / `model_feedback_matches_workspace`.
  - `asset_model` -> `dict | None`: receives `asset` and `research_context={"asset_feedback": ..., "global_feedback": ...}`.
  - `portfolio_model` -> `dict`: receives `assets` (all snapshot assets, including unmodeled ones) and per-asset `research_context`.
- **Opt-In `provider_capabilities`** (explicitly listed in `config/research.json`):
  - `review_evidence`: supplies `evidence_gaps`, `mechanisms`, `competing_explanations`, `source_refs` during `review_cycle.assess`.
  - `factor_candidates`: validates candidate mechanism arrays attached to `save_decision` / `record_review` via the user's own factor pipeline.
  - `performance_inputs`: returns `{"source": ..., "research": {...}, "live": {...}}` for `performance.export`.

Reference synthetic implementation: [`examples/tutorial_models.py`](../examples/tutorial_models.py).

---

## 6. Agent FAQ (With Exact Code Pointers)

- **How does QuantItera prevent lookahead bias in economic data and market prices?**
  - Evidence items require `source_captured_at <= clock`, `published_at <= clock`, `published_at <= available_at`, and `evidence.visible_records` filters by `max(available_at, source_captured_at, recorded_at) <= clock` ([`research_engine/evidence.py`](../research_engine/evidence.py)). Market series pass through `market_data.history_view`, which checks `available_at >= close_at` and drops any bar with `available_at > clock` ([`research_engine/market_data.py`](../research_engine/market_data.py)). Live account valuations skip unfinished same-day `end_of_day` closes ([`research_engine/live_performance.py`](../research_engine/live_performance.py)).
- **Why are mechanism cards and conflict diagnostics always non-directional?**
  - `mechanisms.mechanism_cards` deduplicates records by semantic content hash (so multiple citations count once) and sets `causal_status = "hypothesis_not_identified"` and `forecast = None` ([`research_engine/mechanisms.py`](../research_engine/mechanisms.py)). `conflicts.diagnose` sets `independent_votes = None`, `direction_score = None`, `causal_effect = None`, and `price_reused_as_expectation = False` ([`research_engine/conflicts.py`](../research_engine/conflicts.py)).
- **How does knowledge supersession handle multi-asset decisions?**
  - In `knowledge.build_knowledge_views`, a newer decision listing `supersedes` only retires overlapping assets (`set(older["assets"]) & set(newer["assets"])`, or all assets if `"all"` is targeted). An older unresolved/active decision only flips to `status="superseded"` and leaves `review_queue` once `active_assets` becomes empty ([`research_engine/knowledge.py`](../research_engine/knowledge.py)).
- **Can an automated refresh overwrite a manual review or completed verdict?**
  - No. `review_cycle.latest_reviews` enforces terminal priority: once a `review_id` reaches `status="reviewed"` or contains manual analysis (`producer != "daily_review_v1"` with non-gap learning fields), later `daily_review_v1` `awaiting_evaluation` snapshots cannot overwrite it ([`research_engine/review_cycle.py`](../research_engine/review_cycle.py)).
- **Does `refresh` compute simulated backtests or execute trades?**
  - No. Every operation, CLI return, provider output, and report explicitly enforces `execution_allowed: False` and `point_in_time_backtest_allowed: False`.
