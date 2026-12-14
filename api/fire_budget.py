from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ingest.config import Settings  # noqa: E402
from ingest.cron import write_json  # noqa: E402
from ingest.fire.budget import record_event  # noqa: E402
from ingest.local_store import open_store  # noqa: E402


class handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        try:
            if os.environ.get("VERCEL_ENV") != "production":
                raise ValueError("budget endpoint requires production")
            size = int(self.headers.get("Content-Length", "0"))
            if size <= 0 or size > 16384:
                raise ValueError("invalid body length")
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("short body")
            settings = Settings.from_env()
            if settings.storage_backend != "blob":
                raise ValueError("budget guard requires Blob")
            record_event(open_store(settings), body, self.headers.get("x-vercel-signature", ""))
        except (ValueError, TypeError, json.JSONDecodeError):
            write_json(self, 400, {"ok": False})
            return
        except Exception:  # noqa: BLE001 - return retryable error without exposing details
            write_json(self, 500, {"ok": False})
            return
        write_json(self, 200, {"ok": True})
