from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import re
from datetime import UTC, datetime
from typing import Any

from ingest.store import FrameStore

PAUSE_PREFIX = "fire/v2/pauses"
PAUSE_RE = re.compile(r"^fire/v2/pauses/(\d{13})\.json$")
REQUIRED = ("FIRE_BUDGET_SECRET", "FIRE_BUDGET_ID", "FIRE_PROJECT_ID", "FIRE_TEAM_ID")


def configured() -> bool:
    return all(os.environ.get(name, "").strip() for name in REQUIRED)


def resume_after() -> datetime | None:
    value = os.environ.get("FIRE_BUDGET_RESUME_AFTER", "").strip()
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed > datetime.now(UTC):
        raise ValueError("invalid budget resume time")
    return parsed.astimezone(UTC)


def paused(store: FrameStore) -> bool:
    resumed = resume_after()
    is_paused = False
    for path in store.list_prefix(PAUSE_PREFIX):
        match = PAUSE_RE.fullmatch(path)
        if match is None:
            raise ValueError("invalid budget pause path")
        stamp = int(match.group(1))
        marker = store.get_authoritative_json(path)
        if not isinstance(marker, dict) or marker != {"createdAt": stamp}:
            raise ValueError("invalid budget pause marker")
        if resumed is None or stamp >= int(resumed.timestamp() * 1000):
            is_paused = True
    return is_paused


def record_event(store: FrameStore, body: bytes, signature: str) -> bool:
    if not configured():
        raise ValueError("budget protection is not configured")
    expected = hmac.new(os.environ["FIRE_BUDGET_SECRET"].encode(), body, hashlib.sha1).hexdigest()  # noqa: S324
    if not hmac.compare_digest(expected, signature):
        raise ValueError("invalid signature")
    data = json.loads(body)
    if not isinstance(data, dict) or data.get("type") != "budget.reached" or not isinstance(data.get("payload"), dict):
        raise ValueError("invalid event")
    payload: dict[str, Any] = data["payload"]
    if (payload.get("teamId"), payload.get("scope"), payload.get("scopeId"), payload.get("budgetId")) != (
        os.environ["FIRE_TEAM_ID"],
        "project",
        os.environ["FIRE_PROJECT_ID"],
        os.environ["FIRE_BUDGET_ID"],
    ):
        raise ValueError("unexpected event")
    if payload.get("budgetAmount") != 4:
        raise ValueError("unexpected budget amount")
    threshold = payload.get("thresholdPercent")
    stamp = data.get("createdAt")
    if not isinstance(threshold, (int, float)) or isinstance(threshold, bool) or not math.isfinite(threshold):
        raise ValueError("invalid threshold")
    if not isinstance(stamp, int) or isinstance(stamp, bool) or stamp <= 0 or stamp > int(datetime.now(UTC).timestamp() * 1000) + 300000:
        raise ValueError("invalid event time")
    resumed = resume_after()
    if threshold < 75 or (resumed is not None and stamp < int(resumed.timestamp() * 1000)):
        return False
    store.put_json(f"{PAUSE_PREFIX}/{stamp}.json", {"createdAt": stamp}, cache_seconds=60, overwrite=False)
    return True
