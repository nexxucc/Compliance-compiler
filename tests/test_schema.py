"""Phase 1 checkpoint: gold rules load & validate; compound + simple parse."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rules.schema import (  # noqa: E402
    AllCond, PermitCond, Rule, RuleSet, SensorCond, TrendCond, load_rules_yaml,
)

GOLD = os.path.join(os.path.dirname(__file__), "..", "rules", "gold_rules.yaml")


def test_gold_rules_load_and_validate():
    rs = load_rules_yaml(GOLD)
    assert 8 <= len(rs.rules) <= 12, f"expected 8-12 gold rules, got {len(rs.rules)}"
    assert all(r.clause_ref for r in rs.rules)
    assert all(r.action for r in rs.rules)


def test_simple_threshold_rule_parses():
    rs = load_rules_yaml(GOLD)
    r = rs.by_id("GOLD-H2S-IDLH")
    assert r is not None
    assert isinstance(r.condition, SensorCond)
    assert r.condition.param == "h2s_ppm" and r.condition.value == 100


def test_compound_rule_parses():
    rs = load_rules_yaml(GOLD)
    r = rs.by_id("GOLD-COMPOUND-CSE-H2S-HOTWORK")
    assert r is not None
    assert isinstance(r.condition, AllCond)
    kinds = {c.kind for c in r.condition.of}
    assert kinds == {"permit", "trend"}
    adjacent_hot = [c for c in r.condition.of
                    if isinstance(c, PermitCond) and c.where == "adjacent"]
    assert adjacent_hot and adjacent_hot[0].permit_type == "hot_work"
    trend = [c for c in r.condition.of if isinstance(c, TrendCond)][0]
    assert trend.trending_to == 10


def test_round_trip_json():
    rs = load_rules_yaml(GOLD)
    dumped = rs.model_dump_json()
    again = RuleSet.model_validate_json(dumped)
    assert [r.id for r in again.rules] == [r.id for r in rs.rules]


def test_invalid_rule_rejected():
    import pydantic
    import pytest
    bad = {"id": "X", "title": "t", "source_doc": "s", "clause_ref": "c",
           "severity": "catastrophic",  # not in enum
           "condition": {"kind": "sensor", "param": "h2s_ppm", "op": ">=", "value": 1},
           "action": "a"}
    with pytest.raises(pydantic.ValidationError):
        Rule.model_validate(bad)
