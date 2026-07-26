"""Replay harness: emits the scenario as a merged, time-ordered stream of
sensor ticks and permit/maintenance events, at a controllable speed.

Library use (engine, server, adapters):
    for item in load_stream():           # dicts, in t order
        ...
CLI use (Phase 3 checkpoint):
    python -m replay.harness --speed 0   # 0 = as fast as possible
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from typing import Iterator

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCEN = os.path.join(ROOT, "replay", "scenarios")
SENSORS_CSV = os.path.join(SCEN, "coker_h2s.csv")
EVENTS_CSV = os.path.join(SCEN, "coker_h2s_events.csv")
ZONES_JSON = os.path.join(SCEN, "coker_zones.json")


def load_zones() -> dict:
    with open(ZONES_JSON, "r", encoding="utf-8") as fh:
        return json.load(fh)


def load_stream(sensors_csv: str = SENSORS_CSV,
                events_csv: str = EVENTS_CSV) -> Iterator[dict]:
    """Yield {'type':'event',...} and {'type':'sensor',...} dicts in time order.
    Events at minute t are emitted before that minute's sensor ticks."""
    rows: list[tuple[float, int, dict]] = []  # (t, order, item)
    with open(events_csv, "r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append((float(r["t_min"]), 0, {
                "type": "event", "t_min": float(r["t_min"]), "event": r["event"],
                "permit_id": r["permit_id"], "permit_type": r["permit_type"],
                "zone": r["zone"], "note": r["note"],
            }))
    with open(sensors_csv, "r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            rows.append((float(r["t_min"]), 1, {
                "type": "sensor", "t_min": float(r["t_min"]), "zone": r["zone"],
                "values": {k: float(r[k]) for k in
                           ("h2s_ppm", "o2_pct", "lel_pct", "co_ppm", "co2_pct")},
            }))
    rows.sort(key=lambda x: (x[0], x[1]))
    for _, _, item in rows:
        yield item


def main() -> int:
    ap = argparse.ArgumentParser(description="Replay the coker H2S scenario")
    ap.add_argument("--speed", type=float, default=0.0,
                    help="real seconds per simulated minute (0 = no delay)")
    args = ap.parse_args()

    active: dict[str, dict] = {}
    last_t = 0.0
    for item in load_stream():
        if args.speed > 0 and item["t_min"] > last_t:
            time.sleep((item["t_min"] - last_t) * args.speed)
        last_t = item["t_min"]

        if item["type"] == "event":
            if item["event"] == "permit_issued":
                active[item["permit_id"]] = item
                print(f"t={item['t_min']:>4.0f}  EVENT  {item['permit_type']} "
                      f"{item['permit_id']} ISSUED in {item['zone']} — {item['note']}")
            else:
                print(f"t={item['t_min']:>4.0f}  EVENT  {item['event']} in "
                      f"{item['zone']} — {item['note']}")
        elif item["zone"] == "V-101":  # the zone that matters, keep output readable
            v = item["values"]
            permits = ",".join(f"{p['permit_id']}({p['zone']})" for p in active.values()) or "-"
            marker = "  << approaching 10 ppm TLV" if 8 <= v["h2s_ppm"] < 10 else (
                     "  ** TLV BREACHED **" if v["h2s_ppm"] >= 10 else "")
            print(f"t={item['t_min']:>4.0f}  V-101  H2S={v['h2s_ppm']:>5.2f} ppm  "
                  f"O2={v['o2_pct']:.1f}%  LEL={v['lel_pct']:.0f}%  "
                  f"permits[{permits}]{marker}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
