"""Human-decision endpoints: acknowledge/override with append-only audit log."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# hermetic audit dir BEFORE importing the app
_TMP = tempfile.mkdtemp(prefix="audit_test_")
os.environ["AUDIT_DIR"] = _TMP

from fastapi.testclient import TestClient  # noqa: E402

import server  # noqa: E402

client = TestClient(server.app)
ALERT = {"rule_id": "GOLD-COMPOUND-CSE-H2S-HOTWORK", "zone": "V-101", "t_min": 21}


def _log_lines():
    path = os.path.join(_TMP, "decisions.jsonl")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def test_acknowledge_is_recorded():
    r = client.post("/api/ack", json={**ALERT, "decision": "acknowledged"})
    assert r.status_code == 200
    entries = _log_lines()
    assert entries and entries[-1]["decision"] == "acknowledged"
    assert entries[-1]["rule_id"] == ALERT["rule_id"]
    assert entries[-1]["zone"] == "V-101"
    assert entries[-1]["at"]  # wall-clock timestamp present


def test_override_requires_reason():
    r = client.post("/api/ack", json={**ALERT, "decision": "overridden", "reason": ""})
    assert r.status_code == 400
    r = client.post("/api/ack", json={**ALERT, "decision": "overridden",
                                      "reason": "test gas bump from known calibration"})
    assert r.status_code == 200
    assert _log_lines()[-1]["reason"].startswith("test gas bump")


def test_bad_decision_rejected():
    r = client.post("/api/ack", json={**ALERT, "decision": "auto-approved"})
    assert r.status_code == 400


def test_audit_endpoint_lists_decisions():
    r = client.get("/api/audit")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == len(_log_lines()) >= 2
    assert data["decisions"][0]["decision"] in ("acknowledged", "overridden")


def test_alert_payload_declares_advisory_contract():
    from engine.evaluator import run_stream
    from engine.explain import render_compact
    from replay.harness import load_stream, load_zones
    from rules.schema import load_rules_yaml
    gold = os.path.join(os.path.dirname(__file__), "..", "rules", "gold_rules.yaml")
    alerts = run_stream(load_stream(), load_rules_yaml(gold), load_zones(), "compiler")
    assert all(render_compact(a)["advisory"] is True for a in alerts)
