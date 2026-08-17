#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Cron wrapper for Linux hosts (e.g. Oracle Cloud free tier).
# Runs the agent inside its virtualenv without needing 'activate'.
# Any args are passed through, e.g.:  ./run.sh --heartbeat
# ---------------------------------------------------------------------------
cd "$(dirname "$0")" || exit 1
exec ./.venv/bin/python main.py "$@"
