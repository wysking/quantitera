"""Focused tests for 2027 calendar, wide intake cleaning, workflow filtering, and mirror isolation."""
from datetime import date, datetime, timezone
import json

from research_engine import calendar
from research_engine.__main__ import initialize
from research_engine.knowledge import build_knowledge_views
from research_engine.market_data import INSTRUMENT_SUSPENSIONS
from research_engine.mirror import _compact_review_queue
from research_engine.processor import process_one
from research_engine.review_cycle import _spec
from research_engine.workspace import apply_operation, read_json, write_json

CLOCK = datetime(2026, 12, 15, 13, 30, tzinfo=timezone.utc)


def test_2027_calendars_and_suspensions():
    assert 2027 in calendar.YEARS
    assert not calendar.is_session("US", date(2027, 1, 1))
    assert not calendar.is_session("US", date(2027, 12, 24))
    assert date(2027, 11, 26) in calendar.HALF_DAYS["US"]
    assert calendar.is_session("US", date(2027, 1, 4))
    assert not calendar.is_session("HK", date(2027, 2, 8))
    assert calendar.is_session("HK", date(2027, 2, 10))
    assert not calendar.is_session("CN", date(2027, 2, 5))
    assert not calendar.is_session("CN", date(2027, 6, 9))
    assert not calendar.is_session("CN", date(2027, 9, 15))
    assert calendar.is_session("CN", date(2027, 1, 4))
    assert "2021-10-22" in INSTRUMENT_SUSPENSIONS["512890.SS"]
    assert "2022-03-29" in INSTRUMENT_SUSPENSIONS["513500.SS"]


def test_wide_intake_cleans_market_without_checks_and_gmail_redirect(tmp_path):
    initialize(tmp_path)
    req_path = tmp_path / "inbox/chat-20261215-hsi01w.json"
    payload = {
        "version": 1,
        "operation": "save_decision",
        "inputs": {
            "reference": "decision-20261214-hsiii-swing-watch-v1",
            "asset": "hsinternet",
            "record_kind": "execution_plan",
            "horizon": "short_term",
            "as_of": "2026-12-14",
            "extra_unknown_echo": "ignored",
            "review_due_date": "2026-12-18",
            "conclusion": "观察 HSIII 1726-1745 低吸 / 1906 突破",
            "source_refs": "https://www.google.com/url?q=https%3A%2F%2Fquote.eastmoney.com%2Fgb%2FzsHSIII.html&sa=D",
            "review_spec": {
                "kind": "market",
                "checks": [],
                "milestones": ["2026-12-15: 观察支撑", "2026-12-18: 复核结果"],
            },
        },
    }
    write_json(req_path, payload)
    receipt = process_one(tmp_path, req_path, CLOCK)
    assert receipt["status"] == "succeeded", receipt
    warnings_text = " | ".join(receipt.get("warnings", []))
    assert "降级为 research" in warnings_text
    assert "Gmail 重定向" in warnings_text
    assert "extra_unknown_echo" in warnings_text

    saved = read_json(tmp_path / "exports/knowledge/decision-20261214-hsiii-swing-watch-v1.json")
    assert saved["review_spec"]["kind"] == "research"
    assert saved["review_at"] == "2026-12-18"
    assert saved["source_refs"] == ["https://quote.eastmoney.com/gb/zsHSIII.html"]
    assert saved["review_spec"]["milestones"][0] == {"date": "2026-12-15", "condition": "观察支撑"}


def test_workflow_memos_filtered_and_chatgpt_wording_removed(tmp_path):
    initialize(tmp_path)
    events = [
        {
            "id": "memo-workflow-1",
            "type": "discussion_decision",
            "decision_date": "2026-10-01",
            "recorded_at": "2026-10-01T00:00:00+00:00",
            "assets": ["all"],
            "record_kind": "workflow",
            "status": "active",
            "conclusion": "maintenance note",
            "review_at": "2026-12-15",
        },
        {
            "id": "memo-market-1",
            "type": "discussion_decision",
            "decision_date": "2026-12-14",
            "recorded_at": "2026-12-14T00:00:00+00:00",
            "assets": ["hsinternet"],
            "record_kind": "execution_plan",
            "status": "active",
            "conclusion": "swing watch",
            "review_at": "2026-12-18",
        },
    ]
    views = build_knowledge_views(tmp_path, events, CLOCK.isoformat())
    ids = [x["id"] for x in views["review_queue"]]
    assert "memo-workflow-1" not in ids
    assert "memo-market-1" in ids
    spec, _ = _spec(tmp_path, {}, {"record_kind": "research"})
    assert "ChatGPT" not in json.dumps(spec, ensure_ascii=False)


def test_mirror_review_queue_isolates_forward_from_next_pending():
    items = [
        {"id": f"forward-{i:02d}", "source": "v6_forward_observation", "status": "pending", "review_at": "2026-12-16"}
        for i in range(20)
    ]
    items.append({"id": "decision-human-1", "source": "discussion_decision", "status": "pending", "review_at": "2026-12-18"})
    compact = _compact_review_queue({"generated_at": CLOCK.isoformat(), "items": items})
    assert compact["counts"]["pending_forward"] == 20
    assert compact["counts"]["pending_human"] == 1
    assert [x["id"] for x in compact["next_pending"]] == ["decision-human-1"]


def test_record_review_allows_l2_attribution_notes_field(tmp_path):
    initialize(tmp_path)
    apply_operation(tmp_path, {
        "operation": "save_decision",
        "reference": "dec-l2-test",
        "asset": "nasdaq",
        "conclusion": "test",
        "review_at": "2026-12-15",
    }, CLOCK)
    req_path = tmp_path / "inbox/rev-l2-test.json"
    write_json(req_path, {
        "version": 1,
        "operation": "record_review",
        "inputs": {
            "reference": "rev-l2-test-1",
            "review_id": "dec-l2-test",
            "verdict": "inconclusive",
            "facts": "observed",
            "conclusion": "done",
            "source_refs": ["https://example.org/a"],
            "l2_attribution_notes": ["macro gap noted"],
        },
    })
    receipt = process_one(tmp_path, req_path, CLOCK)
    assert receipt["status"] == "succeeded", receipt
