"""The real-time compound-risk engine.

Two modes, evaluated over the same stream (the demo's before/after toggle):

  baseline — a conventional single-sensor alarm panel: ONLY instantaneous
             sensor thresholds, no permit context, no trends, no compounds.
             (This is what existed at MRPL/Vizag — and why alerts come late.)
  compiler — full evaluation of compiled regulatory rules: compound conditions
             (sensor × permit × adjacency) and temporal trend prediction, so
             alerts fire BEFORE the raw threshold is crossed.

Alerts latch per (rule, zone) and re-arm when the condition clears.
"""
from __future__ import annotations

import operator
from dataclasses import dataclass, field

from engine.state import PlantState
from rules.schema import (AllCond, AnyCond, PermitCond, Rule, RuleSet,
                          SensorCond, TrendCond)

OPS = {">": operator.gt, ">=": operator.ge, "<": operator.lt,
       "<=": operator.le, "==": operator.eq, "!=": operator.ne}


@dataclass
class Alert:
    t_min: float
    mode: str
    rule_id: str
    title: str
    severity: str
    zone: str
    clause_ref: str
    source_doc: str
    action: str
    detail: str = ""
    values: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


# ------------------------------------------------------------------------- #
# Condition evaluation (compiler mode)
# ------------------------------------------------------------------------- #
def _eval(cond, state: PlantState, zone: str, why: list[str]) -> bool:
    if isinstance(cond, SensorCond):
        v = state.value(zone, cond.param)
        if v is None:
            return False
        hit = OPS[cond.op](v, cond.value)
        if hit:
            why.append(f"{cond.param}={v:g} {cond.op} {cond.value:g} in {zone}")
        return hit

    if isinstance(cond, TrendCond):
        tr = state.trend(zone, cond.param, cond.window_min)
        if tr is None:
            return False
        slope, current = tr
        if slope <= 1e-9 or current >= cond.trending_to:
            return False  # not rising, or already crossed (instantaneous rules own that)
        eta = (cond.trending_to - current) / slope
        hit = eta <= cond.within_min
        if hit:
            why.append(f"{cond.param}={current:g} rising {slope:.2f}/min in {zone} "
                       f"→ crosses {cond.trending_to:g} in ~{eta:.0f} min")
        return hit

    if isinstance(cond, PermitCond):
        # state="active": an active permit exists; state="expired": a permit
        # that has expired (without renewal) exists — NOT "no permit at all".
        permits = state.permits_active(cond.permit_type, zone, cond.where,
                                       state=cond.state)
        hit = bool(permits)
        if hit and permits:
            where = {"same_zone": "in", "adjacent": "adjacent to", "any": "near"}[cond.where]
            why.append(f"{permits[0].permit_id} ({cond.permit_type}) active {where} {zone}")
        return hit

    if isinstance(cond, AllCond):
        return all(_eval(c, state, zone, why) for c in cond.of)
    if isinstance(cond, AnyCond):
        return any(_eval(c, state, zone, why) for c in cond.of)
    return False


def _sensor_leaves(cond) -> list[SensorCond]:
    if isinstance(cond, SensorCond):
        return [cond]
    if isinstance(cond, (AllCond, AnyCond)):
        out: list[SensorCond] = []
        for c in cond.of:
            out.extend(_sensor_leaves(c))
        return out
    return []


class Evaluator:
    def __init__(self, ruleset: RuleSet, state: PlantState, mode: str = "compiler"):
        assert mode in ("baseline", "compiler")
        self.rules = ruleset.rules
        self.state = state
        self.mode = mode
        self._latched: set[tuple[str, str]] = set()
        self.alerts: list[Alert] = []

    # ---- one stream item in, zero or more alerts out -------------------- #
    def step(self, item: dict) -> list[Alert]:
        self.state.update(item)
        fired: list[Alert] = []
        zones = list(self.state.zones.keys())
        for rule in self.rules:
            targets = zones if rule.zone_scope == "*" else [rule.zone_scope]
            for zone in targets:
                key = (rule.id, zone)
                why: list[str] = []
                hit = (self._eval_baseline(rule, zone, why) if self.mode == "baseline"
                       else _eval(rule.condition, self.state, zone, why))
                if hit and key not in self._latched:
                    self._latched.add(key)
                    fired.append(Alert(
                        t_min=self.state.t, mode=self.mode, rule_id=rule.id,
                        title=rule.title, severity=rule.severity, zone=zone,
                        clause_ref=rule.clause_ref, source_doc=rule.source_doc,
                        action=rule.action, detail="; ".join(why),
                        values=dict(self.state.zones.get(zone, type("Z", (), {"latest": {}})()).latest),
                    ))
                elif not hit and key in self._latched:
                    self._latched.discard(key)  # re-arm when condition clears
        self.alerts.extend(fired)
        return fired

    def _eval_baseline(self, rule: Rule, zone: str, why: list[str]) -> bool:
        """Single-sensor panel: any instantaneous sensor leaf crossing its
        threshold, stripped of permit/trend/compound context."""
        for leaf in _sensor_leaves(rule.condition):
            v = self.state.value(zone, leaf.param)
            if v is not None and OPS[leaf.op](v, leaf.value):
                why.append(f"{leaf.param}={v:g} {leaf.op} {leaf.value:g} in {zone} (raw threshold)")
                return True
        return False


def run_stream(stream, ruleset: RuleSet, zones_config: dict, mode: str) -> list[Alert]:
    """Run a whole replay stream through a fresh evaluator. Returns all alerts."""
    ev = Evaluator(ruleset, PlantState(zones_config), mode=mode)
    for item in stream:
        ev.step(item)
    return ev.alerts
