"""Phase 5 checkpoint: the demo alert renders with correct clause + lead time."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engine.evaluator import run_stream  # noqa: E402
from engine.explain import render, render_compact  # noqa: E402
from replay.harness import load_stream, load_zones  # noqa: E402
from rules.schema import load_rules_yaml  # noqa: E402

GOLD = os.path.join(os.path.dirname(__file__), "..", "rules", "gold_rules.yaml")


def test_demo_alert_renders_with_citation_and_lead_time():
    zones = load_zones()
    comp = run_stream(load_stream(), load_rules_yaml(GOLD), zones, "compiler")
    base = run_stream(load_stream(), load_rules_yaml(GOLD), zones, "baseline")
    compound = next(a for a in comp if a.rule_id == "GOLD-COMPOUND-CSE-H2S-HOTWORK")
    raw = next(a for a in base if a.rule_id == "GOLD-H2S-TLV")

    text = render(compound, lead_time_min=raw.t_min - compound.t_min)
    print("\n" + text)
    assert "IS 15200" in text and "§36" in text or "Section" in text or "36" in text
    assert "17 min before" in text
    assert "Suspend BOTH permits" in text
    assert "V-101" in text

    c = render_compact(compound)
    assert c["citation"].startswith("IS 15200:2002 + Factories Act 1948")
    assert c["zone"] == "V-101"
