#!/bin/sh
set -eu

case "${1:-fire-ingest}" in
  fire-ingest) exec .venv/bin/python scripts/watch_fire.py ;;
  fire-ingest-once) exec .venv/bin/python scripts/watch_fire.py --once ;;
  *) exec "$@" ;;
esac
