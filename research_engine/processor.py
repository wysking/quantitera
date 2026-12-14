# SPDX-License-Identifier: MIT
"""Validate and execute immutable workspace requests atomically; emit SHA-256 receipts."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile

from research_engine.workspace import apply_operation, now, read_json, write_json

OPERATIONS = {"save_decision", "record_review", "classify_decision", "record_evidence", "research_refresh", "status"}
FIELDS = {"reference", "asset", "note", "assets", "subjects", "topics", "aliases", "horizon", "status", "confidence", "question",
          "facts", "user_hypotheses", "model_inference", "conclusion", "invalidation", "review_at", "supersedes", "related_ids",
          "source_refs", "review_id", "target_id", "record_kind", "review_spec", "review_result", "verdict", "evidence", "factor_candidates"}
HORIZON_ALIASES = {
    "medium_term": "cycle",
    "mid_term": "cycle",
    "short_and_medium_term": "cycle",
    "medium": "cycle",
    "long_term": "structural",
    "multi_horizon": "structural",
    "long": "structural",
    "daily": "intraday",
    "today": "intraday",
    "short": "short_term",
    "weekly": "short_term",
    "event": "event_window",
}
__all__ = [
    "OPERATIONS",
    "FIELDS",
    "HORIZON_ALIASES",
    "RequestFileError",
    "normalize_request_inputs",
    "validate_request",
    "process_one",
    "process_pending",
    "main",
]


class RequestFileError(ValueError):
    """A single request cannot be trusted; the existing ledger is untouched."""

    def __init__(self, message, digest=None):
        super().__init__(message)
        self.digest = digest


def normalize_request_inputs(op: str, raw_inputs: dict) -> tuple[dict, list[str]]:
    """Apply finite, auditable alias cleaning for common read-echo fields before allowlist check."""
    inputs = dict(raw_inputs)
    warnings: list[str] = []
    if "summary" in inputs:
        summary_val = inputs.pop("summary")
        if not isinstance(summary_val, str):
            raise ValueError("summary须为字符串")
        cleaned = summary_val.strip()
        if cleaned:
            if not str(inputs.get("conclusion", "")).strip():
                inputs["conclusion"] = cleaned
            else:
                existing_note = str(inputs.get("note", "")).strip()
                inputs["note"] = f"{existing_note}\n{cleaned}" if existing_note else cleaned
        warnings.append("已将只读字段summary自动映射清洗")
    if "decision_date" in inputs:
        inputs.pop("decision_date")
        warnings.append("已忽略只读回显字段decision_date（由服务端时钟自动定日）")
    if "horizon" in inputs and isinstance(inputs["horizon"], str):
        raw_h = inputs["horizon"].strip()
        lowered = raw_h.lower()
        if lowered in HORIZON_ALIASES:
            mapped = HORIZON_ALIASES[lowered]
            inputs["horizon"] = mapped
            warnings.append(f"已将horizon别名 '{raw_h}' 归一化为 '{mapped}'")
    return inputs, warnings


def validate_request(payload: object, *, warnings: list[str] | None = None) -> dict:
    """Validate top-level request schema, operation, input field allowlist, and types."""
    if not isinstance(payload, dict) or set(payload) != {"version", "operation", "inputs"}:
        raise ValueError("请求必须包含且仅包含version、operation、inputs")
    if type(payload["version"]) is not int or payload["version"] != 1:
        raise ValueError("不支持的请求版本")
    op = payload["operation"]
    if not isinstance(op, str) or op not in OPERATIONS:
        raise ValueError(f"不支持的操作：{op!r}；合法操作：{sorted(OPERATIONS)}")
    raw_inputs = payload["inputs"]
    if not isinstance(raw_inputs, dict):
        raise ValueError("inputs须为JSON对象")
    inputs, clean_warnings = normalize_request_inputs(op, raw_inputs)
    if warnings is not None:
        warnings.extend(clean_warnings)
    unknown = sorted(set(inputs) - FIELDS)
    if unknown:
        raise ValueError(f"inputs包含无效字段：{unknown}；合法字段：{sorted(FIELDS)}")
    for name, value in inputs.items():
        if not isinstance(value, str):
            raise ValueError(f"{name}须为字符串")
    for field, operation in (("review_spec", "save_decision"), ("review_result", "record_review"), ("verdict", "record_review"), ("evidence", "record_evidence")):
        if field in inputs and op != operation:
            raise ValueError(f"{field} only supports {operation}")
    if "factor_candidates" in inputs and op not in {"save_decision", "record_review"}:
        raise ValueError("factor_candidates only supports judgements and reviews")
    return dict(inputs, operation=op)


def process_one(root: Path, path: Path, clock: datetime) -> dict:
    """Process one ``inbox/<request_id>.json`` request inside an isolated staging copy.

    Enforces regular-file and filename rules, replays unchanged receipts via
    ``request_sha256``, rejects mutated requests without overwriting prior receipts,
    executes ``apply_operation`` in a temporary directory so failures cannot
    mutate ``data/events/``, and atomically copies outputs plus ``outbox/`` receipt.
    """
    root, path = root.resolve(), path.absolute()
    if path.parent != root / "inbox" or path.is_symlink():
        raise RequestFileError("仅支持inbox中的普通JSON请求")
    request_id = path.stem
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{2,63}", request_id):
        raise RequestFileError("请求文件名须为3—64位字母、数字、横线或下划线")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    receipt_path = root / "outbox" / f"{request_id}.json"
    old = read_json(receipt_path)
    if old:
        if old.get("request_sha256") != digest:
            raise RequestFileError("已处理的请求被修改；请使用新编号，不会重放或覆盖旧回执", digest)
        return old
    receipt = {"request_id": request_id, "request_sha256": digest, "processed_at": clock.isoformat(),
        "status": "rejected", "operation": None}
    # All validation and view generation happen in a disposable copy. A rejected
    # snapshot or failed export cannot leave a partial trade in the real ledger.
    with tempfile.TemporaryDirectory(prefix="quant-request-") as temporary:
        stage = Path(temporary)
        try:
            if len(raw) > 80000:
                raise ValueError("请求超过80KB限制")
            payload = json.loads(raw)
            clean_warnings: list[str] = []
            inputs = validate_request(payload, warnings=clean_warnings)
            receipt["operation"] = inputs["operation"]
            if clean_warnings:
                receipt["warnings"] = clean_warnings
            for relative in ("data", "inputs", "config"):
                if (root / relative).exists():
                    shutil.copytree(root / relative, stage / relative)
            result = apply_operation(stage, inputs, clock, record_id=f"request-{request_id}")
            receipt.update(status="succeeded", result={
                "event_id": result.get("id") if isinstance(result, dict) else None,
                "review_feedback_path": "exports/current_state.json", "review_queue_path": "exports/review_queue.json",
                "mechanisms_path": "exports/mechanisms.json", "execution_allowed": False})
        except (ValueError, TypeError, KeyError, OSError, ArithmeticError) as exc:
            receipt["error"] = str(exc)[:1000]
        if receipt["status"] == "succeeded":
            # File system failures here abort the whole job, before git publishes.
            for relative in ("data/events", "exports"):
                if (stage / relative).exists():
                    shutil.copytree(stage / relative, root / relative, dirs_exist_ok=True)
    write_json(receipt_path, receipt)
    return receipt


def process_pending(root: Path, clock: datetime | None = None) -> list[dict]:
    """Process all sorted ``inbox/*.json`` files at one cutoff ``clock``, recording file errors safely."""
    clock = clock or now()
    receipts = []
    for path in sorted((root / "inbox").glob("*.json")):
        try:
            # One refresh has one knowledge cutoff. Artificial future timestamps
            # hide later accepted requests when the CLI exports at that cutoff.
            receipts.append(process_one(root, path, clock))
        except RequestFileError as exc:
            # Preserve any prior success receipt. Never read through symlinks,
            # and do not swallow disk/ledger integrity failures as file errors.
            identity = hashlib.sha256(json.dumps([path.name, exc.digest, str(exc)],
                                                ensure_ascii=False).encode()).hexdigest()
            relative = f"outbox/file_errors/{identity}.json"
            receipt = read_json(root / relative)
            if not receipt:
                receipt = {"request_id": path.stem, "request_sha256": exc.digest,
                    "processed_at": clock.isoformat(),
                    "status": "rejected", "operation": None, "error": str(exc),
                    "error_path": relative}
                write_json(root / relative, receipt)
            receipts.append(receipt)
    if not receipts:
        # An empty dispatch is useful for verifying the deployment.
        apply_operation(root, {"operation": "status"}, clock)
    return receipts


def main() -> int:
    """CLI entrypoint for batch-processing pending ``inbox/*.json`` requests under ``--root``."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path.cwd())
    args = parser.parse_args()
    receipts = process_pending(args.root.resolve())
    print(f"Checked {len(receipts)} request receipts. See outbox for individual results.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
