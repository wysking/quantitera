# SPDX-License-Identifier: MIT
"""QuantItera CLI entrypoints. All mutable state belongs to an explicit private workspace."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil

from research_engine.workspace import apply_operation, context, now, read_json

__all__ = ["initialize", "discussion", "main"]


def initialize(root: Path) -> dict:
    """Create a blank private research workspace from ``workspace_template``.

    Args:
        root: Target directory that must not exist or must be empty.

    Returns:
        Summary dictionary containing ``workspace``, ``status="initialized"``,
        and ``execution_allowed=False``.

    Raises:
        ValueError: If ``root`` already exists and is non-empty.
    """
    template = Path(__file__).with_name("workspace_template")
    if root.exists() and any(root.iterdir()):
        raise ValueError("workspace must be a new or empty directory")
    root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(template, root, dirs_exist_ok=True)
    for name in ("data/events", "inputs", "inbox", "outbox", "exports"):
        (root / name).mkdir(parents=True, exist_ok=True)
        (root / name / ".gitkeep").touch()
    return {"workspace": str(root), "status": "initialized", "execution_allowed": False}


def discussion(root: Path, asset: str, clock: datetime) -> dict:
    """Advance due reviews and build a structured research context packet.

    Calls ``research_refresh`` first so matured checks update before returning
    asset-level ``current_research``, global (``all``) feedback in
    ``global_research``, ``economic_research`` mechanisms, and optional
    ``workspace_research`` with ``execution_allowed=False``.

    Args:
        root: Initialized workspace root directory.
        asset: Workspace subject identifier (or ``"all"`` for global scope).
        clock: Timezone-aware evaluation cutoff timestamp.

    Returns:
        Structured discussion packet ready for human or AI assistant review.
    """
    apply_operation(root, {"operation": "research_refresh"}, clock)
    states = read_json(root / "exports/current_state.json")["assets"]
    state = states.get(asset, {})
    mechanisms = read_json(root / "exports/mechanisms.json")["assets"].get(asset, {})
    return {"asset": asset, "current_research": state,
            "global_research": states.get("all", {}) if asset != "all" else {},
            "economic_research": mechanisms,
            "workspace_research": read_json(root / "exports/workspace.json", {}).get("assets", {}).get(asset, {}),
            "research_instructions": [
                "Read asset and global_research completed reviews and unresolved evidence before making a new judgement.",
                "Explain supported/refuted parts, errors, evidence gaps, surviving mechanisms and new hypotheses.",
                "Compare prior expectations, source timestamps, horizons, counter-evidence and competing explanations.",
                "Check workspace model/data timestamps and missing capabilities; proxies are not account returns.",
                "Save the resulting judgement with review_at and explicit review_spec; do not infer personal trades.",
                "Register new testable mechanisms through the configured candidate-factor pipeline; price outcomes do not identify causes.",
            ], "execution_allowed": False}


def main(argv: list[str] | None = None) -> int:
    """Run the ``quantitera`` CLI across workspace commands and print JSON output.

    Supports ``init``, ``refresh``, ``process``, ``status``, ``discuss``,
    ``workspace``, ``model``, ``portfolio``, and ``performance`` with an
    explicit ``--workspace`` path and optional timezone-aware ``--as-of`` clock.

    Args:
        argv: Optional argument list; defaults to ``sys.argv[1:]``.

    Returns:
        Process exit status code (``0`` on success).
    """
    parser = argparse.ArgumentParser(prog="quantitera")
    parser.add_argument("command", choices=("init", "refresh", "process", "status", "discuss", "workspace", "model", "portfolio", "performance", "mirror"))
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--asset")
    parser.add_argument("--as-of", help="Timezone-aware clock, for reproducible research/tests")
    parser.add_argument("--dry-run", action="store_true", help="Mirror only: print character counts without writing files")
    parser.add_argument("--export-dir", type=Path, default=None, help="Mirror only: write assembled markdown bundles to directory")
    args = parser.parse_args(argv)
    root = args.workspace.resolve()
    clock = datetime.fromisoformat(args.as_of) if args.as_of else now()
    if clock.utcoffset() is None:
        parser.error("--as-of requires a timezone")
    if args.command == "init":
        result = initialize(root)
    else:
        if not (root / "config/research.json").is_file():
            parser.error("workspace is not initialized")
        if args.command in {"refresh", "process"}:
            from research_engine.processor import process_pending
            receipts = process_pending(root, clock)
            result = apply_operation(root, {"operation": "research_refresh" if args.command == "refresh" else "status"}, clock)
            result = {"requests_checked": len(receipts), "review_cycle": result, "execution_allowed": False}
            if args.command == "refresh":
                from research_engine.performance import export
                result["performance_reports"] = export(root, clock)
        elif args.command == "performance":
            from research_engine.performance import export
            result = export(root, clock)
        elif args.command == "mirror":
            from research_engine.mirror import build_mirrors, export_mirror_docs
            mirrors = build_mirrors(root, clock)
            if args.export_dir is not None:
                result = {"exported": export_mirror_docs(mirrors, args.export_dir), "execution_allowed": False}
            elif args.dry_run:
                result = {
                    k: {"title": v["title"], "body_chars": len(v["body"]), "comment_chars": [len(c) for c in v["comments"]]}
                    for k, v in mirrors.items()
                }
            else:
                result = mirrors
        elif args.command == "discuss":
            if not args.asset:
                parser.error("discuss requires --asset")
            result = discussion(root, args.asset, clock)
        elif args.command in {"workspace", "model", "portfolio"}:
            from research_engine import integration
            apply_operation(root, {"operation": "status"}, clock)
            if args.command == "model" and not args.asset:
                parser.error("model requires --asset")
            result = (integration.model(root, args.asset, clock) if args.command == "model" else
                      integration.portfolio(root, clock) if args.command == "portfolio" else
                      integration.export(root, clock))
        else:
            apply_operation(root, {"operation": "status"}, clock)
            result = {"state_path": "exports/current_state.json", "execution_allowed": False}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
