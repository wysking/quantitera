# SPDX-License-Identifier: MIT
"""Actual-account performance arithmetic. Model prices and trades never revalue an account."""
from __future__ import annotations

from datetime import date, datetime
from math import isfinite, sqrt
from statistics import mean, stdev
from zoneinfo import ZoneInfo

from research_engine import calendar

__all__ = ["METRICS", "number", "money", "live_portfolio_performance"]


def number(value: object) -> float:
    """Validate and coerce a finite non-boolean numeric amount to ``float``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise ValueError("finite_amount_required")
    return float(value)


def money(record: dict, base: str) -> float:
    """Convert an amount record to ``base`` currency using same-day sourced FX if foreign."""
    value = number(record["value"])
    if record.get("currency") == base:
        return value
    fx = record.get("fx") or {}
    if (fx.get("base_currency") != base or not fx.get("source_refs")
            or date.fromisoformat(fx["date"]) != date.fromisoformat(record["date"])):
        raise ValueError("dated_base_currency_fx_required")
    rate = number(fx["rate"])
    if rate <= 0:
        raise ValueError("positive_fx_rate_required")
    return value * rate


def _missing(code):
    return {"value": None, "status": "missing_data", "reason": code}


def _value(value, **metadata):
    return {"value": value, "status": "available", **metadata}


METRICS = ("investment_principal", "net_external_flows", "cumulative_profit", "time_weighted_return",
           "annualized_return", "max_drawdown", "annualized_volatility", "sharpe_ratio")


def live_portfolio_performance(data: dict, clock: datetime) -> dict:
    """Compute cash-flow-adjusted live portfolio TWR, risk metrics, and explicit data gaps.

    Enforces strict account boundaries:
    - Excludes valuations after ``clock`` or unfinished same-day ``end_of_day`` closes.
    - Requires explicit ``coverage`` (``external_flows_complete``, ``costs_complete``,
      ``source_refs``) and ``complete_account=True`` closing snapshots.
    - Computes geometrically linked time-weighted return across flow/fee dates,
      distinguishing embedded fees (``included_in_valuation=True``) from
      outside-account fees; does not approximate via Dietz or interpolate gaps.
    - Annualizes return only when the observed span is ``>= 365`` days, computes
      drawdown/volatility/Sharpe only against complete declared calendars, checks
      ``total_return`` benchmarks, links only explicit ``trade_links``, and does
      not claim GIPS compliance.
    """
    base = data.get("base_currency")
    metrics = {key: _missing("complete_account_values_and_external_flows_required") for key in METRICS}
    metrics["investment_principal"] = _missing("documented_invested_principal_since_inception_required")
    metrics["annualized_return"] = _missing("valid_time_weighted_return_and_one_year_required")
    for key in ("max_drawdown", "annualized_volatility"):
        metrics[key] = _missing("complete_flow_adjusted_daily_valuations_required")
    metrics["sharpe_ratio"] = _missing("complete_daily_net_returns_and_risk_free_required")
    result = {"category": "actual_account", "base_currency": base, "metrics": metrics,
        "period": {"start": None, "end": None}, "asset_value_history": [], "flow_totals": None,
        "return_curve": [], "benchmark_comparisons": [], "asset_performance": data.get("asset_performance", []),
        "trade_research_links": [], "unlinked_trade_ids": [], "unresolved_trade_links": [], "data_gaps": [],
        "coverage": data.get("coverage", {}), "cash_flow_records": data.get("cash_flows", []), "fee_records": data.get("fees", []),
        "snapshot_revisions": data.get("snapshot_revisions", []),
        "semantics": ["Account snapshots include only the declared account boundary, not unreported wealth or liabilities.",
            "Holding P&L is not cumulative investment profit. Buys/sells/internal transfers are not external capital flows.",
            "Return intervals run after the first closing valuation through the last close; opening-day flows are embedded in opening value.",
            "Account values must include cash, fund NAV distributions and in-account costs. Do not subtract embedded fees twice.",
            "Returns, backtests, simulations and proxy observations are separate. This is not a GIPS compliance claim."]}
    cutoff = clock.astimezone(ZoneInfo(data.get("valuation_timezone", "Asia/Shanghai"))).date().isoformat()
    raw = []
    for row in data.get("valuations", []):
        try:
            day = date.fromisoformat(row["date"])
            if day.isoformat() <= cutoff:
                if row.get("timing") == "end_of_day":
                    venue = data.get("valuation_calendar")
                    if venue in {"US", "HK", "CN"}:
                        if not calendar.is_session(venue, day) or calendar.available_at(venue, day) > clock:
                            continue
                    elif day.isoformat() == cutoff:
                        continue
                raw.append(row)
        except (ValueError, KeyError, TypeError):
            result["data_gaps"].append({"reason": "valid_valuation_date_required"})
    raw.sort(key=lambda v: v["date"])
    gaps = result["data_gaps"]
    converted = []
    for row in raw:
        try:
            if not base or not row.get("source_refs"):
                raise ValueError("valuation_currency_and_source_required")
            value = money(row, base)
            if value < 0:
                raise ValueError("nonnegative_net_account_value_required")
            converted.append({**row, "base_value": value})
        except (ValueError, KeyError, TypeError) as exc:
            gaps.append({"date": row.get("date"), "reason": str(exc)})
    result["asset_value_history"] = converted
    result["observed_summary"] = _observed_summary(data, base, raw, converted)
    result["benchmark_comparisons"] = [{"name": b.get("name"), "return_kind": b.get("return_kind"), "status": "missing_data",
        "return": None, "active_return": None, "reason": "verified_live_return_and_comparable_benchmark_required"} for b in data.get("benchmarks", [])]
    _trade_links(result, data)
    if not raw:
        gaps.append({"reason": "actual_account_valuations_missing"})
        return result
    result["period"] = {"start": raw[0]["date"], "end": raw[-1]["date"]}
    if len({r["date"] for r in raw}) != len(raw):
        gaps.append({"reason": "duplicate_valuation_date_requires_explicit_revision"})
    if len(converted) != len(raw) or gaps:
        return result
    if len(raw) < 2:
        gaps.append({"reason": "two_distinct_account_valuations_required"})
        return result
    start, end = raw[0]["date"], raw[-1]["date"]
    coverage = data.get("coverage", {})
    if not (coverage.get("start", "9999") <= start and coverage.get("end", "") >= end
            and coverage.get("external_flows_complete") is True and coverage.get("source_refs")):
        gaps.append({"reason": "complete_external_flow_coverage_required"})
        return result
    if not all(row.get("complete_account") is True for row in raw):
        gaps.append({"reason": "complete_account_including_cash_and_fund_distributions_required"})
        return result
    flows, fees = [], []
    deposits = withdrawals = distributions = 0.0
    try:
        for row in data.get("cash_flows", []):
            if not start < row["date"] <= end:
                continue
            if row.get("kind") == "internal_transfer":
                continue
            if row.get("kind") not in {"deposit", "withdrawal", "distribution"} or not row.get("source_refs"):
                raise ValueError("documented_external_flow_kind_required")
            amount = money(row, base)
            if amount < 0:
                raise ValueError("external_flow_amount_must_be_unsigned")
            if row["kind"] == "deposit":
                deposits += amount
            elif row["kind"] == "withdrawal":
                withdrawals += amount
            else:
                distributions += amount
            flows.append({**row, "signed_value": amount if row["kind"] == "deposit" else -amount})
        for row in data.get("fees", []):
            if not start < row["date"] <= end:
                continue
            if type(row.get("included_in_valuation")) is not bool or not row.get("source_refs"):
                raise ValueError("fee_inclusion_and_source_required")
            amount = money(row, base)
            if amount < 0:
                raise ValueError("nonnegative_fee_required")
            if row["included_in_valuation"] is False:
                fees.append({**row, "base_value": amount})
    except (ValueError, KeyError, TypeError) as exc:
        gaps.append({"reason": str(exc)})
        return result
    net = deposits - withdrawals - distributions
    result["flow_totals"] = {"deposits": deposits, "withdrawals": withdrawals,
        "external_distributions": distributions, "net_external_flows": net,
        "outside_account_fees": sum(f["base_value"] for f in fees), "currency": base}
    metrics["net_external_flows"] = _value(net, currency=base)
    if coverage.get("costs_complete") is not True:
        gaps.append({"reason": "complete_net_cost_coverage_required"})
        return result
    metrics["cumulative_profit"] = _value(converted[-1]["base_value"] - converted[0]["base_value"] - net
        - sum(f["base_value"] for f in fees), currency=base, basis="observed_period_not_since_inception")
    if data.get("opening_invested_principal") is not None and coverage.get("since_inception") is True:
        try:
            metrics["investment_principal"] = _value(number(data["opening_invested_principal"]), currency=base,
                meaning="documented_opening_contributed_capital; not opening_market_value")
        except ValueError:
            pass
    metrics["investment_principal"] = metrics["investment_principal"] if metrics["investment_principal"]["value"] is not None else _missing("documented_invested_principal_since_inception_required")
    dates = {row["date"] for row in raw}
    if any(r["date"] not in dates or r.get("timing") != "end_of_day" for r in flows+fees):
        gaps.append({"reason": "valuation_at_each_flow_and_explicit_end_of_day_timing_required"})
        return result
    if any(row.get("timing") != "end_of_day" for row in raw):
        gaps.append({"reason": "closing_account_valuation_timing_required"})
        return result
    if converted[0]["base_value"] <= 0:
        gaps.append({"reason": "positive_starting_capital_required"})
        return result
    wealth, returns = 1.0, []
    curve = [{"date": start, "wealth_index": 1.0}]
    for previous, row in zip(converted, converted[1:]):
        if previous["base_value"] <= 0:
            gaps.append({"reason": "positive_subperiod_starting_capital_required"})
            return result
        flow = sum(r["signed_value"] for r in flows if r["date"] == row["date"])
        fee = sum(r["base_value"] for r in fees if r["date"] == row["date"])
        factor = (row["base_value"] - flow - fee) / previous["base_value"]
        if factor < 0:
            gaps.append({"reason": "negative_subperiod_wealth_requires_separate_leverage_accounting"})
            return result
        returns.append(factor-1)
        wealth *= factor
        curve.append({"date": row["date"], "wealth_index": wealth})
    result["return_curve"] = curve
    peak, snap_dd = 1.0, 0.0
    for point in curve:
        peak = max(peak, point["wealth_index"])
        snap_dd = min(snap_dd, point["wealth_index"] / peak - 1)
    result["observed_summary"]["observed_snapshot_twr"] = {
        "value": wealth - 1, "observations": len(curve), "basis": "observed_snapshots_only"}
    result["observed_summary"]["observed_snapshot_max_drawdown"] = {
        "value": snap_dd, "observations": len(curve), "basis": "observed_snapshots_only"}
    metrics["time_weighted_return"] = _value(wealth-1, method="geometrically_linked_end_of_day_external_flow_adjusted")
    days = (date.fromisoformat(end)-date.fromisoformat(start)).days
    metrics["annualized_return"] = (_value(wealth**(365/days)-1, day_basis=365) if days >= 365
                                     else _missing("at_least_one_year_required_for_annualized_return"))
    calendar_name = data.get("valuation_calendar")
    try:
        if calendar_name == "calendar_day":
            complete = len(raw) == days+1
            periods = 365
        elif calendar_name in {"US", "HK", "CN"}:
            expected = [d.isoformat() for d in calendar.sessions(calendar_name, date.fromisoformat(start), date.fromisoformat(end))]
            complete = expected == [r["date"] for r in raw]
            periods = 252
        else:
            complete, periods = False, None
    except ValueError:
        complete, periods = False, None
    risk_reason = "complete_declared_daily_valuation_calendar_required"
    for key in ("max_drawdown", "annualized_volatility", "sharpe_ratio"):
        metrics[key] = _missing(risk_reason)
    if complete:
        peak, drawdown = 1.0, 0.0
        for point in curve:
            peak = max(peak, point["wealth_index"])
            drawdown = min(drawdown, point["wealth_index"]/peak-1)
        metrics["max_drawdown"] = _value(drawdown, frequency="declared_daily_closes", observations=len(curve))
        if len(returns) > 1:
            volatility = stdev(returns)
            metrics["annualized_volatility"] = _value(volatility*sqrt(periods), periods_per_year=periods, observations=len(returns))
            rf = data.get("risk_free", {})
            if (rf.get("currency") == base and rf.get("start", "9999") <= start and rf.get("end", "") >= end
                    and rf.get("source_refs") and rf.get("annual_rate") is not None):
                try:
                    rate = number(rf["annual_rate"])
                except ValueError:
                    rate = -1
                if rate > -1 and volatility > 0:
                    excess = [r-((1+rate)**(1/periods)-1) for r in returns]
                    metrics["sharpe_ratio"] = _value(mean(excess)/volatility*sqrt(periods), observations=len(returns), periods_per_year=periods, risk_free=rf)
                else:
                    metrics["sharpe_ratio"] = _missing("positive_return_variance_and_valid_risk_free_rate_required")
            else:
                metrics["sharpe_ratio"] = _missing("matching_currency_period_risk_free_series_required")
    result["benchmark_comparisons"] = []
    for benchmark in data.get("benchmarks", []):
        comparison = {"name": benchmark.get("name"), "return_kind": benchmark.get("return_kind"),
            "source_refs": benchmark.get("source_refs", []), "return": None, "active_return": None}
        try:
            if benchmark.get("return_kind") != "total_return" or not benchmark.get("source_refs"):
                raise ValueError("matching_total_return_benchmark_required")
            points = {p["date"]: p for p in benchmark.get("values", [])}
            first, last = money(points[start], base), money(points[end], base)
            if first <= 0 or last < 0:
                raise ValueError("valid_benchmark_endpoints_required")
            comparison.update(status="available", **{"return": last/first-1, "active_return": wealth-1-(last/first-1)})
        except (ValueError, KeyError, TypeError) as exc:
            comparison.update(status="missing_data", reason=str(exc))
        result["benchmark_comparisons"].append(comparison)
    return result


def _trade_links(result, data):
    trades = {t["id"]: t for t in data.get("trades", [])
              if not t.get("voided") and t.get("status") not in {"void", "voided", "cancelled"}}
    decisions = data.get("decision_assets", {})
    linked = set()
    for link in data.get("trade_links", []):
        trade = trades.get(link.get("trade_id"))
        assets = decisions.get(link.get("decision_id"), [])
        if trade and assets and link.get("source_refs") and ("all" in assets or trade.get("asset") in assets):
            result["trade_research_links"].append({**link, "trade_status": trade.get("status", trade.get("type")),
                "meaning": "explicit_recorded_link_not_causal_attribution_or_verified_fill"})
            linked.add(trade["id"])
        else:
            result["unresolved_trade_links"].append({**link, "reason": "explicit_matching_trade_decision_and_sources_required"})
    result["unlinked_trade_ids"] = sorted(set(trades)-linked)


def _recorded_external_flows(data: dict, base: str | None, obs_start: str | None, obs_end: str | None, coverage: dict) -> tuple[dict, bool]:
    deposits = withdrawals = distributions = 0.0
    record_count = 0
    has_invalid = False
    if obs_start and obs_end:
        for row in data.get("cash_flows", []):
            if not isinstance(row, dict):
                continue
            try:
                day = date.fromisoformat(row["date"]).isoformat()
            except (ValueError, KeyError, TypeError):
                continue
            if not obs_start < day <= obs_end:
                continue
            kind = row.get("kind")
            if kind == "internal_transfer":
                continue
            if kind not in {"deposit", "withdrawal", "distribution"} or not base:
                has_invalid = True
                continue
            try:
                amount = money(row, base)
            except (ValueError, KeyError, TypeError):
                has_invalid = True
                continue
            if amount < 0:
                has_invalid = True
                continue
            if kind == "deposit":
                deposits += amount
            elif kind == "withdrawal":
                withdrawals += amount
            else:
                distributions += amount
            record_count += 1
    coverage_complete = bool(
        obs_start and obs_end
        and coverage.get("external_flows_complete") is True
        and coverage.get("source_refs")
        and coverage.get("start", "9999") <= obs_start
        and coverage.get("end", "") >= obs_end
    )
    summary = {
        "deposits": deposits,
        "withdrawals": withdrawals,
        "external_distributions": distributions,
        "net_external_flows": deposits - withdrawals - distributions,
        "record_count": record_count,
        "currency": base,
        "coverage_complete": coverage_complete,
    }
    return summary, has_invalid


def _readiness_checklist(data: dict, base: str | None, raw: list[dict], converted: list[dict],
                         obs_start: str | None, obs_end: str | None, coverage: dict) -> list[dict]:
    unique_raw_dates = len({r["date"] for r in raw})
    snapshots_ok = len(converted) >= 2 and len(converted) == len(raw) and unique_raw_dates == len(raw)
    if not raw:
        snapshots_detail = "尚无有效估值快照（至少需要 2 条含 source_refs 和基准币种换算的估值记录）"
    elif len(converted) != len(raw) or unique_raw_dates != len(raw):
        parts = []
        if len(converted) != len(raw):
            parts.append(f"{len(raw) - len(converted)} 条估值缺少 source_refs、合法金额或当日汇率")
        if unique_raw_dates != len(raw):
            parts.append("存在重复日期估值快照（需明确修订记录）")
        snapshots_detail = "；".join(parts)
    elif len(converted) < 2:
        snapshots_detail = "仅有 1 条有效估值快照，至少需要 2 条不同日期的快照"
    else:
        snapshots_detail = f"已具备 {len(converted)} 条有效估值快照（{obs_start} 至 {obs_end}）"

    if not converted:
        complete_ok = False
        complete_detail = "尚无有效快照可核对 complete_account 声明"
    else:
        missing_complete = sum(row.get("complete_account") is not True for row in converted)
        complete_ok = missing_complete == 0
        complete_detail = ("全部有效快照均已声明 complete_account=true" if complete_ok
                           else f"{missing_complete} 条快照未声明 complete_account=true（须确认包含现金与分红）")

    in_period_flows, in_period_fees = [], []
    if obs_start and obs_end:
        for row in data.get("cash_flows", []):
            if not isinstance(row, dict):
                continue
            try:
                day = date.fromisoformat(row["date"]).isoformat()
            except (ValueError, KeyError, TypeError):
                continue
            if obs_start < day <= obs_end and row.get("kind") != "internal_transfer":
                in_period_flows.append(row)
        for row in data.get("fees", []):
            if not isinstance(row, dict):
                continue
            try:
                day = date.fromisoformat(row["date"]).isoformat()
            except (ValueError, KeyError, TypeError):
                continue
            if obs_start < day <= obs_end and row.get("included_in_valuation") is False:
                in_period_fees.append(row)
    if not converted:
        timing_ok = False
        timing_detail = "尚无有效快照可核对日终估值时点"
    else:
        snap_missing = sum(row.get("timing") != "end_of_day" for row in converted)
        flow_missing = sum(row.get("timing") != "end_of_day" for row in in_period_flows)
        fee_missing = sum(row.get("timing") != "end_of_day" for row in in_period_fees)
        timing_ok = snap_missing == 0 and flow_missing == 0 and fee_missing == 0
        if timing_ok:
            timing_detail = "全部快照及期间外部资金流/账外费用均已声明 timing=end_of_day"
        else:
            parts = []
            if snap_missing:
                parts.append(f"{snap_missing} 条快照未设 timing=end_of_day")
            if flow_missing:
                parts.append(f"{flow_missing} 条期间外部资金流未设 timing=end_of_day")
            if fee_missing:
                parts.append(f"{fee_missing} 条账外费用未设 timing=end_of_day")
            timing_detail = "；".join(parts)

    flows_ok = bool(
        obs_start and obs_end
        and coverage.get("external_flows_complete") is True
        and coverage.get("source_refs")
        and coverage.get("start", "9999") <= obs_start
        and coverage.get("end", "") >= obs_end
    )
    if flows_ok:
        flows_detail = f"已声明 {obs_start} 至 {obs_end} 外部资金流完整（含 source_refs）"
    else:
        flow_reasons = []
        if coverage.get("external_flows_complete") is not True:
            flow_reasons.append("coverage.external_flows_complete 未设为 true")
        if not coverage.get("source_refs"):
            flow_reasons.append("缺少 coverage.source_refs")
        if obs_start and obs_end and not (coverage.get("start", "9999") <= obs_start and coverage.get("end", "") >= obs_end):
            flow_reasons.append(f"coverage.start/end 未覆盖观测区间 {obs_start} 至 {obs_end}")
        elif not (obs_start and obs_end):
            flow_reasons.append("尚无有效观测区间")
        flows_detail = "；".join(flow_reasons)

    costs_ok = coverage.get("costs_complete") is True
    costs_detail = ("已声明费用口径完整（coverage.costs_complete=true）" if costs_ok
                    else "coverage.costs_complete 未设为 true（未确认账外费用是否完整）")

    calendar_name = data.get("valuation_calendar")
    if len(converted) < 2 or not obs_start or not obs_end:
        cal_ok = False
        cal_detail = "至少需要 2 条有效快照才可核对估值日历连续性"
    elif calendar_name == "calendar_day":
        expected_count = (date.fromisoformat(obs_end) - date.fromisoformat(obs_start)).days + 1
        actual_dates = {r["date"] for r in converted}
        missing_days = max(0, expected_count - len(actual_dates))
        cal_ok = missing_days == 0 and len(converted) == len(raw) and len(actual_dates) == len(converted)
        if cal_ok:
            cal_detail = f"日历日（calendar_day）连续完整（{expected_count} 天）"
        elif missing_days > 0:
            cal_detail = f"日历日（calendar_day）口径下缺失 {missing_days} 个自然日快照（应有 {expected_count} 天，实有 {len(actual_dates)} 天）"
        else:
            cal_detail = "存在重复或未成功换算的快照，无法确认 calendar_day 日历完整"
    elif calendar_name in {"US", "HK", "CN"}:
        try:
            expected = [d.isoformat() for d in calendar.sessions(calendar_name, date.fromisoformat(obs_start), date.fromisoformat(obs_end))]
            actual_list = [r["date"] for r in converted]
            expected_set, actual_set = set(expected), set(actual_list)
            missing_sessions = len(expected_set - actual_set)
            extra_days = len(actual_set - expected_set)
            cal_ok = expected == actual_list and len(converted) == len(raw)
            if cal_ok:
                cal_detail = f"{calendar_name} 交易日历连续完整（{len(expected)} 个交易日）"
            else:
                parts = []
                if missing_sessions:
                    parts.append(f"缺失 {missing_sessions} 个 {calendar_name} 交易日快照")
                if extra_days:
                    parts.append(f"含 {extra_days} 个非交易日快照")
                if not parts:
                    parts.append(f"存在重复或未成功换算的快照，无法确认 {calendar_name} 交易日历完整")
                cal_detail = "；".join(parts)
        except ValueError:
            cal_ok = False
            cal_detail = f"无法按 {calendar_name} 交易日历校验区间 {obs_start} 至 {obs_end}"
    else:
        cal_ok = False
        cal_detail = "未声明有效的 valuation_calendar（须为 calendar_day、US、HK 或 CN）"

    rf = data.get("risk_free") if isinstance(data.get("risk_free"), dict) else {}
    rf_ok = False
    if obs_start and obs_end and base:
        try:
            rate = number(rf["annual_rate"]) if rf.get("annual_rate") is not None else None
        except ValueError:
            rate = None
        rf_ok = bool(
            rf.get("currency") == base
            and rf.get("start", "9999") <= obs_start
            and rf.get("end", "") >= obs_end
            and rf.get("source_refs")
            and rate is not None
            and rate > -1
        )
        rf_detail = (f"已配置覆盖 {obs_start} 至 {obs_end} 的 {base} 无风险利率" if rf_ok
                     else "缺少覆盖同币种、同期间且含 source_refs 的无风险利率配置")
    else:
        rf_detail = "尚无有效观测区间与基准币种可核对无风险利率"

    return [
        {"key": "valid_snapshots", "ok": snapshots_ok, "detail": snapshots_detail},
        {"key": "complete_account", "ok": complete_ok, "detail": complete_detail},
        {"key": "end_of_day_timing", "ok": timing_ok, "detail": timing_detail},
        {"key": "external_flows_complete", "ok": flows_ok, "detail": flows_detail},
        {"key": "costs_complete", "ok": costs_ok, "detail": costs_detail},
        {"key": "valuation_calendar", "ok": cal_ok, "detail": cal_detail},
        {"key": "risk_free_rate", "ok": rf_ok, "detail": rf_detail},
    ]


def _base_holding_pnl(row: dict, base: str | None) -> float | None:
    raw_pnl = row.get("known_holding_pnl")
    if raw_pnl is None:
        raw_pnl = row.get("holding_pnl")
    if raw_pnl is None or not base:
        return None
    try:
        pnl = number(raw_pnl)
        if row.get("currency") == base:
            return pnl
        fx = row.get("fx") or {}
        if fx.get("base_currency") == base and fx.get("rate") is not None:
            rate = number(fx["rate"])
            if rate > 0:
                return pnl * rate
        return None
    except (ValueError, TypeError, KeyError):
        return None


def _cost_basis_inference(converted: list[dict], base: str | None) -> dict | None:
    if len(converted) < 2 or not base:
        return None
    pnls = [_base_holding_pnl(row, base) for row in converted]
    if any(p is None for p in pnls):
        return None
    opening_cost = converted[0]["base_value"] - pnls[0]
    closing_cost = converted[-1]["base_value"] - pnls[-1]
    inferred_net_flows_and_realized = closing_cost - opening_cost
    inferred_period_pnl = pnls[-1] - pnls[0]
    closing_holding_pnl = pnls[-1]
    closing_holding_return_pct = (closing_holding_pnl / closing_cost) if closing_cost > 0 else None
    wealth, peak, mdd, valid_curve, sub_returns = 1.0, 1.0, 0.0, True, []
    for (prev_row, prev_pnl), (_cur_row, cur_pnl) in zip(zip(converted, pnls), zip(converted[1:], pnls[1:])):
        prev_mv = prev_row["base_value"]
        if prev_mv <= 0:
            valid_curve = False
            break
        factor = 1.0 + (cur_pnl - prev_pnl) / prev_mv
        if factor < 0:
            valid_curve = False
            break
        sub_returns.append(factor - 1.0)
        wealth *= factor
        peak = max(peak, wealth)
        mdd = min(mdd, wealth / peak - 1.0)
    calendar_days = (date.fromisoformat(converted[-1]["date"]) - date.fromisoformat(converted[0]["date"])).days
    if valid_curve and len(sub_returns) >= 2 and calendar_days > 0:
        avg_interval_days = calendar_days / len(sub_returns)
        inferred_vol = stdev(sub_returns) * sqrt(365.0 / avg_interval_days)
    else:
        inferred_vol = None
    return {
        "basis": "inferred_from_holding_pnl_cost_basis",
        "currency": base,
        "observations": len(converted),
        "opening_implied_cost": opening_cost,
        "closing_implied_cost": closing_cost,
        "closing_holding_pnl": closing_holding_pnl,
        "closing_holding_return_pct": closing_holding_return_pct,
        "inferred_net_flows_and_realized": inferred_net_flows_and_realized,
        "inferred_period_pnl": inferred_period_pnl,
        "inferred_twr": (wealth - 1.0) if valid_curve else None,
        "inferred_max_drawdown": mdd if valid_curve else None,
        "inferred_annualized_volatility": inferred_vol,
    }


def _observed_summary(data: dict, base: str | None, raw: list[dict], converted: list[dict]) -> dict:
    coverage = data.get("coverage") if isinstance(data.get("coverage"), dict) else {}
    if not converted:
        recorded_flows, _ = _recorded_external_flows(data, base, None, None, coverage)
        return {
            "snapshot_count": 0,
            "period": {"start": None, "end": None, "calendar_days": None},
            "base_currency": base,
            "opening_value": None,
            "closing_value": None,
            "raw_value_change": None,
            "raw_value_change_pct": None,
            "raw_value_change_basis": "raw_balance_change_including_external_flows_not_investment_return",
            "recorded_external_flows": recorded_flows,
            "observed_gross_profit": None,
            "observed_snapshot_twr": None,
            "observed_snapshot_max_drawdown": None,
            "cost_basis_inference": None,
            "readiness_checklist": _readiness_checklist(data, base, raw, converted, None, None, coverage),
        }

    obs_start = converted[0]["date"]
    obs_end = converted[-1]["date"]
    calendar_days = (date.fromisoformat(obs_end) - date.fromisoformat(obs_start)).days
    opening_value = converted[0]["base_value"]
    closing_value = converted[-1]["base_value"]
    if len(converted) >= 2:
        raw_value_change = closing_value - opening_value
        raw_value_change_pct = (raw_value_change / opening_value) if opening_value > 0 else None
    else:
        raw_value_change = None
        raw_value_change_pct = None

    recorded_flows, has_invalid_flow = _recorded_external_flows(data, base, obs_start, obs_end, coverage)
    if (recorded_flows["coverage_complete"] is True and not has_invalid_flow
            and len(converted) >= 2 and coverage.get("costs_complete") is not True):
        observed_gross_profit = {
            "value": closing_value - opening_value - recorded_flows["net_external_flows"],
            "currency": base,
            "basis": "gross_of_unverified_outside_fees",
        }
    else:
        observed_gross_profit = None

    return {
        "snapshot_count": len(converted),
        "period": {"start": obs_start, "end": obs_end, "calendar_days": calendar_days},
        "base_currency": base,
        "opening_value": opening_value,
        "closing_value": closing_value,
        "raw_value_change": raw_value_change,
        "raw_value_change_pct": raw_value_change_pct,
        "raw_value_change_basis": "raw_balance_change_including_external_flows_not_investment_return",
        "recorded_external_flows": recorded_flows,
        "observed_gross_profit": observed_gross_profit,
        "observed_snapshot_twr": None,
        "observed_snapshot_max_drawdown": None,
        "cost_basis_inference": _cost_basis_inference(converted, base),
        "readiness_checklist": _readiness_checklist(data, base, raw, converted, obs_start, obs_end, coverage),
    }
