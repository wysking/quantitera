# SPDX-License-Identifier: MIT
"""Append-only workspace event ledger, atomic LF JSON persistence, and operations."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import re
from research_engine.knowledge import build_knowledge_views, RECORD_KINDS

UTC8 = timezone(timedelta(hours=8))
__all__ = [
    "UTC8",
    "now",
    "write_json",
    "read_json",
    "identifier",
    "events",
    "append_event",
    "save_decision",
    "factor_candidates",
    "evidence_refs",
    "record_review",
    "classify_decision",
    "context",
    "apply_operation",
]


def now() -> datetime:
    """Return the current wall-clock timestamp in ``UTC+8``."""
    return datetime.now(UTC8)


def write_json(path: Path, value: object) -> None:
    """Atomically write UTF-8 JSON with deterministic LF newlines via temp-file replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n"
    temp = path.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8", newline="\n")
    temp.replace(path)


def read_json(path: Path, default=None):
    """Read and parse UTF-8 JSON from ``path``, returning ``default`` if absent."""
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def identifier(value: str) -> str:
    """Validate a ledger identifier matching ``[A-Za-z0-9][A-Za-z0-9_-]{2,79}``."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{2,79}", value):
        raise ValueError("记录编号须为3—80位字母、数字、横线或下划线")
    return value


def events(root: Path) -> list[dict]:
    """Load all persisted event JSON files from ``data/events`` in sorted filename order."""
    return [read_json(p) for p in sorted((root / "data/events").glob("*.json"))]


def append_event(root: Path, event: dict, clock: datetime) -> dict:
    """Append an immutable event to ``data/events/<id>.json``; reject conflicting rewrites.

    If an identical payload (ignoring ``recorded_at``) already exists at the same
    ID, returns the existing record idempotently without overwriting it.
    """
    key = identifier(event["id"])
    path = root / "data/events" / f"{key}.json"
    previous = read_json(path)
    if previous:
        if {k: v for k, v in previous.items() if k != "recorded_at"} == event:
            return previous
        raise ValueError("编号已存在但内容不同；不会覆盖原记录")
    event = dict(event, recorded_at=clock.isoformat())
    write_json(path, event)
    return event


def save_decision(root: Path, inputs: dict, clock: datetime) -> dict:
    """Validate and append a ``discussion_decision`` event with optional ``review_spec``.

    Requires ``review_at`` whenever ``review_spec`` is supplied, validates
    ``status``/``horizon``/``record_kind`` enums and list fields, optionally calls
    the provider ``factor_candidates`` capability, and fixes ``execution_status='not_confirmed'``.
    """
    from research_engine.review_cycle import parse_spec
    review_spec = parse_spec(inputs.get("review_spec"))
    from research_engine.knowledge import RECORD_KINDS, VALID_HORIZONS, VALID_STATUSES, _list
    for field, choices, default in (("status", VALID_STATUSES, "active"),
                                   ("horizon", VALID_HORIZONS, "unspecified"),
                                   ("record_kind", RECORD_KINDS, "unclassified")):
        actual = inputs.get(field, default)
        if actual not in choices:
            raise ValueError(f"讨论{field}无效（收到：{actual!r}；合法值：{sorted(choices)}）")
    for field in ("assets", "subjects", "topics", "aliases", "supersedes", "related_ids", "source_refs"):
        _list(inputs.get(field))
    asset = inputs.get("asset", "all")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", asset):
        raise ValueError("asset must be an explicit workspace subject identifier")
    note = str(inputs.get("note", "")).strip()
    conclusion = str(inputs.get("conclusion", "")).strip()
    if not (note or conclusion) or len(note) > 12000 or len(conclusion) > 12000:
        raise ValueError("讨论结论不能为空，单字段最多12000字符")
    event = {
        "id": identifier(inputs.get("reference", "")), "type": "discussion_decision",
        "schema_version": 3, "asset": asset, "assets": inputs.get("assets", ""),
        "subjects": inputs.get("subjects", ""), "topics": inputs.get("topics", ""),
        "aliases": inputs.get("aliases", ""), "horizon": inputs.get("horizon", "unspecified"),
        "record_kind": inputs.get("record_kind", "unclassified"),
        "status": inputs.get("status", "active"), "confidence": inputs.get("confidence", "working"),
        "question": inputs.get("question", ""), "facts": inputs.get("facts", ""),
        "user_hypotheses": inputs.get("user_hypotheses", ""),
        "model_inference": inputs.get("model_inference", ""),
        "conclusion": conclusion or note, "invalidation": inputs.get("invalidation", ""),
        "review_at": inputs.get("review_at") or None,
        "supersedes": inputs.get("supersedes", ""), "related_ids": inputs.get("related_ids", ""),
        "source_refs": inputs.get("source_refs", ""), "note": note,
        "execution_status": "not_confirmed",
    }
    if review_spec:
        if not event["review_at"]:
            raise ValueError("登记验证条件必须填写review_at")
        event["review_spec"] = review_spec
    candidates = factor_candidates(root, inputs, clock, event)
    if candidates:
        event["factor_candidates"] = candidates
    return append_event(root, event, clock)


def factor_candidates(root: Path, inputs: dict, clock: datetime, event: dict) -> list:
    """Validate optional candidate-factor payloads via the provider's existing pipeline."""
    # The workspace's existing factor system owns definition and eligibility.
    if not inputs.get("factor_candidates"):
        return []
    from research_engine.integration import optional
    candidates = json.loads(inputs["factor_candidates"])
    if not isinstance(candidates, list) or len(candidates) > 10:
        raise ValueError("factor_candidates must be an array with at most 10 entries")
    result = optional(root, clock, "factor_candidates", candidates=candidates, event=event)
    if not isinstance(result, list):
        raise ValueError("workspace has no configured candidate-factor pipeline")
    return result


def evidence_refs(value: str) -> list[str]:
    """Parse and validate a non-empty JSON string array of traceable ``source_refs``."""
    refs = json.loads(value or "[]")
    if not isinstance(refs, list) or not refs or any(not isinstance(x, str) or not x.strip() for x in refs):
        raise ValueError("source_refs须为非空JSON字符串数组，注明可追溯证据")
    return refs


def record_review(root: Path, inputs: dict, clock: datetime) -> dict:
    """Validate and append a manual or scoped ``review_completion`` event.

    Verifies the target review task is currently ``due`` or ``awaiting_evaluation``
    (preventing premature or duplicate closure), preserves original decision
    metadata, and enforces ``evidence_gaps`` when ``status='awaiting_evaluation'``.
    """
    from research_engine.review_cycle import VALID_VERDICTS, parse_result, review_metadata
    key = identifier(inputs.get("reference", ""))
    review_id = str(inputs.get("review_id", ""))
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,200}", review_id):
        raise ValueError("复盘编号无效")
    facts, conclusion = (str(inputs.get(field, "")).strip() for field in ("facts", "conclusion"))
    if not facts or not conclusion or max(len(facts), len(conclusion)) > 12000:
        raise ValueError("完成复盘必须提供事实与结论，单字段最多12000字符")
    status = inputs.get("status", "reviewed")
    if status not in {"reviewed", "awaiting_evaluation"}:
        raise ValueError("复盘状态须为reviewed或awaiting_evaluation")
    verdict_raw = str(inputs.get("verdict") or "").strip()
    if verdict_raw and verdict_raw not in VALID_VERDICTS:
        raise ValueError(f"复盘verdict无效（收到：{verdict_raw!r}；合法值：{sorted(VALID_VERDICTS)}）")
    learning = parse_result(inputs.get("review_result"))
    if status == "awaiting_evaluation" and (not learning or not learning["evidence_gaps"]):
        raise ValueError("待评价复盘必须列明evidence_gaps")
    event = {"id": key, "type": "review_completion", "review_id": review_id,
             "facts": facts, "conclusion": conclusion,
             "source_refs": evidence_refs(inputs.get("source_refs", "")),
             "note": str(inputs.get("note", ""))[:4000], "status": status,
             "execution_status": "not_inferred"}
    if verdict_raw:
        event["verdict"] = verdict_raw
    if learning is not None:
        event["learning"] = learning
    l2_raw = inputs.get("l2_attribution_notes")
    if l2_raw:
        parsed_l2 = json.loads(l2_raw) if isinstance(l2_raw, str) else l2_raw
        if not isinstance(parsed_l2, list) or any(not isinstance(x, str) or not x.strip() for x in parsed_l2):
            raise ValueError("l2_attribution_notes须为字符串数组")
        event["l2_attribution_notes"] = parsed_l2
    previous = read_json(root / "data/events" / f"{key}.json")
    if previous:
        candidates = factor_candidates(root, inputs, clock, previous)
        if candidates:
            event["factor_candidates"] = candidates
        if any(previous.get(k) != v for k, v in event.items()) or previous.get("factor_candidates", []) != candidates:
            raise ValueError("编号已存在但内容不同；不会覆盖原记录")
        return previous
    target = next((item for item in context(root, clock)["review_queue"] if item["id"] == review_id), None)
    if target is None:
        raise ValueError("待复盘事项不存在或已完成；不能重复关闭")
    if target["status"] not in {"due", "awaiting_evaluation"}:
        raise ValueError("复盘窗口尚未成熟，不能提前完成")
    event.update(review_metadata(root, target))
    if not event["original"]:
        raise ValueError("找不到原始判断，不能完成复盘")
    candidates = factor_candidates(root, inputs, clock, event)
    if candidates:
        event["factor_candidates"] = candidates
    return append_event(root, event, clock)


def classify_decision(root: Path, inputs: dict, clock: datetime) -> dict:
    """Append a ``knowledge_annotation`` to classify, archive, or expire a decision."""
    key, target = identifier(inputs.get("reference", "")), identifier(inputs.get("target_id", ""))
    kind, status = str(inputs.get("record_kind", "")), str(inputs.get("status", ""))
    if kind and kind not in RECORD_KINDS:
        raise ValueError("未知记录类别")
    if status not in {"", "archived", "expired"} or not (kind or status):
        raise ValueError("整理只支持分类、归档或标记过期，不得复活已替代记录")
    note = str(inputs.get("note", "")).strip()
    if not note or len(note) > 4000:
        raise ValueError("整理必须说明依据，最多4000字符")
    event = {"id": key, "type": "knowledge_annotation", "target_id": target,
             "record_kind": kind, "status": status, "note": note,
             "source_refs": evidence_refs(inputs.get("source_refs", ""))}
    if (root / "data/events" / f"{key}.json").exists():
        return append_event(root, event, clock)
    context(root, clock)
    if not (root / "exports/knowledge" / f"{target}.json").exists():
        raise ValueError("找不到要整理的原始结论")
    return append_event(root, event, clock)


def context(root: Path, clock: datetime) -> dict:
    """Merge read-only provider history with local events at ``clock`` and rebuild knowledge views."""
    from research_engine.calendar import aware
    from research_engine.integration import history
    aware(clock)
    combined = {}
    for event in [*history(root, clock), *events(root)]:
        if event["id"] in combined and combined[event["id"]] != event:
            raise ValueError("workspace/provider event identity collision")
        combined[event["id"]] = event
    known = [e for e in combined.values() if datetime.fromisoformat(e["recorded_at"]) <= clock]
    return build_knowledge_views(root, known, clock.isoformat())


def apply_operation(root: Path, inputs: dict, clock: datetime, record_id: str | None = None):
    """Execute a validated workspace operation and rebuild knowledge, mechanisms, and exports."""
    from research_engine.review_cycle import advance_reviews
    from research_engine.evidence import record
    operation = inputs["operation"]
    handlers = {
        "save_decision": lambda: save_decision(root, inputs, clock),
        "record_review": lambda: record_review(root, inputs, clock),
        "classify_decision": lambda: classify_decision(root, inputs, clock),
        "record_evidence": lambda: record(root, inputs, clock),
        "research_refresh": lambda: advance_reviews(root, clock),
        "status": lambda: None,
    }
    if operation not in handlers:
        raise ValueError("unsupported research operation")
    result = handlers[operation]()
    context(root, clock)
    from research_engine.mechanisms import export
    export(root, clock)
    from research_engine.integration import export as export_workspace
    export_workspace(root, clock)
    return result
