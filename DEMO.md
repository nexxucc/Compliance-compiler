# Demo script — three beats, < 4 minutes

Setup (before you're on stage): `.venv/bin/python server.py` → open
http://localhost:8000. Terminal visible for beat 3. Practice once with
`pytest -q` green.

## Cold open (20 s)
> "In July 2025, two workers died inside a confined space at the MRPL refinery.
> H₂S. There was a gas detector. There was a permit system. There was a law —
> the Factories Act — written to prevent exactly this. All three existed;
> nothing connected them. We built the connection. We compile the law itself
> into a real-time engine."

## Beat 1 — Compile a clause, live (60 s)
1. Point at the header: **rules 28** (panel shows "11 verified · 17 compiled")
2. Paste into the compile box a §36-style excerpt with numeric limits
   (keep one ready in a scratchpad; any clause + annex numbers works).
3. Click **Compile** → rules appear with clause citations + confidence;
   rule counter ticks up.
> "Paste any regulation. Thirty seconds later it's not a PDF — it's a living
> constraint, watching the plant, citing its own clause."

## Beat 2 — Before / after (90 s)
1. Click **Threshold only** (the status quo). Narrate as the replay runs:
   permits get issued, welding starts next to an occupied vessel, H₂S creeps
   up — **and the panel stays green** until t=38, when workers are already
   exposed. "This is exactly the MRPL failure mode."
2. Click **Compiled rules**. Same data, same plant:
   - t=5 — SIMOPS conflict flagged the moment the adjacent hot-work permit is
     issued (four independent rules, incl. machine-compiled ones, agree).
   - t=21 — the critical compound alert: *entry permit + rising trend + adjacent hot
     work*, **17 minutes before the threshold breach**, V-101 turns red, and it
     cites **IS 15200 TLV 10 ppm + Factories Act §36(2) & §37(4)**.
3. **Click Acknowledge on the compound alert** — the badge appears, V-101
   shifts red→amber, and the decision counter ticks up.
> "No single sensor saw this. The law, compiled, saw it 17 minutes early —
> and notice what it did NOT do: it didn't shut anything down. It recommended,
> cited the clause, and waited for a human. The officer decides; the system
> records the decision. That audit trail is itself a compliance document."

## Beat 3 — Plug and play (45 s)
Terminal: `WEBHOOK_URL=http://127.0.0.1:9099/alerts .venv/bin/python tests/integration_mqtt.py`
> "Same engine, no dashboard: it subscribes to a standard MQTT feed — what a
> real gas-detector gateway publishes — and pushes clause-cited alerts into any
> EHS system by webhook. It's a module you drop on a plant, not a platform you
> migrate to."

## Close (20 s) — the metrics slide (from `metrics/report.md`)
> "0 pre-breach alerts in single-sensor mode; 5 in compiler mode. 17-minute
> lead. 28 live rules citing 23 clauses of real Indian law. The sensor data is
> replayed — the regulations, the engine and the integration are real. This is
> compliance coverage you can *measure*."

### Q&A armour
- **"Nobody trusts AI with safety decisions."** — Neither do we, which is why
  it makes none. No LLM in the alert path; the engine is deterministic rules;
  every alert is advisory and clause-cited; the human acknowledges or overrides
  (with a recorded reason). *Point at the Acknowledge button and the audit
  counter.* Precedent: GPWS in aviation — advisory automation is standard in
  the most safety-critical, human-controlled domains.
- **"Isn't compliance a manual job?"** — Manual compliance is why MRPL
  happened: the reading, the permit and the law all existed and no human could
  connect them in time. We automate the *watching* (humanly impossible at
  40 sensors × permits × adjacency, continuously); the *deciding* stays human.
- **"Isn't this Sphera/Enablon?"** — Those are workflow suites where humans
  hand-configure checklists. We compile the *regulation text itself* into
  runtime rules evaluated against live sensor+permit state, clause-cited.
- **"LLM in the alert path?"** — No. LLM compiles offline, human reviews
  (low-confidence rules are quarantined), the runtime engine is deterministic.
- **"Real data?"** — Replay is synthetic and we say so; thresholds and law are
  real and cited. Point at the caveat line in the metrics report.
