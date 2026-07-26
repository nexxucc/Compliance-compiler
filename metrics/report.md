# Metrics — scored against Problem #1's Evaluation Focus

Scenario: synthetic coker-unit confined-space H2S event (MRPL-style failure
mode), replayed identically through both modes. Sensor data is replayed /
synthetic; regulations and thresholds are real and cited.

| Evaluation Focus phrase | Result |
|---|---|
| **Compound risk detection vs single-sensor baselines** | Baseline: **0** pre-breach alerts (first alarm only AT the 10 ppm breach, t=38). Compiler: **5** pre-emptive alerts before the breach, incl. the compound (permit x trend x adjacent-permit) at t=21. |
| **Prediction lead time before incident threshold** | **17 min** for the critical compound alert; first pre-emptive signal (SIMOPS conflict) led by **33 min**. |
| **Geospatial evidence quality** | Every alert is zone-anchored (V-101 / PIPE-A) with adjacency reasoning ("hot work active *adjacent to* V-101"); live floorplan heatmap in the dashboard. Every alert is advisory: the officer acknowledges/overrides (override requires a reason) into an append-only decision log — human authority, recorded. |
| **Regulatory compliance coverage (OISD/Factory Act/DGMS)** | **28 rules live** (11 hand-verified gold + 17 LLM-compiled), citing 23 distinct clauses across: DGMS mines circular, DGMS permissible limits, Factories Act 1948, IS 15200:2002, IS 15200:2002 + Factories Act 1948, OISD-STD-105 (structure, publicly documented), PESO Gas-Free Hot Work certificate conditions, Plant Work-Permit SOP, The Factories Act, 1948. |
| **Reduction in false negative rate** | The scenario IS the caught false negative: a single-sensor panel stays silent until workers are exposed (t=38); the compiled law fires at t=21. Detected: 1/1 vs 0/1 pre-breach. |

## Alert timelines
| t (min) | Baseline (single-sensor) | Compiler (compiled regulation) |
|---|---|---|
| 5 | — | GOLD-SIMOPS-CSE-HOTWORK; C-HOTWORK-ADJ-CONFINED; C-CONFLICT-PERMITS-FLAG; C-SUSPEND-ON-ADJ-CONFLICT;  |
| 21 | — | GOLD-COMPOUND-CSE-H2S-HOTWORK;  |
| 38 | GOLD-H2S-TLV; C-H2S-TWA;  | GOLD-H2S-TLV; C-H2S-TWA;  |

*Honest caveat: sensor stream is a scripted replay; the engine, rules, compiler, MQTT/webhook integration and timings are real.*
