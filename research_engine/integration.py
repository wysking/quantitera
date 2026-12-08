# SPDX-License-Identifier: MIT
"""Optional private workspace provider interface. No account or model is built in."""
from __future__ import annotations

from datetime import datetime
from importlib import import_module
from pathlib import Path
import re

__all__ = [
    "call",
    "history",
    "optional",
    "research_context",
    "feedback_revision",
    "export",
    "model",
    "portfolio",
]


def call(root: Path, clock: datetime, operation: str, **kwargs):
    """Invoke the configured ``module:function`` provider for ``operation``, or ``None`` if unset.

    Rejects arbitrary shell strings and strictly requires ``module:function`` syntax.
    """
    from research_engine.workspace import read_json
    config = read_json(root / "config/research.json", {})
    entry = config.get("provider")
    if not entry:
        return None
    if not isinstance(entry, str) or not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*:[A-Za-z_]\w*", entry):
        raise ValueError("provider must be an explicitly configured module:function")
    module, function = entry.split(":")
    return getattr(import_module(module), function)(root, clock, operation, **kwargs)


def history(root: Path, clock: datetime) -> list[dict]:
    """Fetch optional read-only ledger events from the configured provider."""
    records = call(root, clock, "history") or []
    if not isinstance(records, list):
        raise ValueError("provider history must return an event list")
    return records


def optional(root: Path, clock: datetime, operation: str, **kwargs):
    """Invoke ``operation`` only when declared in ``config/research.json`` ``provider_capabilities``."""
    from research_engine.workspace import read_json
    if operation not in read_json(root / "config/research.json", {}).get("provider_capabilities", []):
        return None
    return call(root, clock, operation, **kwargs)


def research_context(root: Path, asset: str, clock: datetime, *, states: dict | None = None) -> dict:
    """Return ``asset_feedback`` and ``global_feedback`` (``all``) slices for an asset."""
    from research_engine.workspace import context
    states = states if states is not None else context(root, clock)["current_state"]
    return {"asset_feedback": states.get(asset, {}).get("review_feedback", {}),
            "global_feedback": states.get("all", {}).get("review_feedback", {}) if asset != "all" else {}}


def feedback_revision(root: Path) -> str:
    """Compute a deterministic SHA-256 digest of current per-asset ``review_feedback``."""
    from research_engine.market_data import digest
    from research_engine.workspace import read_json
    states = read_json(root / "exports/current_state.json", {}).get("assets", {})
    return digest({asset: state.get("review_feedback", {}) for asset, state in states.items()})


def export(root: Path, clock: datetime) -> dict:
    """Export ``exports/workspace.json`` from the provider ``snapshot`` and update ``manifest.json``.

    Tracks ``feedback_revision`` and updates ``model_source_matches_workspace``
    and ``model_feedback_matches_workspace`` staleness flags when a prior
    ``exports/portfolio_model.json`` exists. Always returns ``execution_allowed=False``.
    """
    from research_engine.workspace import read_json, write_json
    snapshot = call(root, clock, "snapshot")
    if snapshot is None:
        return {"status": "not_configured", "execution_allowed": False}
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("assets"), dict):
        raise ValueError("provider snapshot requires an assets mapping")
    snapshot = {**snapshot, "generated_at": clock.isoformat(), "feedback_revision": feedback_revision(root), "execution_allowed": False}
    write_json(root / "exports/workspace.json", snapshot)
    manifest = read_json(root / "exports/manifest.json", {})
    manifest.setdefault("paths", {})["workspace"] = "exports/workspace.json"
    previous = read_json(root / "exports/portfolio_model.json")
    if previous is not None:
        manifest["paths"]["portfolio_model"] = "exports/portfolio_model.json"
        manifest["model_source_matches_workspace"] = (previous.get("source") == snapshot["source"]
                                                     if snapshot.get("source") else None)
        manifest["model_feedback_matches_workspace"] = previous.get("feedback_revision") == snapshot["feedback_revision"]
    write_json(root / "exports/manifest.json", manifest)
    return snapshot


def model(root: Path, asset: str, clock: datetime, *, states: dict | None = None) -> dict:
    """Run the provider ``asset_model`` for ``asset`` with injected ``research_context``."""
    research = research_context(root, asset, clock, states=states)
    result = call(root, clock, "asset_model", asset=asset, research_context=research)
    if result is None:
        return {"status": "not_configured", "asset": asset, "research_context": research, "execution_allowed": False}
    if not isinstance(result, dict):
        raise ValueError("asset model must return a mapping")
    return {**result, "asset": asset, "research_context": research, "execution_allowed": False}


def portfolio(root: Path, clock: datetime) -> dict:
    """Run all asset models and the provider ``portfolio_model``, writing ``exports/portfolio_model.json``.

    Refreshes ``exports/workspace.json`` once, evaluates every snapshot asset
    (including unmodeled assets), records ``feedback_revision``, marks
    ``manifest.model_feedback_matches_workspace=True``, and sets
    ``execution_allowed=False``.
    """
    from research_engine.workspace import context, read_json, write_json
    snapshot = export(root, clock)
    if snapshot.get("status") == "not_configured":
        return snapshot
    states = context(root, clock)["current_state"]
    models = {asset: model(root, asset, clock, states=states) for asset in snapshot["assets"]}
    result = call(root, clock, "portfolio_model", assets=models,
                  research_context={asset: model["research_context"] for asset, model in models.items()})
    if not isinstance(result, dict):
        raise ValueError("portfolio model must return a mapping")
    result = {**result, "asset_models": models, "source": snapshot.get("source"), "feedback_revision": feedback_revision(root),
              "generated_at": clock.isoformat(), "execution_allowed": False}
    write_json(root / "exports/portfolio_model.json", result)
    manifest = read_json(root / "exports/manifest.json", {})
    manifest.setdefault("paths", {})["portfolio_model"] = "exports/portfolio_model.json"
    manifest["model_source_matches_workspace"] = True if snapshot.get("source") else None
    manifest["model_feedback_matches_workspace"] = True
    write_json(root / "exports/manifest.json", manifest)
    return result
