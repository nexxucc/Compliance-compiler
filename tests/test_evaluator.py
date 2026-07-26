"""Phase 4 checkpoint: on the coker scenario, compiler mode fires the compound
alert with >=10 min lead over the single-sensor baseline's late alarm."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.evaluator import run_stream  # noqa: E402
from engine.state import PlantState  # noqa: E402
from replay.harness import load_stream, load_zones  # noqa: E402
from rules.schema import load_rules_yaml  # noqa: E402

GOLD = os.path.join(os.path.dirname(__file__), "..", "rules", "gold_rules.yaml")


def _first(alerts, rule_id):
    return next((a for a in alerts if a.rule_id == rule_id), None)


def test_baseline_fires_only_at_raw_threshold():
    alerts = run_stream(load_stream(), load_rules_yaml(GOLD), load_zones(), "baseline")
    tlv = _first(alerts, "GOLD-H2S-TLV")
    assert tlv is not None, "baseline must eventually trip the raw 10 ppm alarm"
    assert tlv.t_min >= 38, f"baseline should be LATE (t>=38), got t={tlv.t_min}"
    # baseline knows nothing about permits/trends, so the compound never fires
    assert _first(alerts, "GOLD-COMPOUND-CSE-H2S-HOTWORK") is None


def test_compiler_fires_compound_preemptively_with_lead_time():
    zones = load_zones()
    base = run_stream(load_stream(), load_rules_yaml(GOLD), zones, "baseline")
    comp = run_stream(load_stream(), load_rules_yaml(GOLD), zones, "compiler")

    compound = _first(comp, "GOLD-COMPOUND-CSE-H2S-HOTWORK")
    assert compound is not None, "compiler mode must fire the compound rule"
    assert compound.zone == "V-101"
    assert "IS 15200" in compound.clause_ref

    baseline_alarm = _first(base, "GOLD-H2S-TLV")
    lead = baseline_alarm.t_min - compound.t_min
    print(f"\nlead time: compound at t={compound.t_min}, baseline at "
          f"t={baseline_alarm.t_min} -> {lead:.0f} min")
    assert lead >= 10, f"checkpoint requires >=10 min lead, got {lead}"


def test_compiler_simops_conflict_fires_on_permit_issue():
    comp = run_stream(load_stream(), load_rules_yaml(GOLD), load_zones(), "compiler")
    simops = _first(comp, "GOLD-SIMOPS-CSE-HOTWORK")
    assert simops is not None and simops.t_min == 5, \
        "SIMOPS conflict must fire the moment the adjacent hot-work permit is issued"


def test_compiler_also_catches_instantaneous_breach():
    comp = run_stream(load_stream(), load_rules_yaml(GOLD), load_zones(), "compiler")
    tlv = _first(comp, "GOLD-H2S-TLV")
    assert tlv is not None and tlv.t_min >= 38


def test_trend_math_predicts_crossing():
    zones = load_zones()
    st = PlantState(zones)
    for t in range(0, 12):
        st.update({"type": "sensor", "t_min": t, "zone": "V-101",
                   "values": {"h2s_ppm": 2.0 + 0.5 * t}})
    slope, current = st.trend("V-101", "h2s_ppm", window_min=10)
    assert abs(slope - 0.5) < 0.01
    assert current == 2.0 + 0.5 * 11


def test_alerts_latch_once_per_condition():
    comp = run_stream(load_stream(), load_rules_yaml(GOLD), load_zones(), "compiler")
    ids = [(a.rule_id, a.zone) for a in comp]
    assert len(ids) == len(set(ids)), "no duplicate alerts while a condition stays true"
