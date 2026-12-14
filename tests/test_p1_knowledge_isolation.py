"""P1 tests: forward observation isolation from active_decisions and global/asset feedback split."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from research_engine.knowledge import build_knowledge_views
from research_engine.review_cycle import LEARNING_FIELDS, feedback_for

CLOCK = datetime(2026, 10, 10, 12, 0, tzinfo=timezone(timedelta(hours=8)))


def test_forward_observations_isolated_from_active_decisions_and_counted_separately(tmp_path):
    events = [
        {
            "id": "human-gold-1",
            "type": "discussion_decision",
            "asset": "gold",
            "assets": ["gold"],
            "conclusion": "Human gold research decision",
            "status": "active",
            "recorded_at": (CLOCK - timedelta(days=5)).isoformat(),
        },
    ]
    # Add 25 newer synthetic v6_forward_observation records that previously crowded out all human decisions.
    for i in range(25):
        events.append({
            "id": f"forward-{i:04d}",
            "type": "discussion_decision",
            "source_kind": "v6_forward_observation",
            "asset": "gold",
            "assets": ["gold"],
            "conclusion": f"Forward proxy observation {i}",
            "status": "active",
            "recorded_at": (CLOCK - timedelta(hours=25 - i)).isoformat(),
        })
    views = build_knowledge_views(tmp_path, events, CLOCK.isoformat())
    gold_state = views["current_state"]["gold"]
    assert gold_state["count"] == 1
    assert gold_state["forward_observation_count"] == 25
    assert [d["id"] for d in gold_state["active_decisions"]] == ["human-gold-1"]
    assert not any(d["id"].startswith("forward-") for d in gold_state["active_decisions"])
    # Detail file still exists for backward-compatible audit links.
    assert (tmp_path / "exports/knowledge/forward-0000.json").is_file()


def test_feedback_for_splits_asset_specific_and_global_all_records():
    def rev(rid, assets, hours_ago, status="reviewed", verdict="supported"):
        return {
            "id": f"ev-{rid}",
            "review_id": rid,
            "decision_id": rid,
            "assets": assets,
            "recorded_at": (CLOCK - timedelta(hours=hours_ago)).isoformat(),
            "status": status,
            "verdict": verdict,
            "conclusion": f"conclusion {rid}",
            "learning": {k: [] for k in LEARNING_FIELDS},
        }

    reviews = [
        rev("gold-only-1", ["gold"], 10),
        rev("gold-only-2", ["gold"], 12),
        *[rev(f"all-only-{i}", ["all"], i) for i in range(6)],
    ]
    gold_fb = feedback_for("gold", reviews, [])
    assert [r["review_id"] for r in gold_fb["recent_completed"]] == ["gold-only-1", "gold-only-2"]
    assert len(gold_fb["global_completed"]) == 5
    assert gold_fb["counts"]["recent_completed"] == 2
    assert gold_fb["counts"]["global_completed"] == 6

    all_fb = feedback_for("all", reviews, [])
    assert len(all_fb["recent_completed"]) == 5
    assert all_fb["global_completed"] == []
