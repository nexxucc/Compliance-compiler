"""MQTT in-adapter: the plug-and-play proof.

The SAME evaluator that runs the replay consumes a standard MQTT feed — the
transport a real plant's gas detectors / SCADA gateway would publish on
(Sparkplug-style topic layout). Alerts go out through the webhook adapter.

Topics:
  plant/<zone>/sensors   payload {"t_min": 21, "h2s_ppm": 4.1, ...}
  plant/<zone>/permits   payload {"event": "permit_issued", "permit_id": ...}

Usage (against any broker — mosquitto, HiveMQ, EMQX, or the bundled amqtt):
  python -m adapters.mqtt_in --broker 127.0.0.1 --port 1883
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import paho.mqtt.client as mqtt  # noqa: E402

from adapters.webhook_out import post_alert  # noqa: E402
from engine.evaluator import Evaluator  # noqa: E402
from engine.explain import render, render_compact  # noqa: E402
from engine.state import PlantState  # noqa: E402
from replay.harness import load_zones  # noqa: E402

SENSOR_KEYS = ("h2s_ppm", "o2_pct", "lel_pct", "co_ppm", "co2_pct")


def make_engine(mode: str = "compiler") -> Evaluator:
    from server import active_ruleset  # reuse the same live rule library
    return Evaluator(active_ruleset(), PlantState(load_zones()), mode=mode)


def to_stream_item(topic: str, payload: dict) -> dict | None:
    """Map an MQTT message onto the engine's canonical stream item."""
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] != "plant":
        return None
    zone, kind = parts[1], parts[2]
    if kind == "sensors":
        return {"type": "sensor", "t_min": float(payload.get("t_min", 0)), "zone": zone,
                "values": {k: float(payload[k]) for k in SENSOR_KEYS if k in payload}}
    if kind == "permits":
        return {"type": "event", "t_min": float(payload.get("t_min", 0)),
                "event": payload.get("event", ""), "permit_id": payload.get("permit_id", ""),
                "permit_type": payload.get("permit_type", ""), "zone": zone,
                "note": payload.get("note", "")}
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description="Feed the engine from an MQTT broker")
    ap.add_argument("--broker", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--mode", default="compiler", choices=["baseline", "compiler"])
    ap.add_argument("--max-alerts", type=int, default=0, help="exit after N alerts (0 = run forever)")
    args = ap.parse_args()

    engine = make_engine(args.mode)
    seen = 0

    def on_message(client, userdata, msg):
        nonlocal seen
        try:
            item = to_stream_item(msg.topic, json.loads(msg.payload))
        except (ValueError, KeyError):
            return
        if item is None:
            return
        for alert in engine.step(item):
            seen += 1
            print(render(alert), flush=True)
            delivered = post_alert(render_compact(alert))
            print(f"   ↪ webhook {'delivered' if delivered else 'skipped (WEBHOOK_URL unset)'}",
                  flush=True)
            if args.max_alerts and seen >= args.max_alerts:
                client.disconnect()

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_message = on_message
    client.connect(args.broker, args.port, keepalive=30)
    client.subscribe("plant/#")
    print(f"[mqtt_in] engine mode={args.mode}, subscribed plant/# on "
          f"{args.broker}:{args.port}", flush=True)
    client.loop_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
