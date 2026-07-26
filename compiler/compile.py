"""The Compiler: regulation text -> validated, executable Rule JSON.

Pipeline: read a corpus clause file -> ask the LLM (Anthropic API, forced tool
call so output must match the schema) to emit rules -> validate each with
pydantic -> one repair pass for invalid output -> flag low-confidence rules
(never silently keep them) -> write to rules/compiled/<stem>.json.

Requires ANTHROPIC_API_KEY in .env.

Usage:
  python -m compiler.compile compiler/corpus/factories_act_s36.txt [--gold-check]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv  # noqa: E402

from rules.schema import Rule, RuleSet, load_rules_yaml  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMPILED_DIR = os.path.join(ROOT, "rules", "compiled")
GOLD_PATH = os.path.join(ROOT, "rules", "gold_rules.yaml")
MODEL = os.environ.get("COMPILER_MODEL", "claude-opus-4-8")
LOW_CONFIDENCE = 0.6

PROMPT_TEMPLATE = """You are the Compliance Compiler for an industrial-safety \
platform. Compile the regulation text below into executable monitoring rules.

Return ONLY a JSON object: {{"rules": [ ... ]}}. Each rule must validate against
this JSON Schema (canonical Rule format):

{schema}

Semantics and vocabulary:
- Sensor params (the ONLY allowed values): h2s_ppm, o2_pct, lel_pct, co_ppm, co2_pct.
- Permit types (the ONLY allowed values): confined_space_entry, hot_work, cold_work.
- kind=sensor: instantaneous comparison on the zone's latest reading.
- kind=trend: value predicted to cross `trending_to` within `within_min` minutes.
- kind=permit: a permit of that type is active in same_zone / adjacent / any zone.
- kind=all / kind=any: boolean composition over `of` (list of conditions).

Hard requirements:
- Use ONLY thresholds that appear in the text (including its annex). Never invent numbers.
- `clause_ref` must cite the specific section/limit the rule enforces (e.g. "Section 36(2)").
- `source_doc` is the document name (e.g. "Factories Act 1948").
- When the text ties a limit to an active permit, encode that as kind=all combining
  the sensor/trend condition with the permit condition.
- `id`: uppercase letters/digits/hyphens, unique, prefixed "C-".
- `action`: one imperative sentence for the safety officer.
- `confidence`: your own 0-1 estimate that the rule faithfully encodes the clause.
- Emit every distinct enforceable constraint you find; skip anything with no
  runtime-checkable condition (e.g. pure documentation duties).
{repair}
REGULATION TEXT:
---
{text}
---"""


def build_prompt(text: str, repair_note: str = "") -> str:
    schema = json.dumps(Rule.model_json_schema(), indent=1)
    repair = f"\nPrevious attempt had validation errors — fix them:\n{repair_note}\n" if repair_note else ""
    return PROMPT_TEMPLATE.format(schema=schema, text=text, repair=repair)


# --------------------------------------------------------------------------- #
# Backends
# --------------------------------------------------------------------------- #
def call_sdk(prompt: str) -> str:
    import anthropic

    client = anthropic.Anthropic()
    tool = {
        "name": "emit_rules",
        "description": "Emit the compiled monitoring rules.",
        "input_schema": {
            "type": "object",
            "properties": {"rules": {"type": "array", "items": Rule.model_json_schema()}},
            "required": ["rules"],
        },
    }
    msg = client.messages.create(
        model=MODEL,
        max_tokens=8000,
        tools=[tool],
        tool_choice={"type": "tool", "name": "emit_rules"},
        messages=[{"role": "user", "content": prompt}],
    )
    for block in msg.content:
        if block.type == "tool_use":
            return json.dumps(block.input)
    raise RuntimeError("SDK returned no tool_use block")


def extract_json(text: str) -> dict:
    """Pull the first {...} JSON object out of a model reply (handles fences)."""
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start = text.find("{")
    if start < 0:
        raise ValueError("no JSON object in reply")
    depth = 0
    for i, ch in enumerate(text[start:], start):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unbalanced JSON in reply")


# --------------------------------------------------------------------------- #
# Validation + gold fuzzy-match
# --------------------------------------------------------------------------- #
def validate_rules(payload: dict) -> tuple[list[Rule], list[str]]:
    valid: list[Rule] = []
    errors: list[str] = []
    seen: set[str] = set()
    for i, raw in enumerate(payload.get("rules", [])):
        try:
            rule = Rule.model_validate(raw)
        except Exception as exc:  # collect for the repair pass
            errors.append(f"rules[{i}]: {exc}")
            continue
        while rule.id in seen:
            rule.id += "-X"
        seen.add(rule.id)
        valid.append(rule)
    return valid, errors


def _leaves(cond) -> list:
    if cond.kind in ("all", "any"):
        out = []
        for c in cond.of:
            out.extend(_leaves(c))
        return out
    return [cond]


def gold_matches(compiled: list[Rule]) -> list[tuple[str, str]]:
    """Fuzzy-match: a compiled rule matches a gold rule when they share a
    numeric leaf on the same param, same threshold, same direction."""
    gold = load_rules_yaml(GOLD_PATH).rules

    def keys(rule: Rule) -> set[tuple]:
        ks = set()
        for leaf in _leaves(rule.condition):
            if leaf.kind == "sensor":
                direction = "hi" if leaf.op in (">", ">=") else "lo"
                ks.add(("sensor", leaf.param, leaf.value, direction))
            elif leaf.kind == "trend":
                ks.add(("trend", leaf.param, leaf.trending_to))
        return ks

    gold_keys = [(g.id, keys(g)) for g in gold]
    matches = []
    for c in compiled:
        ck = keys(c)
        for gid, gk in gold_keys:
            if ck & gk:
                matches.append((c.id, gid))
                break
    return matches


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def compile_file(path: str, backend: str = "auto") -> tuple[list[Rule], list[Rule]]:
    load_dotenv(os.path.join(ROOT, ".env"))
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError("ANTHROPIC_API_KEY is required (set it in .env)")
    call = call_sdk

    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()

    print(f"[compile] model={MODEL} file={os.path.basename(path)}")
    reply = call(build_prompt(text))
    payload = extract_json(reply) if isinstance(reply, str) else reply
    valid, errors = validate_rules(payload)

    if errors:  # one repair pass, then accept what validates
        print(f"[compile] {len(errors)} invalid rule(s); running repair pass")
        reply = call(build_prompt(text, repair_note="\n".join(errors[:10])))
        repaired, still_bad = validate_rules(extract_json(reply))
        merged = {r.id: r for r in valid}
        for r in repaired:
            merged.setdefault(r.id, r)
        valid = list(merged.values())
        if still_bad:
            print(f"[compile] {len(still_bad)} rule(s) unrecoverable — dropped:")
            for e in still_bad[:5]:
                print(f"    {e.splitlines()[0]}")

    ok = [r for r in valid if r.confidence >= LOW_CONFIDENCE]
    flagged = [r for r in valid if r.confidence < LOW_CONFIDENCE]

    os.makedirs(COMPILED_DIR, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    out_path = os.path.join(COMPILED_DIR, f"{stem}.json")
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(RuleSet(rules=ok).model_dump_json(indent=2))
    if flagged:
        flag_path = os.path.join(COMPILED_DIR, f"{stem}.flagged.json")
        with open(flag_path, "w", encoding="utf-8") as fh:
            fh.write(RuleSet(rules=flagged).model_dump_json(indent=2))
        print(f"[compile] {len(flagged)} low-confidence rule(s) -> {flag_path} (review before activating)")
    print(f"[compile] {len(ok)} rule(s) -> {out_path}")
    return ok, flagged


def main() -> int:
    ap = argparse.ArgumentParser(description="Compile regulation text into executable rules")
    ap.add_argument("file")
    ap.add_argument("--gold-check", action="store_true",
                    help="fuzzy-match compiled rules against the gold library")
    args = ap.parse_args()

    ok, flagged = compile_file(args.file)
    for r in ok:
        print(f"  {r.id:24} conf={r.confidence:.2f}  [{r.clause_ref}]  {r.title}")

    if args.gold_check:
        matches = gold_matches(ok)
        print(f"[gold-check] {len(matches)} compiled rule(s) match a gold rule:")
        for cid, gid in matches:
            print(f"  {cid}  ~=  {gid}")
        return 0 if len(ok) >= 5 and len(matches) >= 3 else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
