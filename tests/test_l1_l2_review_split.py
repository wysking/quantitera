"""P0 tests for L1/L2 review split, auto-review idempotency, verdict, and inbox normalization."""
from __future__ import annotations

from datetime import date, datetime, timedelta
import json

import pytest

from research_engine.market_data import _bar
from research_engine.processor import HORIZON_ALIASES, normalize_request_inputs, process_one, validate_request
from research_engine.review_cycle import VALID_VERDICTS, advance_reviews, assess
from research_engine.workspace import apply_operation, context, events, read_json, write_json

CLOCK = datetime.fromisoformat("2026-10-06T12:00:00+08:00")


def _configure_dynamic_evidence(root, notes):
    from research_engine.workspace import write_json as _wj
    (root / "config").mkdir(parents=True, exist_ok=True)
    provider = root / "synthetic_provider.py"
    provider.write_text(
        "import json\n"
        "from pathlib import Path\n"
        "def provide(root, clock, operation, **kwargs):\n"
        "    if operation == 'history':\n"
        "        return []\n"
        "    if operation == 'review_evidence':\n"
        "        state = json.loads((root / 'dynamic_state.json').read_text(encoding='utf-8'))\n"
        "        return {\n"
        "            'evidence_gaps': state['gaps'],\n"
        "            'l2_attribution_notes': state['l2'],\n"
        "            'mechanisms': ['SYNTHETIC mechanism'],\n"
        "            'competing_explanations': ['SYNTHETIC competing explanation'],\n"
        "            'source_refs': state['refs'],\n"
        "        }\n"
        "    return None\n",
        encoding="utf-8",
    )
    _wj(root / "dynamic_state.json", {"gaps": notes, "l2": notes, "refs": ["ref:v1"]})
    _wj(root / "config/research.json", {
        "schema_version": 1,
        "provider": "synthetic_provider:provide",
        "provider_capabilities": ["history", "review_evidence"],
        "mechanisms": {},
    })


def test_l1_structured_checks_close_despite_l2_institutional_notes(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    _configure_dynamic_evidence(tmp_path, ["point_in_time_members_and_weights", "issuer_revenue_and_margin"])
    identity = {"symbol": "QQQ", "venue": "US", "currency": "USD", "return_kind": "provider_adjusted_etf_price"}
    check = {
        **identity,
        "claim": "QQQ 2026-10-01..2026-10-05 return >= 0%",
        "history_key": "nasdaq",
        "metric": "close_return_pct",
        "start": "2026-10-01",
        "end": "2026-10-05",
        "operator": "gte",
        "threshold": 0.0,
    }
    apply_operation(tmp_path, {
        "operation": "save_decision",
        "reference": "dec-l1-research",
        "asset": "nasdaq",
        "record_kind": "research",
        "conclusion": "Test L1 closure on research spec with L2 gaps",
        "review_at": "2026-10-06",
        "review_spec": json.dumps({"kind": "research", "checks": [check]}),
    }, CLOCK)
    bars = [_bar(date.fromisoformat(d), (p, p, p, p), p, identity)
            for d, p in (("2026-10-01", 100.0), ("2026-10-02", 101.0), ("2026-10-05", 103.0))]
    bundle = {"histories": {"nasdaq": {**identity, "source_url": "test://qqq", "bars": bars}}, "record_path": "test://b"}

    report = advance_reviews(tmp_path, CLOCK, bundle)
    assert report["completed"] == 1
    assert report["awaiting_evaluation"] == 0
    saved = [e for e in events(tmp_path) if e["type"] == "review_completion"][0]
    assert saved["status"] == "reviewed"
    assert saved["verdict"] == "supported"
    assert saved["l1_result"]["checks_met"] == 1
    assert "point_in_time_members_and_weights" in saved["l2_attribution_notes"]
    assert saved["learning"]["evidence_gaps"] == []
    assert not context(tmp_path, CLOCK)["review_queue"]


def test_auto_review_idempotent_across_drifting_evidence_and_skips_manual(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(tmp_path))
    _configure_dynamic_evidence(tmp_path, ["slot_a"])
    apply_operation(tmp_path, {
        "operation": "save_decision",
        "reference": "dec-drift",
        "asset": "nasdaq",
        "record_kind": "research",
        "conclusion": "No checks; drift should not rewrite auto-review",
        "review_at": "2026-10-06",
        "review_spec": json.dumps({"kind": "research"}),
    }, CLOCK)
    first = advance_reviews(tmp_path, CLOCK, {"histories": {}})
    assert first["written"] == 1
    # Simulate daily drift of P3 evidence_gaps and source_refs.
    write_json(tmp_path / "dynamic_state.json", {
        "gaps": ["slot_b", "slot_c"],
        "l2": ["slot_b", "slot_c"],
        "refs": ["ref:v2-drifted"],
    })
    second = advance_reviews(tmp_path, CLOCK + timedelta(days=1), {"histories": {}})
    assert second["written"] == 0

    # Once a manual analysis exists, daily_review_v1 must skip it completely.
    apply_operation(tmp_path, {
        "operation": "save_decision",
        "reference": "dec-manual",
        "asset": "nasdaq",
        "record_kind": "research",
        "conclusion": "Manual analysis present",
        "review_at": "2026-10-06",
    }, CLOCK)
    apply_operation(tmp_path, {
        "operation": "record_review",
        "reference": "rev-manual",
        "review_id": "dec-manual",
        "status": "awaiting_evaluation",
        "facts": "manual check",
        "conclusion": "manual partial",
        "source_refs": '["test:manual"]',
        "review_result": json.dumps({
            "supported": ["fact ok"],
            "evidence_gaps": ["still open"],
        }),
    }, CLOCK)
    third = advance_reviews(tmp_path, CLOCK + timedelta(days=2), {"histories": {}})
    assert third["written"] == 0


def test_record_review_verdict_validation_and_persistence(tmp_path):
    apply_operation(tmp_path, {
        "operation": "save_decision",
        "reference": "dec-v",
        "asset": "gold",
        "conclusion": "observe only",
        "review_at": "2026-10-06",
    }, CLOCK)
    with pytest.raises(ValueError, match="verdict无效"):
        apply_operation(tmp_path, {
            "operation": "record_review",
            "reference": "rev-bad",
            "review_id": "dec-v",
            "facts": "f",
            "conclusion": "c",
            "source_refs": '["s"]',
            "verdict": "not_a_real_verdict",
        }, CLOCK)
    assert "disciplined_hold" in VALID_VERDICTS
    saved = apply_operation(tmp_path, {
        "operation": "record_review",
        "reference": "rev-ok",
        "review_id": "dec-v",
        "facts": "observed",
        "conclusion": "disciplined hold verified",
        "source_refs": '["s"]',
        "verdict": "disciplined_hold",
    }, CLOCK)
    assert saved["verdict"] == "disciplined_hold"


def test_processor_normalizes_read_echo_fields_and_reports_invalid_keys(tmp_path):
    assert HORIZON_ALIASES["medium_term"] == "cycle"
    cleaned, warns = normalize_request_inputs("save_decision", {
        "reference": "d1",
        "summary": "read-echo summary",
        "decision_date": "2026-10-06",
        "horizon": "medium_term",
    })
    assert cleaned["conclusion"] == "read-echo summary"
    assert "summary" not in cleaned and "decision_date" not in cleaned
    assert cleaned["horizon"] == "cycle"
    assert len(warns) == 3

    path = tmp_path / "inbox/req-alias.json"
    write_json(path, {
        "version": 1,
        "operation": "save_decision",
        "inputs": {
            "reference": "dec-alias",
            "asset": "gold",
            "summary": "cleaned into conclusion",
            "decision_date": "2026-10-06",
            "horizon": "short_and_medium_term",
        },
    })
    receipt = process_one(tmp_path, path, CLOCK)
    assert receipt["status"] == "succeeded", receipt
    assert len(receipt["warnings"]) == 3
    stored = read_json(tmp_path / "data/events/dec-alias.json")
    assert stored["conclusion"] == "cleaned into conclusion"
    assert stored["horizon"] == "cycle"

    wide_warnings = []
    wide_res = validate_request({
        "version": 1,
        "operation": "save_decision",
        "inputs": {"reference": "d2", "totally_unknown_key": "x"},
    }, warnings=wide_warnings)
    assert "totally_unknown_key" not in wide_res
    assert any("totally_unknown_key" in w for w in wide_warnings)

    with pytest.raises(ValueError, match="totally_unknown_key"):
        validate_request({
            "version": 1,
            "operation": "classify_decision",
            "inputs": {"reference": "c1", "totally_unknown_key": "x"},
        })
