# Prahari — From Written Law to Living Safeguard

---

# I. Anatomy of a Preventable Death

## Workers die with the data already on the table

India's heavy industry loses roughly three workers every day in registered
factories. The most instructive recent case is the one this project is built
around: in **July 2025, two contract workers died of hydrogen-sulphide
poisoning inside a confined space at the MRPL refinery, Mangaluru**. Reported
H₂S levels were on the order of hundreds of ppm against a legal exposure limit
of 10 ppm and an immediately-dangerous-to-life threshold of 100 ppm.

What makes this a systems failure rather than bad luck is what was already
present at the site:

- **A gas detector existed** — the reading was measurable.
- **A permit-to-work system existed** — the entry should have been authorised
  and conditioned on a gas test.
- **The law existed** — Factories Act 1948 §36 prohibits exactly this entry
  unless the atmosphere is within permissible limits and certified by a
  competent person.

Every piece of information needed to prevent the deaths was available.
**Nothing connected them in time.** This is the recurring pattern across
Indian process industry (ET AI Hackathon 2026, Problem #1, names it
directly): data present, but unacted upon.

## Why the status quo fails

**1. Alarms are single-sensor and instantaneous.** A conventional panel trips
when one reading crosses one threshold — at which point workers are already
exposed. It knows nothing about *context*: whether people are inside the
vessel, whether welding is happening one zone over, whether the reading is
flat or climbing.

**2. Dangerous situations are compound.** The lethal condition is rarely one
number. It is a *combination*: an occupied confined space **and** a rising
toxic-gas trend **and** an ignition source authorised next door. No single
sensor can flag that combination, and no human can continuously cross-check
40 sensors × active permits × zone adjacency, at 3 a.m., across a shift
change.

**3. Compliance is checked on paper, after the fact.** The regulations that
encode a century of learned-the-hard-way safety logic — Factories Act
§36/§37, IS 15200, Petroleum Rules 2002, OISD/DGMS standards — live as PDF
prose, verified by quarterly audits and clipboards. An incident develops in
minutes; the compliance check happens months apart.

**4. The obvious "AI fix" is untrustable and unbuildable.** Training a model
to predict incidents requires incident data plants do not publish, and its
output — an opaque risk score — is precisely the kind of black box that no
safety officer, regulator, or court will act on. Safety-critical domains
reject "trust me, risk = 0.87", and they are right to.

## The problem, stated precisely

> Continuously connect what plants already have — sensor readings, permit
> state, and the written law — so that developing compound hazards are
> surfaced *before* legal thresholds are breached, in a form a human can
> verify, trust, and remain in command of.

---

# II. The Law, Made Executable

## The central idea

The insight that makes the problem tractable: **the compound-risk logic
industrial safety needs does not have to be learned from data — it is already
written down.** "No entry unless O₂ is between 19.5 % and 23.5 %." "No hot
work above 5 % LEL." "Suspend the permit when the atmosphere trends toward a
limit before the next scheduled re-test." These clauses *are* executable
conditions — they have parameters, thresholds, and scope. They are simply
trapped in prose.

Prahari treats regulation the way a programming language treats source code.
A **compiler** turns clause text into validated, machine-readable rules; a
**deterministic engine** evaluates those rules continuously against the
plant's live state; and a **human decision layer** keeps the officer in
command of every outcome. No training data is needed, and every alert is
explainable by construction, because its logic *is* a citable clause.

The system divides cleanly into an offline half (where the AI lives) and a
runtime half (where it deliberately does not).

## Stage 1 — Compilation: clause text in, executable rules out

The compiler is a large language model (accessed through the Anthropic API) operating under a strict contract. It is
given a regulation excerpt and must return rules in a fixed JSON schema. The
prompt enforces the rules of engagement:

- **Use only thresholds present in the text.** Numbers are never invented;
  if a clause has no runtime-checkable condition, it is skipped.
- **Cite everything.** Each rule must carry its `clause_ref` (e.g.
  *"Section 36(2)"*) and `source_doc` — this citation travels with every
  alert the rule ever raises.
- **Encode context.** Where the text ties a limit to an active permit, the
  rule must combine the sensor condition with the permit condition, not
  strip the context away.
- **Self-assess.** Every rule carries a `confidence` score from the model.

A concrete example. This input clause (Factories Act §36 with its plant-SOP
annex supplying the numeric "permissible limits"):

> *"No person shall be required or allowed to enter any confined space …
> until all practicable measures have been taken to … bring its level within
> the permissible limits … Hydrogen sulphide (h2s_ppm): permissible exposure
> 10 ppm (TLV-TWA) … These limits apply while a confined-space entry permit
> is active in the zone."*

compiles into this rule:

```json
{
  "id": "C-H2S-TWA",
  "title": "Hydrogen sulphide above 10 ppm permissible exposure during confined-space entry",
  "source_doc": "The Factories Act, 1948",
  "clause_ref": "Section 36(2), Annex permissible limits (IS 15200:2002, TLV-TWA)",
  "severity": "danger",
  "condition": {"kind": "all", "of": [
      {"kind": "sensor", "param": "h2s_ppm", "op": ">", "value": 10},
      {"kind": "permit", "permit_type": "confined_space_entry",
       "state": "active", "where": "same_zone"}]},
  "action": "Withdraw entrants from the confined space and re-ventilate until hydrogen sulphide is at or below the 10 ppm permissible exposure limit.",
  "confidence": 0.9
}
```

The output then passes through three safety layers before it can ever run:

1. **Schema validation** (pydantic). Malformed rules are rejected outright;
   the validation errors are sent back to the model for **one repair pass**,
   and anything still invalid is dropped loudly — never silently kept.
2. **A confidence gate.** Rules below 0.6 confidence are written to a
   quarantine file for **human review** instead of being activated.
   Restraint is a feature: a wrong rule in a safety system is worse than a
   missing one.
3. **A gold-standard check.** Eleven hand-verified rules — built directly
   from the statute text and standards (O₂ 19.5–23.5 %, LEL 10 %/5 %, H₂S
   10/100 ppm, CO 50 ppm, the SIMOPS conflict, the compound rule) — act as
   ground truth. Compiled rules are fuzzy-matched against them (same
   parameter, same threshold, same direction) as an automated quality gate
   on the compiler itself.

In the current build this yields **28 live rules citing 23 distinct clauses**
across the Factories Act, IS 15200:2002, Petroleum Rules 2002, DGMS limits,
PESO gas-free certificate conditions, and OISD-105's publicly documented
permit structure. Compilation is also exposed live: paste a clause into the
dashboard and it becomes an active, cited rule in about thirty seconds.

A deliberate legal-hygiene point: OISD-STD-105's full text is
licence-restricted and is *not* reproduced; the corpus uses public statute
text plus a self-written SOP paraphrasing OISD's publicly documented
structure. And where §36 says "permissible limits" without numbers, the
corpus supplies them from IS 15200/DGMS/OSHA — each number tagged with its
source, so even the thresholds are citable.

## Stage 2 — The rule language: expressive enough for real hazards

Compiled rules share one small, composable condition language — four
primitive kinds plus boolean composition:

- **`sensor`** — an instantaneous comparison on a zone's latest reading
  (`h2s_ppm >= 10`). This is all a conventional alarm panel has.
- **`trend`** — a *temporal* condition: true when a least-squares fit over
  the last N minutes of readings predicts the value will cross a threshold
  within M minutes (and it has not crossed yet, and it is genuinely rising).
  This is what converts an alarm into a forecast: `eta = (limit − current) /
  slope`.
- **`permit`** — a *context* condition: a permit of a given type
  (confined-space entry, hot work, cold work) is active — in the **same
  zone**, in an **adjacent zone** (via the plant's zone-adjacency graph), or
  anywhere. The distinction between "active permit exists" and "expired,
  un-renewed permit exists" is modelled explicitly.
- **`all` / `any`** — arbitrary boolean nesting of the above.

The rule that anchors the whole project — the one that would have flagged
MRPL — reads almost like the hazard analysis a safety engineer would write:

```yaml
condition:
  kind: all
  of:
    - {kind: permit, permit_type: confined_space_entry, state: active, where: same_zone}
    - {kind: trend,  param: h2s_ppm, trending_to: 10, within_min: 30}
    - {kind: permit, permit_type: hot_work, state: active, where: adjacent}
```

*People inside the vessel, toxic gas climbing toward the legal limit, an
ignition source authorised next door.* No single sensor can express this.
Three lines of compiled law can.

## Stage 3 — The runtime engine: deterministic on purpose

Everything after compilation is plain, auditable Python. **There is no LLM in
the alert path** — nothing can hallucinate at the moment that matters.

The engine maintains, per zone: the latest readings, a rolling history window
(for the trend regression), the set of active and expired permits, and the
adjacency graph. Each incoming tick — a sensor row or a permit event — is one
`step()`: every rule is evaluated against every zone in its scope.

Three behaviours matter operationally:

- **Latching.** A rule fires once per (rule, zone) and re-arms only when its
  condition clears — a persisting hazard produces one alert, not an alert
  storm that trains operators to ignore the panel.
- **Evidence capture.** As a condition tree evaluates true, the engine
  records *why* — the concrete values and permit IDs that satisfied each
  leaf ("CS-101 active in V-101; h2s_ppm = 4.1 rising 0.22/min → crosses 10
  in ~26 min; HW-204 active adjacent"). That explanation ships inside the
  alert, rendered by a deterministic template, not a language model.
- **Two modes over the same stream.** The engine can run as itself
  (`compiler` mode) or deliberately crippled to instantaneous single-sensor
  thresholds only (`baseline` mode) — a faithful model of the status-quo
  alarm panel. The before/after is therefore *measured on identical data*,
  not asserted.

## Stage 4 — The human layer: advice, authority, evidence

Prahari decides nothing. Every alert carries `advisory: true` and actuates
nothing — no valve, no shutdown, no permit revocation. What the safety
officer receives is: severity, the compound condition in plain terms, the
**cited clause**, the concrete triggering values, and a recommended action.

The officer then makes the decision the system cannot and should not make:

- **Acknowledge** — accept the recommendation and act; or
- **Override** — reject it, with a **mandatory written reason**.

Both land in an append-only audit log:

```json
{"at": "2026-07-16T17:18:33+05:30", "t_min": 21,
 "rule_id": "GOLD-COMPOUND-CSE-H2S-HOTWORK", "zone": "V-101",
 "decision": "overridden",
 "reason": "sensor calibration test in progress, reading confirmed spurious",
 "officer": "demo-officer"}
```

This inverts the usual trust argument. The system does not ask to be trusted
with decisions — it *documents* that humans made them, which is precisely
what a regulator asks for after an incident. Even the visual language obeys
the principle: a zone's colour can only *escalate* with alert severity;
only a human decision de-escalates it. The precedent is aviation's
ground-proximity warning — advisory automation is standard equipment in the
most safety-critical, human-commanded domain there is, because pilots keep
authority and machines keep vigil.

## Stage 5 — Integration: a module, not a platform

A safety tool that requires a plant to replace its systems will never be
deployed. Prahari is built as a connective module around one engine:

- **Ingress — MQTT.** The adapter subscribes to the topic layout a
  gas-detector gateway or SCADA edge already publishes
  (`plant/<zone>/sensors`, `plant/<zone>/permits`) and feeds the identical
  evaluator. Any historian or gateway that can publish JSON can drive it.
- **Egress — webhook.** Every alert is POSTed as JSON — citation, evidence,
  recommended action, advisory flag — to any EHS, permit, or control-room
  system. A down receiver never breaks the engine.
- **Proven, not promised.** An automated integration test stands up a real
  MQTT broker, replays the scenario over it, runs the adapter as a separate
  process, and asserts the compound alert arrives at an external webhook
  receiver with its clause citation intact.

The bundled dashboard (plant floorplan with live zone status, atmosphere
readouts, permit board, alert feed, mode toggle, live clause-compiler) is one
consumer of that same engine — not the product's boundary.

## The proof: MRPL, replayed and measured

A scripted replay reconstructs the failure mode at minute resolution:
workers enter vessel V-101 on a valid permit (gas test clean at t+0),
welding is authorised on the adjacent line at t+5, maintenance disturbs a
sour-service line at t+15, and H₂S climbs from 2 ppm toward the 10 ppm legal
limit, crossing it at t+38. Identical data, two modes:

| | Threshold-only (status quo) | Compiled rules (Prahari) |
|---|---|---|
| Permit conflict flagged | never | **t+5** — the moment the adjacent hot-work permit is issued (four independent rules, gold and machine-compiled, agree) |
| Critical compound alert | never — cannot be expressed | **t+21** — citing IS 15200 TLV & Factories Act §36(2)/§37(4) |
| First alarm | t+38, at the breach — workers already exposed | t+5 |
| Pre-breach alerts | **0** | **5** |
| Lead time on the critical alert | 0 | **17 minutes** |

Seventeen minutes is the difference between an evacuation and an
investigation. The false negative that killed the MRPL workers is caught
1/1 by the compiled law and 0/1 by the status quo.

**Honesty note:** the sensor stream is a scripted replay and is labelled as
such everywhere it appears. The regulations, thresholds, compiler, engine,
timings, and MQTT/webhook integration are real, and the system is covered by
an automated suite — 17 tests (including the asserted 17-minute lead) plus
the end-to-end integration test, all passing.

## What adoption looks like

For a real site, the on-ramp is deliberately short: describe the zones and
their adjacency (one JSON file); point the gateway's MQTT feed at the
adapter; compile the site's own SOPs and applicable clauses; review and
activate the rules; wire the webhook into the existing EHS system. The
plant keeps its sensors, its permit workflow, and its chain of authority —
Prahari adds only the layer whose absence keeps turning recoverable
situations into fatalities.

## Why this approach wins

- **No data problem.** The "model" is public law — no proprietary incident
  data, no cold start, and improving it means compiling more clauses, not
  gathering more casualties.
- **Trustable by construction.** Deterministic rules, clause citations,
  quarantined low-confidence output, visible human control — the opposite
  of a black box, in a domain that rightly refuses black boxes.
- **Compliance becomes measurable.** "Regulatory coverage" stops being an
  audit binder and becomes a number on a screen: which clauses are live,
  what they caught, how early, and what the human decided.
- **Deployable where it matters.** It drops into existing infrastructure as
  a module — which is the only form in which this class of problem ever
  actually gets solved.
