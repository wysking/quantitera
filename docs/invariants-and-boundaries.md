# QuantItera Invariants, Data Contracts & Non-Goals

> **Purpose**: Auditable catalog of hard invariants enforced by `research_engine/` code and verified by `tests/`. Every invariant below maps directly to implemented runtime checks.
> **Related**: [Agent Reference](agent-reference.md) · [Glossary](glossary.md) · [Performance Rules](performance.md) · [Provenance & Hub Subset](reuse.md)

---

## 1. Point-in-Time Availability & Lookahead-Bias Prevention

- **Ledger capture precedes visibility**: In [`research_engine/evidence.py`](../research_engine/evidence.py) (`validate`, `visible_records`), `source_captured_at` and `published_at` cannot exceed the evaluation `clock`, `available_at >= published_at`, and non-expectation observation periods cannot lie in the future (`observed > clock.date()`). At read time, an item becomes visible only when `max(available_at, source_captured_at, recorded_at) <= clock`.
- **Unknown stays distinct from zero**: Null numeric values and null `published_at` are preserved verbatim rather than coerced to `0.0` or client-claimed timestamps; `first_seen_at` always reflects `recorded_at`.
- **Bar-level market availability**: [`research_engine/market_data.py`](../research_engine/market_data.py) (`history_view`) checks ascending dates, open session membership (`price_session`), OHLC consistency (`low <= min(open, close) <= max(open, close) <= high`), and `available_at >= max(close_at, calendar.available_at)` before filtering out bars where `available_at > clock`.
- **Bundle clock boundary**: `market_data.load_bundle` rejects any bundle whose `generated_at` exceeds `clock`.
- **Same-day valuation cutoff**: [`research_engine/live_performance.py`](../research_engine/live_performance.py) (`live_portfolio_performance`) drops `end_of_day` valuations for sessions whose market close is not yet available at `clock` (for `US`/`HK`/`CN`) or equal to `cutoff` date otherwise.
- **Verified by**: [`tests/test_economic_reused.py`](../tests/test_economic_reused.py), [`tests/test_cli_acceptance.py`](../tests/test_cli_acceptance.py), [`tests/test_performance.py`](../tests/test_performance.py), [`tests/test_reviews_reused.py`](../tests/test_reviews_reused.py).

---

## 2. Source Provenance, Revision Chains & Tamper Detection

- **Required source attribution**: Every economic evidence record requires `fact_id`, `metric`, `unit`, `observation_period`, non-empty `source_excerpt` (up to 4,000 chars), and an HTTPS `source_url` without embedded credentials (`evidence.validate`).
- **Explicit non-fetch verification**: `evidence.validate` stamps `content_hash_kind="provided_evidence_payload_not_downloaded_page"` and `source_verification="provided_source_reference; content not fetched by this operation"` so reference citations are never mistaken for independently crawled verification.
- **Explicit revision linkage**: `vintage_status == "revised"` requires `revision_of` pointing to an earlier known `economic_evidence` record with identical `(kind, asset, event_id, metric, unit)`; originals cannot be silently overwritten.
- **Archive integrity re-check**: Every call to `evidence.visible_records` re-runs `validate()` and raises `ValueError("shadow evidence archive/hash changed")` if persisted JSON deviates from its SHA-256 `content_hash`.

---

## 3. Ex-Ante Prior Expectations & No-Averaging Conflict Policy

- **Pre-event eligibility**: [`research_engine/expectations.py`](../research_engine/expectations.py) (`compare`) matches expectations to original available events only when `available_at < event.published_at`, `expectation_cutoff_at < event.published_at`, and `(metric, unit, horizon, observation_period)` match identically. Post-event backfills and revised vintages never manufacture an original surprise.
- **No silent averaging across conflicting sources**: Multiple original events with distinct `(value, published_at)` become `conflicting_event_sources`; multiple eligible priors with distinct `(expectation_kind, population, value)` become `conflicting_prior_sources` with `surprise=None`.
- **Consensus vs. single-source distinction**: Only `expectation_kind == "survey_consensus"` populates `surprise`; `company_guidance`, `analyst_view`, and `model_projection` populate `comparison_value` and `comparison_label`; `market_implied` stays `unknown` without a registered instrument/model.
- **No source-count voting**: [`research_engine/mechanisms.py`](../research_engine/mechanisms.py) (`mechanism_cards`) deduplicates evidence by semantic content hash so repeated citations add zero weight.
- **Precedence-ordered conflict diagnosis**: [`research_engine/conflicts.py`](../research_engine/conflicts.py) (`diagnose`) checks `data_conflict` before `horizon_mismatch`, `mechanism_disagreement`, `prior_expectation_consistency_hypothesis`, and `unresolved`, while locking `independent_votes=None`, `price_reused_as_expectation=False`, `causal_effect=None`, and `direction_score=None`.

---

## 4. Instrument Identity & Proxy vs. Account Boundary

- **Strict instrument verification**: [`research_engine/identity.py`](../research_engine/identity.py) (`instrument_spec`, `require_identity`) validates registered `INSTRUMENTS` (plus 6-digit `.SS` CN ETFs and 6-digit CN funds) against market `venue` (`SSE->CN`, `HKEX->HK`, `NASDAQ->US`), `currency`, `price_kind`, and allowed `return_kind`.
- **No silent substitution**: Research checks (`review_cycle.compare`) and `market_data.history_view` require exact `(symbol, venue, currency, return_kind)` match. `identity.data_identity` annotates every series with `point_in_time_backtest_allowed=False`, `actual_account_return=None`, and `relationship_to_holding="distinct source instrument; no fund NAV or account return substitution"`.

---

## 5. Append-Only Event Ledger, Atomic Staging & Determinism

- **Immutable event files**: [`research_engine/workspace.py`](../research_engine/workspace.py) (`append_event`) writes each event once to `data/events/<id>.json`. Re-submitting identical content (ignoring `recorded_at`) is idempotent; attempting to write differing content to an existing ID raises `ValueError`.
- **Staged request isolation**: [`research_engine/processor.py`](../research_engine/processor.py) (`process_one`) validates and executes each `inbox/<request_id>.json` inside a fresh temporary directory copy of `data/`, `inputs/`, and `config/`. Only on success are `data/events/` and `exports/` synced back; invalid requests never partially mutate the ledger.
- **SHA-256 receipt replay & tamper guard**: `outbox/<request_id>.json` stores `request_sha256`. Unchanged files replay the cached receipt; modified files under an already-processed ID return a `RequestFileError` without overwriting the original receipt.
- **Cross-platform LF stability**: `workspace.write_json` writes UTF-8 JSON with `\n` newlines via atomic temp-file replacement so Git clones on Windows and Linux preserve identical `inbox/` SHA-256 digests (`tests/test_workspace_provider.py`).

---

## 6. Asset-Scoped Knowledge Supersession & Bounded Views

- **Explicit subject ownership**: [`research_engine/knowledge.py`](../research_engine/knowledge.py) (`infer_assets`) reads `assets`/`asset` directly from events (defaulting to `"all"`) and never infers research targets from portfolio holdings.
- **Partial vs. full supersession**: A newer decision citing `supersedes` only retires overlapping `assets` (or all assets when `"all"` is in `newer["assets"]`). An older `active`/`unresolved` decision transitions to `superseded` and exits `review_queue` only when its `active_assets` set becomes empty (`tests/test_knowledge_reused.py`).
- **Bounded retrieval payload**: Full conclusions (up to 12,000 chars) live in `exports/knowledge/<id>.json`; `retrieval_index.json` truncates summaries to 280 chars; `current_state.json` caps `active_decisions` at 20 per asset with an explicit `truncated` flag and `overflow_path`.

---

## 7. Scoped Review Cycles & Terminal Retention

- **Review scope separation**: [`research_engine/review_cycle.py`](../research_engine/review_cycle.py) (`parse_spec`, `assess`) isolates:
  - `market`: evaluates up to 10 objective checks (`close_return_pct` using `adjusted_close`, or `close_level` using raw `close`, over `<= 730` days between registered open sessions) once all required trading sessions mature without gaps, recording `window_sha256`.
  - `research`: records evidence gaps, mechanisms, and competing explanations; never auto-closes causal hypotheses based on price moves.
  - `policy`: checks invalidation text and milestone dates; never scores policy compliance by price return.
- **Premature closure forbidden**: `workspace.record_review` refuses targets not currently `due` or `awaiting_evaluation` and refuses closing already-completed reviews.
- **Terminal & manual retention**: `review_cycle.latest_reviews` ensures completed `reviewed` tasks and manual analyses cannot be overwritten by subsequent automated `daily_review_v1` gap snapshots, and `advance_reviews` deduplicates unchanged snapshots via `assessment_sha256` (`tests/test_manual_review_retention.py`, `tests/test_live_loop.py`).

---

## 8. Dual Performance Scorecards & Allowlisted Sharing

- **Research vs. live separation**: [`research_engine/performance.py`](../research_engine/performance.py) (`research_performance`) counts only `record_kind="research"` judgements, deduplicates legacy archives via `representation_aliases`, and isolates `forward_observations` with `forecast_hit_rate=None` and `method_improvement.status="not_established"`.
- **Strict live portfolio arithmetic**: [`research_engine/live_performance.py`](../research_engine/live_performance.py) (`live_portfolio_performance`) requires explicit `coverage` (`external_flows_complete`, `costs_complete`, `source_refs`), `complete_account=True` closing valuations, and same-day dated FX. It distinguishes embedded fees from outside-account fees, computes geometrically linked TWR without Dietz approximation or gap interpolation, annualizes only when span `>= 365` days, restricts risk stats to complete declared calendars, requires `total_return` benchmarks, and keeps `trade_research_links` strictly explicit.
- **Observed summary vs. strict metrics separation**: `live_portfolio_performance` isolates unblocked factual observations in a separate `observed_summary` block (opening/closing balances, raw balance change, recorded external flows with explicit `coverage_complete`, `observed_gross_profit` labeled `gross_of_unverified_outside_fees`, snapshot-only TWR/drawdown labeled `observed_snapshots_only`, and an actionable `readiness_checklist`) without relaxing or populating strict `metrics` when gates fail.
- **Opt-in allowlist**: `performance.shareable` defaults to `selected_for_sharing=False` (even omitting period dates when off) and never outputs `observed_summary`, `readiness_checklist`, balances, holdings, trade amounts, or local file paths (`tests/test_performance.py`).
- **Model feedback freshness**: [`research_engine/integration.py`](../research_engine/integration.py) tracks `feedback_revision` in `exports/manifest.json` via `model_feedback_matches_workspace` without mutating private model weights.

---

## 9. Hard Non-Goals (Explicitly Absent by Design)

1. **No trade execution or brokerage connectivity**: `execution_allowed` is fixed to `False` across CLI outputs, events, mechanisms, receipts, and provider models.
2. **No point-in-time backtest engine or alpha/signal optimizer**: `point_in_time_backtest_allowed` is `False`; QuantItera evaluates pre-registered judgements and hypotheses rather than fitting strategy weights.
3. **No built-in market data scraper or web fetcher**: `source_verification` explicitly states references are not downloaded; users supply `inputs/market.json` or a private `provider`.
4. **No GIPS compliance certification**: Live portfolio calculations follow conservative cash-flow/valuation rules and explicitly disclaim GIPS compliance (`semantics` in `live_performance.py`).
5. **No exchange calendar redistribution inside the XERJ subset**: `quantitera_calendars/` holds source-derived schedule tables and is isolated outside the XERJ Corpus Hub 5-directory subset; `research_engine/calendar.py` is solely a compatibility shim (`licenses/README.md`).
