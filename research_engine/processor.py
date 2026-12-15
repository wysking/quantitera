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
from urllib.parse import parse_qs, urlsplit

from research_engine.workspace import apply_operation, now, read_json, write_json

OPERATIONS = {"save_decision", "record_review", "classify_decision", "record_evidence", "research_refresh", "status"}
FIELDS = {"reference", "asset", "note", "assets", "subjects", "topics", "aliases", "horizon", "status", "confidence", "question",
          "facts", "user_hypotheses", "model_inference", "conclusion", "invalidation", "review_at", "supersedes", "related_ids",
          "source_refs", "review_id", "target_id", "record_kind", "review_spec", "review_result", "verdict", "evidence",
          "factor_candidates", "l2_attribution_notes"}
WIDE_INTAKE_OPERATIONS = {"save_decision", "record_review"}
JSON_STR_FIELDS = {
    "assets", "subjects", "topics", "aliases", "supersedes", "related_ids",
    "source_refs", "review_spec", "review_result", "factor_candidates", "l2_attribution_notes",
}
_GMAIL_REDIRECT_RE = re.compile(r"https?://(?:www\.)?google\.com/url\?[^\s\"'\])>]+")
_NAIVE_DT_RE = re.compile(r"^(\d{4})[-/](\d{2})[-/](\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)$")
_SLASH_DATE_RE = re.compile(r"^(\d{4})/(\d{2})/(\d{2})$")
_MILESTONE_STR_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[\s:：\-—]+(.+)$")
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


def _unwrap_gmail_redirect(text: str, warnings: list[str] | None = None) -> str:
    """Strip Gmail/Google ``google.com/url?q=...`` redirect wrappers inside text."""
    replaced = False

    def _sub(match: re.Match[str]) -> str:
        nonlocal replaced
        raw_url = match.group(0)
        try:
            query = parse_qs(urlsplit(raw_url).query)
            target = (query.get("q") or query.get("url") or [None])[0]
        except ValueError:
            return raw_url
        if target and re.match(r"^https?://", target):
            replaced = True
            return target
        return raw_url

    out = _GMAIL_REDIRECT_RE.sub(_sub, text)
    if replaced and warnings is not None and "已自动剥离 Gmail 重定向链接外壳" not in warnings:
        warnings.append("已自动剥离 Gmail 重定向链接外壳")
    return out


def _clean_nested_strings(value: object, warnings: list[str]) -> object:
    if isinstance(value, str):
        return _unwrap_gmail_redirect(value, warnings)
    if isinstance(value, list):
        return [_clean_nested_strings(x, warnings) for x in value]
    if isinstance(value, dict):
        return {k: _clean_nested_strings(v, warnings) for k, v in value.items()}
    return value


def _normalize_source_refs(raw: object, warnings: list[str]) -> str:
    if isinstance(raw, list):
        items = [str(_unwrap_gmail_redirect(str(x), warnings)).strip() for x in raw if str(x).strip()]
        warnings.append("已将 source_refs 原生数组序列化为 JSON 字符串")
        return json.dumps(items, ensure_ascii=False)
    text = str(raw).strip()
    if not text:
        return "[]"
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                items = [_unwrap_gmail_redirect(str(x), warnings).strip() for x in parsed if str(x).strip()]
                return json.dumps(items, ensure_ascii=False)
        except json.JSONDecodeError:
            pass
    cleaned = _unwrap_gmail_redirect(text, warnings)
    md_match = re.fullmatch(r"\[[^\]]*\]\((https?://[^)\s]+)\)", cleaned)
    if md_match:
        items = [md_match.group(1)]
    elif "," in cleaned and "://" not in cleaned:
        items = [p.strip() for p in cleaned.split(",") if p.strip()]
    else:
        items = [p.strip() for p in re.split(r"[\n;]+|,(?=\s*https?://)", cleaned) if p.strip()]
    warnings.append("已将 source_refs 规范化为 JSON 字符串数组")
    return json.dumps(items, ensure_ascii=False)


def _normalize_review_spec(inputs: dict, warnings: list[str]) -> None:
    raw = inputs.get("review_spec")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        inputs.pop("review_spec", None)
        return
    if isinstance(raw, dict):
        spec = dict(_clean_nested_strings(raw, warnings))
        warnings.append("已将 review_spec 原生对象序列化为 JSON 字符串")
    elif isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(parsed, dict):
            return
        spec = dict(_clean_nested_strings(parsed, warnings))
    else:
        return
    # 过滤 5 个列表字段中的纯空白项
    for field in ("errors", "evidence_gaps", "mechanisms", "next_hypotheses", "competing_explanations"):
        if isinstance(spec.get(field), list):
            cleaned = [str(x).strip() for x in spec[field] if str(x).strip()]
            spec[field] = cleaned
    # milestones 简写字符串自动拆分
    if isinstance(spec.get("milestones"), list):
        norm_ms = []
        ms_converted = False
        for item in spec["milestones"]:
            if isinstance(item, str):
                m = _MILESTONE_STR_RE.match(item.strip())
                if m:
                    norm_ms.append({"date": m.group(1), "condition": m.group(2).strip()})
                    ms_converted = True
                    continue
            norm_ms.append(item)
        spec["milestones"] = norm_ms
        if ms_converted:
            warnings.append("已将 review_spec.milestones 字符串简写转为 {date, condition} 对象")
    # 核心容错：kind=market 缺 checks 或为空数组时，自动降级为 research
    checks = spec.get("checks")
    if spec.get("kind") == "market" and (not isinstance(checks, list) or len(checks) == 0):
        spec["kind"] = "research"
        spec.pop("checks", None) if checks is None else None
        warnings.append("review_spec.kind=market 缺少 checks，已自动降级为 research")
    # 缺 review_at 时从 checks 最大 end 或 milestones 最早 date 自动补齐
    if not str(inputs.get("review_at") or "").strip():
        inferred = None
        if isinstance(spec.get("checks"), list) and spec["checks"]:
            ends = [str(c.get("end") or "") for c in spec["checks"] if isinstance(c, dict) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(c.get("end") or ""))]
            if ends:
                inferred = max(ends)
        if not inferred and isinstance(spec.get("milestones"), list) and spec["milestones"]:
            dates = [str(m.get("date") or "") for m in spec["milestones"] if isinstance(m, dict) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(m.get("date") or ""))]
            if dates:
                inferred = min(dates)
        if inferred:
            inputs["review_at"] = inferred
            warnings.append(f"缺少 review_at，已按 review_spec 自动补齐为 '{inferred}'")
    inputs["review_spec"] = json.dumps(spec, ensure_ascii=False)


def _normalize_review_result(inputs: dict, warnings: list[str]) -> None:
    raw = inputs.get("review_result")
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        inputs.pop("review_result", None)
        return
    if isinstance(raw, dict):
        res = dict(_clean_nested_strings(raw, warnings))
        warnings.append("已将 review_result 原生对象序列化为 JSON 字符串")
    elif isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(parsed, dict):
            return
        res = dict(_clean_nested_strings(parsed, warnings))
    else:
        return
    for key, val in list(res.items()):
        if isinstance(val, list):
            res[key] = [str(x).strip() for x in val if str(x).strip()]
    inputs["review_result"] = json.dumps(res, ensure_ascii=False)


def normalize_request_inputs(op: str, raw_inputs: dict) -> tuple[dict, list[str]]:
    """Apply finite, auditable alias cleaning; enable wide intake for decision/review notes."""
    inputs = dict(raw_inputs)
    warnings: list[str] = []
    wide = op in WIDE_INTAKE_OPERATIONS

    if "summary" in inputs:
        summary_val = inputs.pop("summary")
        if not isinstance(summary_val, str):
            if wide:
                summary_val = "" if summary_val is None else str(summary_val)
            else:
                raise ValueError("summary须为字符串")
        cleaned = summary_val.strip()
        if cleaned:
            if not str(inputs.get("conclusion", "")).strip():
                inputs["conclusion"] = cleaned
            else:
                existing_note = str(inputs.get("note", "")).strip()
                inputs["note"] = f"{existing_note}\n{cleaned}" if existing_note else cleaned
        warnings.append("已将只读字段summary自动映射清洗")

    for echo_key in ("decision_date", "as_of"):
        if echo_key in inputs and (wide or echo_key == "decision_date"):
            inputs.pop(echo_key)
            warnings.append(f"已忽略只读回显字段{echo_key}（由服务端时钟自动定日）")

    if wide and "review_due_date" in inputs:
        due_val = inputs.pop("review_due_date")
        if not str(inputs.get("review_at") or "").strip() and due_val is not None:
            inputs["review_at"] = str(due_val).strip()
            warnings.append("已将 review_due_date 别名映射为 review_at")
        else:
            warnings.append("已忽略冗余别名字段 review_due_date")

    if wide:
        unknown = sorted(set(inputs) - FIELDS)
        if unknown:
            for key in unknown:
                inputs.pop(key, None)
            warnings.append(f"已忽略未知多余字段：{unknown}")
        for key in list(inputs):
            if inputs[key] is None:
                inputs.pop(key)
        if "source_refs" in inputs:
            inputs["source_refs"] = _normalize_source_refs(inputs["source_refs"], warnings)
        if op == "save_decision":
            if "review_spec" in inputs:
                _normalize_review_spec(inputs, warnings)
            if isinstance(inputs.get("asset"), str) and "," in inputs["asset"]:
                split_assets = [p.strip() for p in inputs["asset"].split(",") if p.strip()]
                if split_assets:
                    existing = inputs.get("assets")
                    merged: list[str] = []
                    if isinstance(existing, list):
                        merged.extend(str(x).strip() for x in existing if str(x).strip())
                    elif isinstance(existing, str) and existing.strip():
                        try:
                            p = json.loads(existing)
                            merged.extend(str(x).strip() for x in p if str(x).strip()) if isinstance(p, list) else merged.append(existing.strip())
                        except json.JSONDecodeError:
                            merged.extend(x.strip() for x in existing.split(",") if x.strip())
                    for a in split_assets:
                        if a not in merged:
                            merged.append(a)
                    inputs["assets"] = json.dumps(merged, ensure_ascii=False)
                    inputs["asset"] = "all"
                    warnings.append("已将逗号拼接的多资产 asset 拆分移入 assets 并将 asset 设为 'all'")
        if op == "record_review" and "review_result" in inputs:
            _normalize_review_result(inputs, warnings)
        # 原生数组/对象统一转 JSON 字符串；其余标量转字符串
        for key in list(inputs):
            val = inputs[key]
            if isinstance(val, (list, dict)) and key in JSON_STR_FIELDS:
                inputs[key] = json.dumps(_clean_nested_strings(val, warnings), ensure_ascii=False)
                warnings.append(f"已将 {key} 原生 JSON 数组/对象序列化为字符串")
            elif not isinstance(val, str):
                inputs[key] = str(val)
                warnings.append(f"已将 {key} 非字符串值转换为字符串")
        # 文本字段剥离 Gmail 重定向外壳
        for text_key in ("note", "conclusion", "facts", "question", "invalidation"):
            if isinstance(inputs.get(text_key), str) and "google.com/url?" in inputs[text_key]:
                inputs[text_key] = _unwrap_gmail_redirect(inputs[text_key], warnings)
        # review_at 日期格式规范化与缺失时区补齐
        if isinstance(inputs.get("review_at"), str):
            rat = inputs["review_at"].strip()
            m_slash = _SLASH_DATE_RE.match(rat)
            m_dt = _NAIVE_DT_RE.match(rat)
            if m_slash:
                inputs["review_at"] = f"{m_slash.group(1)}-{m_slash.group(2)}-{m_slash.group(3)}"
                warnings.append(f"已将 review_at 斜杠日期 '{rat}' 规范为 '{inputs['review_at']}'")
            elif m_dt:
                inputs["review_at"] = f"{m_dt.group(1)}-{m_dt.group(2)}-{m_dt.group(3)}T{m_dt.group(4)}+08:00"
                warnings.append(f"已为无时区 review_at '{rat}' 自动补齐 +08:00")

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
    for field, operation in (
        ("review_spec", "save_decision"),
        ("review_result", "record_review"),
        ("verdict", "record_review"),
        ("l2_attribution_notes", "record_review"),
        ("evidence", "record_evidence"),
    ):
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
