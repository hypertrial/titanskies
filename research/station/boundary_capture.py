"""Bounded read-only GTS subscription. Preserve each delivery including retransmissions."""

import json
import shutil
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path("../titanskies-data/boundary412")
BROKER = "globalbroker.meteo.fr"
TOPIC = "cache/a/wis2/de-dwd-gts-to-wis2/data/core/I/S/#"


def batch(kind):
    dest = ROOT / kind / datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    dest.mkdir(parents=True, exist_ok=False)
    return dest


def capture(seconds, focused=False):
    import paho.mqtt.client as mqtt

    if not 1 <= seconds <= 3600:
        raise ValueError("duration")
    dest = batch("gateway")
    print(dest, flush=True)
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.tls_set()
    client.username_pw_set("everyone", "everyone")
    delivered = 0

    def connected(c, _, flags, result, props):
        if result.is_failure:
            raise ConnectionError(str(result))
        topics = [TOPIC]
        if focused:
            topics = [TOPIC[:-1] + "+/+/+/" + origin for origin in ("EBUM", "SOCA", "NTAA", "NWBB", "EVRA", "SCSC", "EGRR", "SBBR")]
        c.subscribe([(t, 1) for t in topics])

    def subscribed(c, _, mid, codes, props):
        if not codes or any(r.is_failure for r in codes):
            raise ConnectionError("subscription failed")
        print("subscribed", TOPIC, flush=True)

    def receive(c, _, msg):
        nonlocal delivered
        if len(msg.payload) > 1024**2 or shutil.disk_usage(dest).free < 2**30:
            raise ValueError("capture limit")
        record = dict(
            time=datetime.now(UTC).isoformat(),
            topic=msg.topic,
            duplicate=msg.dup,
            retained=msg.retain,
            broker=BROKER,
            notice=msg.payload.decode(),
        )
        with (dest / f"{delivered:06}.json").open("x") as f:
            json.dump(record, f)
        delivered += 1

    client.on_connect, client.on_subscribe, client.on_message = connected, subscribed, receive
    client.connect(BROKER, 8883, 60)
    until = time.monotonic() + seconds
    try:
        while time.monotonic() < until and delivered < 3000:
            if client.loop(timeout=1) != mqtt.MQTT_ERR_SUCCESS:
                raise ConnectionError("interrupted subscription")
    finally:
        client.disconnect()
        print("deliveries", delivered)


if __name__ == "__main__":
    capture(int(sys.argv[1]), "--focused" in sys.argv)
