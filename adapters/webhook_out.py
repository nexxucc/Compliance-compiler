"""Webhook out-adapter: POST every alert to an external system.

This is the plug-and-play integration surface — the same JSON your EHS /
permit-to-work / SCADA-historian system would consume. Configure with:
    WEBHOOK_URL=http://host:port/path
Silently no-ops when unset; never raises into the engine.
"""
from __future__ import annotations

import os

import httpx


def post_alert(alert: dict, url: str | None = None, timeout: float = 5.0) -> bool:
    url = url or os.environ.get("WEBHOOK_URL", "")
    if not url:
        return False
    try:
        httpx.post(url, json=alert, timeout=timeout)
        return True
    except Exception:
        return False  # a down receiver must never break the safety engine
