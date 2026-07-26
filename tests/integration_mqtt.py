"""Phase 7 checkpoint (run as a script, not pytest — it orchestrates processes):

  embedded MQTT broker (amqtt)
    ← publisher replaying the coker scenario onto plant/<zone>/sensors|permits
    → adapters.mqtt_in consuming the feed with the SAME evaluator
    → adapters.webhook_out POSTing alerts to a local receiver

PASS = the compound pre-emptive alert arrives at the webhook receiver,
clause citation intact, having travelled MQTT -> engine -> webhook.
"""
import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

BROKER_PORT = 18883
WEBHOOK_PORT = 9099

received: list[dict] = []


class Hook(BaseHTTPRequestHandler):
    def do_POST(self):
        received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):  # quiet
        pass


async def main() -> int:
    # 1. embedded broker
    from amqtt.broker import Broker
    broker = Broker({
        "listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{BROKER_PORT}"}},
        "auth": {"allow-anonymous": True},
        "sys_interval": 0,
    })
    await broker.start()

    # 2. webhook receiver (the "external EHS system")
    srv = HTTPServer(("127.0.0.1", WEBHOOK_PORT), Hook)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    # 3. the adapter under test, as a real subprocess
    env = dict(os.environ, WEBHOOK_URL=f"http://127.0.0.1:{WEBHOOK_PORT}/alerts")
    adapter = subprocess.Popen(
        [os.path.join(ROOT, ".venv", "bin", "python"), "-m", "adapters.mqtt_in",
         "--port", str(BROKER_PORT), "--max-alerts", "7"],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    await asyncio.sleep(2.0)  # let it subscribe

    # 4. publisher: replay the scenario over MQTT
    import paho.mqtt.client as mqtt
    from replay.harness import load_stream
    pub = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    pub.connect("127.0.0.1", BROKER_PORT)
    pub.loop_start()
    for item in load_stream():
        if item["type"] == "sensor":
            payload = {"t_min": item["t_min"], **item["values"]}
            pub.publish(f"plant/{item['zone']}/sensors", json.dumps(payload), qos=1)
        else:
            payload = {k: item[k] for k in ("t_min", "event", "permit_id", "permit_type", "note")}
            pub.publish(f"plant/{item['zone']}/permits", json.dumps(payload), qos=1)
        await asyncio.sleep(0.01)
    pub.loop_stop()

    # 5. wait for the adapter to see all 7 alerts and exit
    try:
        adapter.wait(timeout=30)
    except subprocess.TimeoutExpired:
        adapter.kill()
    out = adapter.stdout.read()
    await broker.shutdown()
    srv.shutdown()

    print(out)
    print(f"--- webhook receiver got {len(received)} alert(s) ---")
    compound = [a for a in received if a.get("rule_id") == "GOLD-COMPOUND-CSE-H2S-HOTWORK"]
    assert compound, "compound alert did not arrive at the webhook"
    a = compound[0]
    assert a["citation"].startswith("IS 15200:2002"), a["citation"]
    assert a["zone"] == "V-101" and a["t_min"] == 21
    print(f"PASS: MQTT -> engine -> webhook. Compound alert at t={a['t_min']} "
          f"delivered externally with citation: {a['citation']}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
