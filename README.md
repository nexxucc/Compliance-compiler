# The Compliance Compiler ("Prahari")

**ET AI Hackathon 2026 — Problem #1: AI-Powered Industrial Safety Intelligence.**

**Clause-cited decision support for plant safety officers.** Ingests India's
public industrial-safety regulations (Factories Act 1948, IS 15200:2002,
Petroleum Rules 2002) and **compiles their clauses into executable, real-time
rules** evaluated continuously over a plant's live sensor + permit streams —
raising **pre-emptive, clause-cited, geospatially anchored advisories** that
single-sensor alarms miss.

> The compound-risk engine's logic is not a trained black-box model —
> **it is the safety law itself, made executable.**

**The system decides nothing.** There is no LLM in the alert path (the LLM only
drafts rules offline; a human reviews and activates them). Every alert is a
*recommendation* that cites its clause; the safety officer acknowledges or
overrides it — with a mandatory reason — and every decision lands in an
append-only audit log (`audit/decisions.jsonl`), itself a compliance artifact.

Full technical reference: `DOCUMENTATION.md`. Narrative (problem and
solution): `PROBLEM_AND_SOLUTION.md`. Demo walkthrough: `DEMO.md`.

## Quick start
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q                                    # checkpoints
.venv/bin/python -m compiler.compile compiler/corpus/factories_act_s36.txt
.venv/bin/python server.py                             # dashboard on :8000
```

## Layout
```
rules/      schema.py, gold_rules.yaml (ground truth), compiled/
compiler/   compile.py (LLM → Rule JSON), corpus/ (public regulation text)
replay/     harness.py, scenarios/coker_h2s.csv
engine/     state.py, evaluator.py (single-sensor vs compiler modes), explain.py
adapters/   mqtt_in.py, webhook_out.py
ui/         Leaflet floorplan dashboard (served by server.py)
metrics/    report.py (lead time, coverage, detection delta)
```
