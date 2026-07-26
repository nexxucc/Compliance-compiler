# Architecture — The Compliance Compiler

```
                        OFFLINE (human-in-the-loop)
  ┌────────────────────────────────────────────────────────────────┐
  │  Public regulations                 compiler/compile.py        │
  │  Factories Act §36/§36A/§37 ─────►  LLM API (str. output) │
  │  IS 15200:2002 (H2S)                • pydantic validation      │
  │  Petroleum Rules 2002               • repair pass              │
  │  Plant permit SOP                   • confidence gate (<0.6    │
  │                                       quarantined for review)  │
  │                                        │                       │
  │                                        ▼                       │
  │   rules/gold_rules.yaml   +   rules/compiled/*.json            │
  │   (11 hand-verified)          (17 machine-compiled)            │
  └───────────────────────┬────────────────────────────────────────┘
                          │ RuleSet (28 live, clause-cited)
                          ▼
                RUNTIME (deterministic — no LLM in the alert path)
  ┌────────────────────────────────────────────────────────────────┐
  │ inputs                    engine/                     outputs  │
  │                                                                │
  │ replay/harness.py ──┐   state.py: per-zone values,  ┌─► ui/    │
  │ (scenario CSV)      │   history, permits, adjacency │  Leaflet │
  │                     ├─► evaluator.py:               │  floor-  │
  │ adapters/mqtt_in.py │   • sensor thresholds         │  plan +  │
  │ (plant/# topics —   │   • trend prediction (ETA to  │  toggle  │
  │  gas detectors /    │     limit via least squares)  │          │
  │  SCADA gateway)     │   • permit × adjacency        ├─► adapters│
  │                     │   • all/any composition       │  webhook │
  │                     │   • latch + re-arm            │  _out.py │
  │                     │                               │  (EHS /  │
  │                     │   explain.py: clause-cited,   │  PTW /   │
  │                     └── deterministic rendering  ───┘  SIEM)   │
  └────────────────────────────────────────────────────────────────┘
                          ▲
              server.py (FastAPI): /ws replay stream, /api/rules,
              /api/zones, /api/compile (live clause → rule, demo beat 1)
```

## Design decisions
1. **The law is the model.** No training data needed — the compound-risk logic
   is compiled from regulation text, so every alert is explainable by
   construction and cites its clause.
2. **LLM offline, engine deterministic.** The LLM only *authors* rules;
   humans review low-confidence output; the runtime path is pure Python —
   auditable, testable, no hallucination surface at alert time.
3. **Two evaluation modes on one stream** power the before/after: `baseline`
   (instantaneous single-sensor thresholds — the status quo) vs `compiler`
   (compound + temporal). The delta *is* the product.
4. **Module, not platform.** Standard ingress (MQTT topics a gateway already
   publishes), standard egress (webhook JSON any EHS consumes). One evaluator
   behind both the dashboard and the adapters.
5. **Human authority, by contract.** Every alert carries `advisory: true` and
   actuates nothing. The safety officer acknowledges or overrides each alert —
   an override requires a recorded reason — via `POST /api/ack`, into an
   append-only decision log (`audit/decisions.jsonl`). The system watches;
   the human decides; the log proves it.

## Verification
- `pytest -q` — 12 tests: schema, evaluator (17-min lead asserted), explain.
- `tests/integration_mqtt.py` — live broker → engine → webhook, end-to-end.
- `python -m metrics.report` — the judge-facing numbers, regenerated per run.
