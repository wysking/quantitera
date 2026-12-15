# SPDX-License-Identifier: MIT
"""Generic read-only 3-bundle mirror generator for any QuantItera workspace."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

MAX_BODY_CHARS = 58_000
MIRROR_SPECS = (
    ("protocols", "[QuantItera Mirror] 1. 协议与指令（只读镜像）"),
    ("core-state", "[QuantItera Mirror] 2. 核心状态与最新回执（只读镜像）"),
    ("research-workspace", "[QuantItera Mirror] 3. 复盘队列、成绩与资产摘要（只读镜像）"),
)
DOC_EXPORT_NAMES = {
    "protocols": "Quant-1-协议与指令.md",
    "core-state": "Quant-2-核心状态与最新回执.md",
    "research-workspace": "Quant-3-研究报告与个人闭环.md",
}


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace").strip() if path.is_file() else ""


def _read_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    suffix = "\n\n... [内容已截断以符合长度上限；完整文件仍在工作空间对应路径] ..."
    return text[:max(limit - len(suffix), 0)].rstrip() + suffix


def _code_section(title: str, lang: str, content: str, limit: int = MAX_BODY_CHARS) -> str:
    header = f"### {title}\n\n```{lang}\n"
    footer = "\n```"
    return header + _clip(content.strip() or "(空)", max(limit - len(header) - len(footer), 200)) + footer


def _md_section(title: str, content: str, limit: int = MAX_BODY_CHARS) -> str:
    header = f"### {title}\n\n"
    return header + _clip(content.strip() or "(空)", max(limit - len(header), 200))


def _pack_sections(sections: list[str], header: str = "", max_chars: int = MAX_BODY_CHARS) -> list[str]:
    clean = [s.strip() for s in sections if s and s.strip()]
    if not clean:
        return [_clip(header.strip(), max_chars)] if header.strip() else []
    chunks: list[str] = []
    prefix = (header.strip() + "\n\n") if header.strip() else ""
    current = prefix
    for sec in clean:
        candidate = (current + "\n\n---\n\n" + sec) if current and current != prefix else (current + sec)
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current and current != prefix:
                chunks.append(current.strip())
                current = sec if len(sec) <= max_chars else _clip(sec, max_chars)
            else:
                chunks.append(_clip(prefix + sec, max_chars))
                current = ""
    if current and current != prefix:
        chunks.append(_clip(current.strip(), max_chars))
    return chunks


def _compact_current_state(data: Any, *, per_asset_limit: int = 8) -> dict[str, Any] | None:
    if not isinstance(data, dict) or not isinstance(data.get("assets"), dict):
        return None
    assets: dict[str, Any] = {}
    for asset, val in sorted(data["assets"].items()):
        if not isinstance(val, dict):
            continue
        fb = val.get("review_feedback") or {}
        assets[asset] = {
            "count": val.get("count", 0),
            "forward_observation_count": val.get("forward_observation_count", 0),
            "active_decisions": [
                {
                    "id": d.get("id"),
                    "decision_date": d.get("decision_date"),
                    "horizon": d.get("horizon"),
                    "status": d.get("status"),
                    "summary": str(d.get("summary") or "")[:180],
                }
                for d in (val.get("active_decisions") or [])[:per_asset_limit]
                if isinstance(d, dict) and d.get("source_kind") != "v6_forward_observation"
            ],
            "review_feedback": {
                "counts": fb.get("counts"),
                "window_90d_summary": fb.get("window_90d_summary"),
                "global_window_90d_summary": fb.get("global_window_90d_summary"),
            },
        }
    return {"schema_version": data.get("schema_version"), "generated_at": data.get("generated_at"), "assets": assets}


def _compact_review_queue(data: Any, *, pending_limit: int = 15) -> dict[str, Any] | None:
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return None
    items = [x for x in data["items"] if isinstance(x, dict)]
    due = [x for x in items if x.get("status") == "due"]
    awaiting = [x for x in items if x.get("status") == "awaiting_evaluation"]
    pending = sorted(
        (x for x in items if x.get("status") == "pending"),
        key=lambda x: str(x.get("review_at") or "9999-99-99"),
    )
    is_fwd = lambda x: x.get("source") == "v6_forward_observation" or str(x.get("id") or "").startswith("forward-")
    human_pending = [x for x in pending if not is_fwd(x)]
    forward_pending_count = len(pending) - len(human_pending)
    slim = lambda x: {
        "id": x.get("id"),
        "assets": x.get("assets"),
        "decision_date": x.get("decision_date"),
        "review_at": x.get("review_at"),
        "status": x.get("status"),
    }
    return {
        "generated_at": data.get("generated_at"),
        "counts": {
            "total": len(items),
            "due": len(due),
            "awaiting_evaluation": len(awaiting),
            "pending": len(pending),
            "pending_human": len(human_pending),
            "pending_forward": forward_pending_count,
        },
        "due": [slim(x) for x in due],
        "awaiting_evaluation": [slim(x) for x in awaiting],
        "next_pending": [slim(x) for x in human_pending[:pending_limit]],
    }


def _recent_outbox(directory: Path, limit: int = 8) -> list[tuple[str, str]]:
    if not directory.is_dir():
        return []
    rows = []
    for path in directory.glob("*.json"):
        data = _read_json(path)
        stamp = str(data.get("processed_at") or "") if isinstance(data, dict) else ""
        rows.append((stamp, path.name, _read_text(path)))
    rows.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [(name, text) for _, name, text in rows[:limit]]


def build_mirrors(workspace_root: Path, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Assemble 3 read-only markdown bundles bounded by ``MAX_BODY_CHARS``."""
    root = Path(workspace_root)
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    notice = f"> 只读镜像（禁止手动修改）；同步时间：`{stamp}`；写入请向 `inbox/<request_id>.json` 提交标准 JSON 信封。"

    proto_text = _read_text(root / "AI_WORKFLOW.md")
    proto_body = _clip(
        f"<!-- quantitera-mirror:protocols -->\n{notice}\n\n" + _md_section("AI_WORKFLOW.md", proto_text, MAX_BODY_CHARS - 500),
        MAX_BODY_CHARS,
    )

    core_sections = [
        _code_section("exports/manifest.json", "json", _read_text(root / "exports/manifest.json"), limit=15_000),
    ]
    cs = _compact_current_state(_read_json(root / "exports/current_state.json"))
    if cs is not None:
        core_sections.append(_code_section("exports/current_state.json (compacted)", "json", json.dumps(cs, ensure_ascii=False, indent=2), limit=35_000))
    for name, txt in _recent_outbox(root / "outbox", limit=8):
        core_sections.append(_code_section(f"outbox/{name}", "json", txt, limit=10_000))
    core_chunks = _pack_sections(core_sections, header=f"<!-- quantitera-mirror:core-state -->\n{notice}", max_chars=MAX_BODY_CHARS)

    ws_sections = []
    for rel in ("exports/research_performance.md", "exports/live_portfolio_performance.md"):
        txt = _read_text(root / rel)
        if txt:
            ws_sections.append(_md_section(rel, txt, limit=20_000))
    rq = _compact_review_queue(_read_json(root / "exports/review_queue.json"))
    if rq is not None:
        ws_sections.append(_code_section("exports/review_queue.json (compacted)", "json", json.dumps(rq, ensure_ascii=False, indent=2), limit=25_000))
    ws_chunks = _pack_sections(ws_sections, header=f"<!-- quantitera-mirror:research-workspace -->\n{notice}", max_chars=MAX_BODY_CHARS)

    titles = dict(MIRROR_SPECS)
    return {
        "protocols": {"title": titles["protocols"], "body": proto_body, "comments": []},
        "core-state": {"title": titles["core-state"], "body": core_chunks[0], "comments": core_chunks[1:]},
        "research-workspace": {"title": titles["research-workspace"], "body": ws_chunks[0], "comments": ws_chunks[1:]},
    }


def export_mirror_docs(mirrors: dict[str, dict[str, Any]], export_dir: Path) -> dict[str, str]:
    export_dir = Path(export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}
    for key, _ in MIRROR_SPECS:
        spec = mirrors[key]
        parts = [spec["body"].strip()]
        for idx, comment in enumerate(spec.get("comments") or [], start=1):
            parts.append(f"---\n### 补充段 {idx}\n\n{comment.strip()}")
        out_path = export_dir / DOC_EXPORT_NAMES[key]
        out_path.write_text("\n\n".join(parts) + "\n", encoding="utf-8")
        written[key] = str(out_path)
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build generic read-only QuantItera mirror bundles.")
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--export-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    mirrors = build_mirrors(args.workspace.resolve())
    if args.export_dir is not None:
        print(json.dumps({"exported": export_mirror_docs(mirrors, args.export_dir)}, ensure_ascii=False, indent=2))
        return 0
    if args.dry_run:
        summary = {
            k: {"title": v["title"], "body_chars": len(v["body"]), "comment_chars": [len(c) for c in v["comments"]]}
            for k, v in mirrors.items()
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(mirrors, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
