"""Canonical rule format for the Compliance Compiler.

A Rule is the executable form of a regulatory clause. The compiler (LLM) emits
these; the gold library (rules/gold_rules.yaml) hand-authors them as ground
truth; the evaluator runs them over live sensor + permit streams.

Condition trees are discriminated unions on `kind`:
  sensor  — instantaneous comparison on a zone's latest reading
  trend   — temporal: value predicted to cross a threshold within N minutes
  permit  — a permit of a given type is active in the same/adjacent/any zone
  all/any — boolean composition
"""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field

Param = Literal["h2s_ppm", "o2_pct", "lel_pct", "co_ppm", "co2_pct"]
Comparator = Literal[">=", "<=", ">", "<", "==", "!="]


class SensorCond(BaseModel):
    kind: Literal["sensor"] = "sensor"
    param: Param
    op: Comparator
    value: float


class TrendCond(BaseModel):
    """True when `param` is heading toward `trending_to` and the linear trend
    predicts it will cross within `within_min` minutes (but hasn't yet)."""
    kind: Literal["trend"] = "trend"
    param: Param
    trending_to: float
    within_min: float = 30.0
    window_min: float = 10.0  # regression window over recent readings


class PermitCond(BaseModel):
    kind: Literal["permit"] = "permit"
    permit_type: Literal["confined_space_entry", "hot_work", "cold_work"]
    state: Literal["active", "expired"] = "active"
    where: Literal["same_zone", "adjacent", "any"] = "same_zone"


class AllCond(BaseModel):
    kind: Literal["all"] = "all"
    of: list["Condition"] = Field(min_length=1)


class AnyCond(BaseModel):
    kind: Literal["any"] = "any"
    of: list["Condition"] = Field(min_length=1)


Condition = Annotated[
    Union[SensorCond, TrendCond, PermitCond, AllCond, AnyCond],
    Field(discriminator="kind"),
]

AllCond.model_rebuild()
AnyCond.model_rebuild()


class Rule(BaseModel):
    """One executable regulatory constraint, always traceable to its clause."""
    id: str = Field(pattern=r"^[A-Z0-9_\-]+$")
    title: str
    source_doc: str            # e.g. "Factories Act 1948"
    clause_ref: str            # e.g. "Section 36(2)" — cited verbatim in alerts
    severity: Literal["info", "warning", "danger", "critical"]
    zone_scope: str = "*"      # "*" = every zone, else a zone id
    condition: Condition
    action: str                # imperative, shown to the safety officer
    lead_time_target_min: float = 0.0
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    notes: str = ""


class RuleSet(BaseModel):
    rules: list[Rule]

    def by_id(self, rid: str) -> Rule | None:
        return next((r for r in self.rules if r.id == rid), None)


def load_rules_yaml(path: str) -> RuleSet:
    import yaml

    with open(path, "r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return RuleSet.model_validate(data)


def load_rules_json(path: str) -> RuleSet:
    import json

    with open(path, "r", encoding="utf-8") as fh:
        return RuleSet.model_validate(json.load(fh))
