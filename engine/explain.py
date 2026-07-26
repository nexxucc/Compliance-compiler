"""Explanation & evidence layer: every alert rendered as a clause-cited,
plain-English message a safety officer (or a judge) can trust.

Deterministic template — no LLM in the alerting path, so the explanation can
never embellish what the engine actually evaluated.
"""
from __future__ import annotations

from engine.evaluator import Alert

SEV_ICON = {"info": "ℹ️", "warning": "🟡", "danger": "🟠", "critical": "🔴"}


def render(alert: Alert, lead_time_min: float | None = None) -> str:
    """One alert -> multi-line, citation-first explanation."""
    icon = SEV_ICON.get(alert.severity, "•")
    lines = [
        f"{icon} {alert.severity.upper()} — {alert.title}",
        f"   Zone {alert.zone} at t={alert.t_min:.0f} min",
        f"   Regulation: {alert.source_doc} — {alert.clause_ref}",
        f"   Why: {alert.detail or 'condition met'}",
        f"   Action: {alert.action}",
    ]
    if lead_time_min is not None and lead_time_min > 0:
        lines.insert(1, f"   ⏱ Pre-emptive: fired ~{lead_time_min:.0f} min before "
                        f"the raw threshold breach")
    return "\n".join(lines)


def render_compact(alert: Alert) -> dict:
    """Machine-friendly form for the dashboard feed / webhook payload."""
    return {
        "t_min": alert.t_min,
        "severity": alert.severity,
        "title": alert.title,
        "zone": alert.zone,
        "citation": f"{alert.source_doc} — {alert.clause_ref}",
        "why": alert.detail,
        "action": alert.action,
        "rule_id": alert.rule_id,
        "mode": alert.mode,
        # Contract: the engine only ever RECOMMENDS. The receiving human (or
        # host system's operator) makes the decision; see /api/ack.
        "advisory": True,
    }
