"""P3 feedback deduplication, 90-day L1 summary, and generic read-only mirror tests."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from research_engine.__main__ import initialize, main
from research_engine.mirror import MAX_BODY_CHARS, build_mirrors, export_mirror_docs
from research_engine.review_cycle import feedback_for
from research_engine.workspace import apply_operation

CLOCK = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)


def test_feedback_for_deduplicates_by_review_id_and_summarizes_90d_lessons():
    decisions = [{"id": "d1", "assets": ["gold"]}, {"id": "d2", "assets": ["gold"]}, {"id": "d3", "assets": ["all"]}]
    reviews = [
        {
            "id": "r1-old", "review_id": "rv-1", "decision_id": "d1", "assets": ["gold"],
            "recorded_at": (CLOCK - timedelta(days=20)).isoformat(),
            "status": "reviewed", "review_kind": "market", "verdict": "supported",
            "conclusion": "旧版结论", "learning": {"supported": ["ok"], "refuted": [], "errors": [], "evidence_gaps": [], "mechanisms": [], "next_hypotheses": [], "competing_explanations": []},
        },
        {
            "id": "r1-new", "review_id": "rv-1", "decision_id": "d1", "assets": ["gold"],
            "recorded_at": (CLOCK - timedelta(days=10)).isoformat(),
            "status": "reviewed", "review_kind": "market", "verdict": "refuted",
            "conclusion": "新版反驳", "learning": {"supported": [], "refuted": ["实际利率上行压制趋势"], "errors": ["低估逆风持续时间"], "evidence_gaps": [], "mechanisms": [], "next_hypotheses": [], "competing_explanations": []},
        },
        {
            "id": "r2-old-window", "review_id": "rv-2", "decision_id": "d2", "assets": ["gold"],
            "recorded_at": (CLOCK - timedelta(days=120)).isoformat(),
            "status": "reviewed", "review_kind": "market", "verdict": "mixed",
            "conclusion": "超过90天不纳入窗口", "learning": {"supported": [], "refuted": [], "errors": ["超窗旧错误"], "evidence_gaps": [], "mechanisms": [], "next_hypotheses": [], "competing_explanations": []},
        },
        {
            "id": "r3-global", "review_id": "rv-3", "decision_id": "d3", "assets": ["all"],
            "recorded_at": (CLOCK - timedelta(days=5)).isoformat(),
            "status": "reviewed", "review_kind": "research", "verdict": "disciplined_hold",
            "conclusion": "跨资产纪律", "learning": {"supported": [], "refuted": [], "errors": [], "evidence_gaps": [], "mechanisms": [], "next_hypotheses": [], "competing_explanations": []},
        },
    ]
    fb = feedback_for("gold", reviews, decisions)
    w = fb["window_90d_summary"]
    assert w["window_days"] == 90
    assert w["total_unique_reviews"] == 1
    assert w["verdict_counts"]["refuted"] == 1
    assert w["verdict_counts"]["supported"] == 0
    assert w["verdict_counts"]["mixed"] == 0
    assert len(w["error_lessons"]) == 1
    assert "低估逆风持续时间" in w["error_lessons"][0]["lesson"]
    assert fb["global_window_90d_summary"]["verdict_counts"]["disciplined_hold"] == 1


def test_generic_mirror_cli_and_zero_truncation(tmp_path):
    ws = tmp_path / "ws"
    initialize(ws)
    apply_operation(ws, {
        "operation": "save_decision", "reference": "demo-01", "asset": "demo",
        "record_kind": "research", "horizon": "short_term", "conclusion": "测试通用镜像判断",
        "review_at": CLOCK.date().isoformat(),
    }, CLOCK)
    apply_operation(ws, {"operation": "research_refresh"}, CLOCK)
    mirrors = build_mirrors(ws, CLOCK)
    assert set(mirrors) == {"protocols", "core-state", "research-workspace"}
    for key, bundle in mirrors.items():
        assert len(bundle["body"]) <= MAX_BODY_CHARS
        assert "内容已截断" not in bundle["body"]
        for c in bundle["comments"]:
            assert len(c) <= MAX_BODY_CHARS
            assert "内容已截断" not in c
    out_dir = tmp_path / "mirror_out"
    written = export_mirror_docs(mirrors, out_dir)
    assert len(written) == 3
    for path_str in written.values():
        assert Path(path_str).is_file()
    assert main(["mirror", "--workspace", str(ws), "--dry-run", "--as-of", CLOCK.isoformat()]) == 0
    root = Path(__file__).resolve().parents[1]
    assert (root / "AI_WORKFLOW.md").is_file()
    assert "已退役" in (root / "research_engine/workspace_template/CHATGPT_WORKFLOW.md").read_text(encoding="utf-8")
