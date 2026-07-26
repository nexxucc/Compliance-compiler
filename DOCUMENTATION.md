# Prahari — The Compliance Compiler

Technical documentation. For the one-page overview see `README.md`; for the
demo walkthrough see `DEMO.md`; for the narrative see `PROBLEM_AND_SOLUTION.md`.

---

## 1. What this is

Prahari is **clause-cited decision support for plant safety officers**, built
for ET AI Hackathon 2026, Problem #1 (*AI-Powered Industrial Safety
Intelligence for Zero-Harm Operations*).

It does three things:

1. **Compiles** India's public industrial-safety regulations (Factories Act
   1948, IS 15200:2002, Petroleum Rules 2002, plant SOPs) into executable,
   schema-validated monitoring rules, using an LLM offline with human review.
2. **Evaluates** those rules continuously over a plant's live sensor and
   work-permit streams — including compound conditions (sensor × permit ×
   zone adjacency) and temporal trends — raising advisories *before* legal
   thresholds are breached, each citing the exact clause it enforces.
3. **Records** the human response. Every alert is advisory; the safety officer
   acknowledges or overrides (override requires a reason), and each decision
   is appended to an audit log.

The design thesis: the compound-risk logic industrial safety needs is not a
black-box ML model (no plant publishes incident training data) — **it is the
safety law itself, made executable.** This makes every alert explainable by
construction and requires no training data.

There is **no LLM in the alert path**. The LLM only authors rules, offline;
the runtime engine is deterministic Python.

## 2. Motivating incident

July 2025, MRPL refinery (Mangaluru): two contract workers died of H₂S
exposure in a confined space. A gas detector existed, a permit system existed,
and the law (Factories Act §36) existed — nothing connected them in time. The
bundled demo scenario reconstructs this failure mode and shows the engine
catching it 17 minutes before the threshold breach.

(The sensor data in this repo is a scripted replay and is always presented as
such; the regulations, thresholds, engine, and integration are real.)

---

## 3. Architecture

```
                       OFFLINE  (human-in-the-loop)
 ┌──────────────────────────────────────────────────────────────┐
 │ compiler/corpus/*.txt          compiler/compile.py           │
 │ (public regulation text) ───►  LLM API (str. output)    │
 │                                 · pydantic validation        │
 │                                 · one repair pass            │
 │                                 · confidence gate (<0.6      │
 │                                   quarantined, not active)   │
 │                                        │                     │
 │        rules/gold_rules.yaml   +   rules/compiled/*.json     │
 │        (hand-verified)             (machine-compiled)        │
 └───────────────────────────┬──────────────────────────────────┘
                             │  RuleSet (merged, deduped by id)
                             ▼
                RUNTIME  (deterministic, no LLM)
 ┌──────────────────────────────────────────────────────────────┐
 │ inputs                engine/                    outputs     │
 │ replay/harness.py ─┐  state.py   per-zone values,│           │
 │ (scenario CSVs)    │             history, permits,│──► ui/   │
 │                    ├► evaluator.py               │  dashboard│
 │ adapters/mqtt_in.py│   sensor thresholds         │           │
 │ (plant/# topics)   │   trend prediction (ETA)    │──► adapters│
 │                    │   permit × adjacency        │  webhook  │
 │                    │   all/any composition       │  _out.py  │
 │                    │   latch + re-arm            │           │
 │                    └─ explain.py (clause-cited   │           │
 │                       deterministic rendering) ──┘           │
 └──────────────────────────────────────────────────────────────┘
             ▲
   server.py (FastAPI): WS replay stream, REST API, static UI,
   /api/compile (live clause → rule), /api/ack (human decisions)
```

## 4. Repository layout

```
compliance-compiler/
├── README.md             quick start
├── DEMO.md               4-minute demo script + Q&A preparation
├── ARCHITECTURE.md       diagram + design decisions
├── DOCUMENTATION.md      this file
├── requirements.txt      Python dependencies
├── .env                  ANTHROPIC_API_KEY for the compiler
├── server.py             FastAPI app: REST + WebSocket + static UI
├── rules/
│   ├── schema.py         canonical Rule / Condition pydantic models
│   ├── gold_rules.yaml   11 hand-verified ground-truth rules
│   └── compiled/         machine-compiled rule files (JSON)
├── compiler/
│   ├── compile.py        regulation text → validated Rule JSON
│   └── corpus/           public regulation text + plant SOP
├── replay/
│   ├── harness.py        merged, time-ordered scenario stream
│   └── scenarios/        coker_h2s.csv, coker_h2s_events.csv, coker_zones.json
├── engine/
│   ├── state.py          per-zone state, trend regression, permits, adjacency
│   ├── evaluator.py      the two-mode rule engine
│   └── explain.py        clause-cited alert rendering (no LLM)
├── adapters/
│   ├── mqtt_in.py        MQTT feed → same evaluator
│   └── webhook_out.py    alert JSON → any external system
├── metrics/report.py     judge-facing numbers → metrics/report.md
├── ui/                   index.html, app.js, floorplan.svg
├── audit/decisions.jsonl append-only human-decision log (created at runtime)
└── tests/                pytest suites + MQTT integration script
```

---

## 5. The rule model (`rules/schema.py`)

A **Rule** is the executable form of one regulatory constraint:

| Field | Type | Meaning |
|---|---|---|
| `id` | str (`^[A-Z0-9_-]+$`) | unique; gold rules `GOLD-*`, compiled `C-*` |
| `title` | str | short human title |
| `source_doc` | str | e.g. `Factories Act 1948` |
| `clause_ref` | str | the cited clause, e.g. `Section 36(2)` — shown in every alert |
| `severity` | `info \| warning \| danger \| critical` | drives UI + zone color |
| `zone_scope` | str | `*` (every zone) or a zone id |
| `condition` | Condition tree | see below |
| `action` | str | imperative recommendation for the officer |
| `lead_time_target_min` | float | design target for pre-emption |
| `confidence` | 0–1 | compiler's self-estimate; `< 0.6` is quarantined |

**Condition** is a discriminated union on `kind`:

- `sensor` — instantaneous comparison: `{param, op, value}`.
  Params: `h2s_ppm, o2_pct, lel_pct, co_ppm, co2_pct`.
  Ops: `>= <= > < == !=`.
- `trend` — temporal: `{param, trending_to, within_min, window_min}`.
  True when a least-squares fit over the last `window_min` minutes predicts
  the value will cross `trending_to` within `within_min` minutes (and has not
  crossed yet, and the slope is positive).
- `permit` — `{permit_type, state, where}`.
  Types: `confined_space_entry, hot_work, cold_work`.
  `state`: `active` (an active permit exists) or `expired` (an expired,
  un-renewed permit exists — *not* "no permit").
  `where`: `same_zone | adjacent | any` (adjacency comes from the zones file).
- `all` / `any` — boolean composition over `of: [Condition, …]`.

Example — the compound rule that anchors the demo
(`GOLD-COMPOUND-CSE-H2S-HOTWORK`):

```yaml
condition:
  kind: all
  of:
    - {kind: permit, permit_type: confined_space_entry, state: active, where: same_zone}
    - {kind: trend,  param: h2s_ppm, trending_to: 10, within_min: 30}
    - {kind: permit, permit_type: hot_work, state: active, where: adjacent}
```

No single sensor can flag this; the combination is what killed people at MRPL.

## 6. The gold library (`rules/gold_rules.yaml`)

11 hand-authored rules, each traceable to a public source. They serve two
roles: (a) always-on verified rules at runtime, (b) ground truth the
compiler's output is fuzzy-matched against.

Key thresholds encoded (each with its statutory source):

| Parameter | Rule(s) | Threshold | Source |
|---|---|---|---|
| O₂ | GOLD-O2-LOW / GOLD-O2-HIGH | < 19.5 % / > 23.5 % | Factories Act §36(2) + OISD/PESO practice |
| LEL (entry) | GOLD-LEL-ENTRY | ≥ 10 % | OISD-STD-105 structure |
| LEL (hot work) | GOLD-LEL-HOTWORK (+trend) | ≥ 5 % (0 % at issue) | Factories Act §37(4), PESO GFHW |
| H₂S | GOLD-H2S-TLV / GOLD-H2S-IDLH | ≥ 10 ppm / ≥ 100 ppm | IS 15200:2002 |
| CO | GOLD-CO-LIMIT | ≥ 50 ppm | DGMS |
| CO₂ | GOLD-CO2-PROXY | > 1 % | DGMS mines circular |
| SIMOPS | GOLD-SIMOPS-CSE-HOTWORK | permits conflict | OISD-105 composite-permit control |
| Compound | GOLD-COMPOUND-CSE-H2S-HOTWORK | see §5 | IS 15200 + §36/§37 |

## 7. The compiler (`compiler/compile.py`)

Pipeline per corpus file:

1. Build a prompt embedding the Rule JSON schema, the sensor/permit
   vocabulary, and hard requirements (use only thresholds present in the
   text; cite `clause_ref`; encode permit-linked limits as `all` compounds;
   emit a `confidence` per rule).
2. Call the LLM through the Anthropic API with a **forced tool call**, so
   the output must conform to the rule JSON schema. Requires
   `ANTHROPIC_API_KEY` in `.env`.
3. Validate every emitted rule with pydantic. Invalid rules trigger **one
   repair pass** (errors are sent back to the model); anything still invalid
   is dropped loudly.
4. **Confidence gate**: rules with `confidence < 0.6` are written to
   `<stem>.flagged.json` and are *not* activated — a human reviews them.
   Valid rules land in `rules/compiled/<stem>.json`.

Usage:

```bash
.venv/bin/python -m compiler.compile compiler/corpus/factories_act_s36.txt
.venv/bin/python -m compiler.compile <file> --gold-check   # exit 0 iff ≥5 rules and ≥3 gold matches
COMPILER_MODEL=<model-id> …                                # model override
```

Corpus policy (important): OISD-STD-105's full text is paywalled and is **not**
reproduced. The corpus uses public statute text (Factories Act, Petroleum
Rules), IS 15200 limits, and a self-written SOP paraphrasing OISD-105's
publicly documented structure. §36's phrase "permissible limits" has no
numbers in the Act; the corpus supplies them from IS 15200/DGMS/OSHA and cites
each source.

## 8. The demo scenario (`replay/`)

Synthetic reconstruction of the MRPL failure mode, minute resolution, 46
minutes, three zones (`V-101` confined-space vessel, `PIPE-A` adjacent
transfer line, `CTRL` control room; adjacency in `coker_zones.json`).

| t (min) | Event |
|---|---|
| 0 | Gas-free test passes (H₂S 2 ppm, O₂ 20.9 %, LEL 0 %). Confined-space permit **CS-101** active in V-101; 2 workers enter. |
| 5 | Hot-work permit **HW-204** active in adjacent PIPE-A (welding). |
| 15 | Maintenance disturbs a sour-service line; H₂S starts rising +0.35 ppm/min. |
| 38 | H₂S crosses the 10 ppm TLV — the moment a conventional alarm finally trips. |

`replay/harness.py` merges the sensor CSV and the permit/maintenance event CSV
into one time-ordered stream (`load_stream()`), usable by the engine, the
server, the MQTT publisher, and the CLI (`python -m replay.harness --speed 0`).

## 9. The evaluator (`engine/`)

Two modes over identical data — this delta *is* the product:

- **`baseline`** ("Threshold only") — models a conventional alarm panel:
  every rule is stripped to its instantaneous sensor leaves; no permit
  context, no trends, no compounds. On the scenario it stays silent until
  t=38.
- **`compiler`** ("Compiled rules") — full condition-tree evaluation. On the
  scenario: SIMOPS conflict at t=5 (the moment the conflicting permit is
  issued), the critical compound alert at **t=21 (17 min lead)**, plus the
  instantaneous rules at t=38.

Mechanics:

- `PlantState` keeps per-zone latest values, a rolling history (for the
  least-squares trend), active/expired permits, and the adjacency map.
- Trend ETA: `eta = (trending_to − current) / slope`; fires when
  `0 < eta ≤ within_min` and the value hasn't crossed yet.
- **Latching**: each `(rule, zone)` fires once and re-arms only when its
  condition clears — no alert spam while a condition persists.
- Every alert carries: rule id, title, severity, zone, clause citation,
  a generated "why" (the concrete values/permits that satisfied each leaf),
  the recommended action, and `advisory: true`.

`engine/explain.py` renders alerts to text/JSON deterministically — the
reporting layer cannot embellish what was evaluated.

## 10. Server & API (`server.py`)

Run: `.venv/bin/python server.py` → http://localhost:8000 (or
`.venv/bin/uvicorn server:app --port 8000`).

| Endpoint | Method | Description |
|---|---|---|
| `/` | GET | dashboard |
| `/api/zones` | GET | zone polygons as GeoJSON + canvas size |
| `/api/rules` | GET | active rule library: `{count, gold, compiled, rules[]}` |
| `/api/compile` | POST | `{"text": "<clause>"}` → runs the real compiler; returns `{compiled[], flagged[]}`; valid rules become live immediately |
| `/api/ack` | POST | record a human decision — see §12 |
| `/api/audit` | GET | `{count, decisions[]}` (newest first) |
| `/ws?mode=baseline\|compiler&speed=<s>` | WS | replays the scenario at `speed` real-seconds per simulated minute |

WebSocket messages:

```jsonc
{"type": "sensor", "item": {"t_min": 21, "zone": "V-101", "values": {"h2s_ppm": 4.1, …}}}
{"type": "event",  "item": {"t_min": 5, "event": "permit_issued", "permit_id": "HW-204", …}}
{"type": "alert",  "alert": {"t_min": 21, "severity": "critical", "title": "…",
                             "zone": "V-101", "citation": "IS 15200:2002 + …",
                             "why": "…", "action": "…", "rule_id": "…",
                             "mode": "compiler", "advisory": true,
                             "lead_time_min": 17.0}}   // present when pre-emptive
{"type": "done",   "breach_t": 38.0}
```

The active rule set = gold rules + every non-flagged `rules/compiled/*.json`,
deduplicated by id. Note: rules compiled live via `/api/compile` persist as
`rules/compiled/live_*.json`; delete those files to return to the canonical
set (28 rules as of this writing).

## 11. Dashboard (`ui/`)

Plain HTML/JS (Leaflet from CDN, `CRS.Simple` over `floorplan.svg`). Design
rules: neutral dark palette; **color appears only when it means something**
(severity, active status); normal zones are gray; one accent color for
interaction; tabular numerals; monospace for ids/timestamps; no emojis.

Panels: plant map (zones escalate color with alert severity and **never
downgrade** — only a human decision de-escalates, red → amber), detection-mode
segmented control, V-101 atmosphere readouts, active permits, alert feed
(cards per §9 plus terse log lines), and the live compile box.

## 12. Human decisions & audit (`/api/ack`)

The system actuates nothing. Each alert card offers:

- **Acknowledge** — officer accepts the recommendation.
- **Override…** — officer rejects it; a **reason is mandatory** (400 without).

`POST /api/ack` body:

```json
{"rule_id": "GOLD-COMPOUND-CSE-H2S-HOTWORK", "zone": "V-101", "t_min": 21,
 "decision": "acknowledged" | "overridden", "reason": "…", "officer": "…"}
```

Each decision is appended to `audit/decisions.jsonl` (path overridable via
`AUDIT_DIR`) with a wall-clock timestamp — an append-only record of human
authority, itself a compliance artifact.

## 13. Integration (`adapters/`)

**MQTT in** — the same evaluator consuming a standard broker feed
(what a gas-detector gateway / SCADA edge publishes):

```
topic  plant/<zone>/sensors   payload {"t_min": 21, "h2s_ppm": 4.1, "o2_pct": 20.9, …}
topic  plant/<zone>/permits   payload {"t_min": 0, "event": "permit_issued",
                                       "permit_id": "CS-101",
                                       "permit_type": "confined_space_entry", "note": "…"}
```

```bash
.venv/bin/python -m adapters.mqtt_in --broker 127.0.0.1 --port 1883 [--mode compiler] [--max-alerts N]
```

**Webhook out** — every alert POSTed as the JSON in §10 to `WEBHOOK_URL`
(set as env var). A down receiver never breaks the engine (errors swallowed).
Used by both the server (compiler mode) and the MQTT adapter.

End-to-end proof: `tests/integration_mqtt.py` starts an embedded broker
(`amqtt`), replays the scenario over MQTT, runs the adapter as a subprocess,
and asserts the compound alert arrives at a local webhook receiver with its
citation intact.

## 14. Metrics (`metrics/report.py`)

`python -m metrics.report` regenerates `metrics/report.md` from a clean run —
the judge-facing numbers mapped to Problem #1's Evaluation Focus: pre-breach
alert counts per mode (0 vs 5), the 17-minute compound lead (33 min for the
first signal), rule/clause coverage, and the caught false negative.

---

## 15. Setup

Requirements: Python ≥ 3.11 (built on 3.14), internet for the UI CDN and the
compiler's LLM calls. For compiling rules: `ANTHROPIC_API_KEY` in `.env`.

```bash
cd ~/compliance-compiler
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q                 # expect: 17 passed
.venv/bin/python server.py          # dashboard on http://localhost:8000
```

Environment variables: `ANTHROPIC_API_KEY` (compiler SDK backend),
`COMPILER_MODEL` (LLM model id), `WEBHOOK_URL` (alert egress),
`AUDIT_DIR` (decision-log location, used by tests).

## 16. Testing & verification

| Command | Covers |
|---|---|
| `.venv/bin/pytest -q` | schema + gold library; evaluator (17-min lead asserted, baseline blindness, SIMOPS timing, latching, trend math); explanation rendering; ack/override/audit endpoints; `advisory` contract |
| `.venv/bin/python tests/integration_mqtt.py` | broker → adapter → engine → webhook, end-to-end |
| `.venv/bin/python -m compiler.compile … --gold-check` | live LLM compilation quality gate |
| `.venv/bin/python -m metrics.report` | regenerates the scorecard |

Browser-level flows (both modes, acknowledge, override dialog, live compile,
zone escalation) were verified with Playwright during development.

## 17. Design decisions

1. **The law is the model** — no training data required; explainable by
   construction; every alert cites its clause.
2. **LLM offline, engine deterministic** — the LLM only authors rules;
   low-confidence output is quarantined for human review; the alert path is
   auditable Python with no hallucination surface.
3. **Two modes on one stream** — the before/after against the single-sensor
   status quo is measured, not claimed.
4. **Module, not platform** — standard ingress (MQTT), standard egress
   (webhook); one evaluator behind both the dashboard and the adapters.
5. **Human authority by contract** — `advisory: true` on every alert; nothing
   is actuated; acknowledge/override with mandatory reason; append-only
   decision log; zone colors only de-escalate through a human decision.

## 18. Honest limitations

- **Sensor data is a scripted replay** — stated on the UI and in the metrics
  report. Engine, rules, compiler, and integration are real.
- The compiler targets a **curated clause style** (clauses with numeric limits
  or permit conditions), not arbitrary legal prose; ambiguity is handled by
  the confidence gate + human review, not claimed away.
- Adjacency is a static zone graph; real plants would derive it from layout.
- Single plant, single scenario, no auth/persistence beyond the audit log —
  hackathon scope by design.
- Not a certified functional-safety system (no SIL claims); it is an advisory
  layer beside, not inside, the safety instrumented system.

## 19. Extending

- **New rules**: add to `rules/gold_rules.yaml` (validated on load) or drop a
  corpus file in `compiler/corpus/` and compile it.
- **New scenario**: mirror the two CSVs + zones JSON in `replay/scenarios/`
  and point `replay/harness.py` at them.
- **New sensor param**: extend the `Param` literal in `rules/schema.py`, the
  scenario CSV columns, and (optionally) a UI readout tile.
- **New ingress**: implement an adapter that maps its input onto the two
  stream-item shapes in §8 and calls `Evaluator.step()` — see
  `adapters/mqtt_in.py` for the pattern.
