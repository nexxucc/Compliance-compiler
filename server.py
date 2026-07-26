"""Compliance Compiler dashboard server.

FastAPI + WebSocket glue: replay -> evaluator -> browser.
  GET  /            the dashboard (ui/)
  GET  /api/zones   zone polygons as GeoJSON (from the scenario zones config)
  GET  /api/rules   the active rule library (gold + compiled), for the rule panel
  WS   /ws?mode=baseline|compiler&speed=0.4
                    streams sensor ticks, permit events and alerts in replay order
  POST /api/compile {"text": "..."} -> compile a pasted clause live (demo beat 1)

If WEBHOOK_URL is set, every compiler-mode alert is also POSTed there
(the plug-and-play integration surface, Phase 7).
"""
from __future__ import annotations

import asyncio
import glob
import json
import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from adapters.webhook_out import post_alert
from engine.evaluator import Evaluator, run_stream
from engine.explain import render_compact
from engine.state import PlantState
from replay.harness import load_stream, load_zones
from rules.schema import RuleSet, load_rules_json, load_rules_yaml

ROOT = os.path.dirname(os.path.abspath(__file__))
GOLD = os.path.join(ROOT, "rules", "gold_rules.yaml")
COMPILED_GLOB = os.path.join(ROOT, "rules", "compiled", "*.json")

app = FastAPI(title="Compliance Compiler")


# --------------------------------------------------------------------------- #
# Rule library: gold + every compiled (non-flagged) file, deduped by id
# --------------------------------------------------------------------------- #
def active_ruleset() -> RuleSet:
    rules = {r.id: r for r in load_rules_yaml(GOLD).rules}
    for path in sorted(glob.glob(COMPILED_GLOB)):
        if path.endswith(".flagged.json"):
            continue
        for r in load_rules_json(path).rules:
            rules.setdefault(r.id, r)
    return RuleSet(rules=list(rules.values()))


def baseline_breach_t() -> float | None:
    """When does the raw single-sensor alarm finally trip? (for lead-time UI)"""
    alerts = run_stream(load_stream(), load_rules_yaml(GOLD), load_zones(), "baseline")
    tlv = next((a for a in alerts if a.rule_id == "GOLD-H2S-TLV"), None)
    return tlv.t_min if tlv else None


BREACH_T = None  # computed lazily on first ws connection


@app.get("/api/zones")
def api_zones():
    cfg = load_zones()
    features = []
    for z in cfg["zones"]:
        x1, y1, x2, y2 = z["rect"]
        features.append({
            "type": "Feature",
            "properties": {"id": z["id"], "name": z["name"]},
            "geometry": {"type": "Polygon", "coordinates":
                         [[[x1, y1], [x2, y1], [x2, y2], [x1, y2], [x1, y1]]]},
        })
    return {"type": "FeatureCollection", "features": features,
            "canvas": cfg["canvas"], "plant": cfg["plant"]}


@app.get("/api/rules")
def api_rules():
    rs = active_ruleset()
    return {
        "count": len(rs.rules),
        "gold": sum(1 for r in rs.rules if r.id.startswith("GOLD-")),
        "compiled": sum(1 for r in rs.rules if not r.id.startswith("GOLD-")),
        "rules": [{"id": r.id, "title": r.title, "clause_ref": r.clause_ref,
                   "source_doc": r.source_doc, "severity": r.severity,
                   "confidence": r.confidence} for r in rs.rules],
    }


AUDIT_DIR = os.environ.get("AUDIT_DIR", os.path.join(ROOT, "audit"))


@app.post("/api/ack")
async def api_ack(payload: dict):
    """Record the safety officer's decision on an alert. The system only ever
    recommends — this endpoint is where the HUMAN decision happens, and it is
    append-only evidence (a compliance artifact in its own right)."""
    from datetime import datetime, timezone

    decision = (payload or {}).get("decision", "")
    reason = (payload or {}).get("reason", "").strip()
    if decision not in ("acknowledged", "overridden"):
        return JSONResponse({"error": "decision must be acknowledged|overridden"},
                            status_code=400)
    if decision == "overridden" and not reason:
        return JSONResponse({"error": "an override requires a reason"}, status_code=400)
    entry = {
        "at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "t_min": payload.get("t_min"),
        "rule_id": payload.get("rule_id", ""),
        "zone": payload.get("zone", ""),
        "decision": decision,
        "reason": reason,
        "officer": payload.get("officer", "demo-officer"),
    }
    os.makedirs(AUDIT_DIR, exist_ok=True)
    with open(os.path.join(AUDIT_DIR, "decisions.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"ok": True, "entry": entry}


@app.get("/api/audit")
def api_audit():
    path = os.path.join(AUDIT_DIR, "decisions.jsonl")
    entries = []
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            entries = [json.loads(line) for line in fh if line.strip()]
    return {"count": len(entries), "decisions": list(reversed(entries))}


@app.post("/api/compile")
async def api_compile(payload: dict):
    """Live-compile a pasted clause (demo beat 1). Runs the real compiler."""
    text = (payload or {}).get("text", "").strip()
    if len(text) < 40:
        return JSONResponse({"error": "paste a full clause (>=40 chars)"}, status_code=400)
    import tempfile

    from compiler.compile import compile_file
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False,
                                     dir=os.path.join(ROOT, "rules", "compiled"),
                                     prefix="live_") as fh:
        fh.write(text)
        tmp = fh.name
    try:
        ok, flagged = await asyncio.to_thread(compile_file, tmp)
        return {"compiled": [json.loads(r.model_dump_json()) for r in ok],
                "flagged": [json.loads(r.model_dump_json()) for r in flagged]}
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    finally:
        os.unlink(tmp)


@app.websocket("/ws")
async def ws(ws: WebSocket):
    global BREACH_T
    await ws.accept()
    mode = ws.query_params.get("mode", "compiler")
    speed = float(ws.query_params.get("speed", "0.4"))  # real sec per sim minute
    if BREACH_T is None:
        BREACH_T = baseline_breach_t()

    ev = Evaluator(active_ruleset(), PlantState(load_zones()), mode=mode)
    last_t = 0.0
    try:
        for item in load_stream():
            if speed > 0 and item["t_min"] > last_t:
                await asyncio.sleep((item["t_min"] - last_t) * speed)
            last_t = item["t_min"]
            alerts = ev.step(item)
            await ws.send_json({"type": item["type"], "item": item})
            for a in alerts:
                payload = render_compact(a)
                if BREACH_T and a.t_min < BREACH_T:
                    payload["lead_time_min"] = BREACH_T - a.t_min
                await ws.send_json({"type": "alert", "alert": payload})
                if mode == "compiler":
                    asyncio.get_running_loop().run_in_executor(None, post_alert, payload)
        await ws.send_json({"type": "done", "breach_t": BREACH_T})
    except WebSocketDisconnect:
        pass


@app.get("/")
def index():
    return FileResponse(os.path.join(ROOT, "ui", "index.html"))


app.mount("/ui", StaticFiles(directory=os.path.join(ROOT, "ui")), name="ui")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
