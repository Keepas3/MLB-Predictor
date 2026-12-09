"""Is a tick due? Standard library only, so the workflow can answer in seconds before `uv sync`.

The workflow is pinged every ten minutes during game hours; most pings should find
nothing to do. Due when any of these holds (read from state.json, which every tick
writes):
- a game starts within 24 h and has no lock yet (early lock);
- a game with a real start time starts within 65 min and has no final lock (window 60..5 min);
- game 2 of a doubleheader has no final lock and game 1 began 2 h 30 min ago or more
  (its final lock waits for game 1 to end);
- a started game is past its first pitch by 3 h and has no result stored yet; asked again
  at most every RESULT_RETRY_MINUTES, and for RESULT_BACKOFF_HOURS (rain delays, suspended
  games: the periodic refresh picks those up later);
- the last full run is older than REFRESH_HOURS (probable starters, start times, injuries);
- there is no state.json yet.
Deliberately generous: an unnecessary tick costs a minute; a missed lock is lost forever.

    python scripts/due_check.py [path/to/state.json]   ->  prints due=true|false
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

DEFAULT_STATE = Path(os.environ.get("MLB_STATE_DIR", Path(__file__).resolve().parents[1] / "state")) / "state.json"
EARLY_HOURS = 24
FINAL_CHECK_MINUTES = 65  # keep at or above tracking.locks.FINAL_WINDOW_START_MIN (a test checks)
GAME_ONE_MINUTES = 150  # a nine-inning game takes about 2 h 40 min since the pitch clock
RESULT_AFTER_MINUTES = 180
RESULT_RETRY_MINUTES = 20
RESULT_BACKOFF_HOURS = 6
REFRESH_HOURS = 3


def _t(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value)


def _result_due(tip: dt.datetime, now: dt.datetime, last: dt.datetime) -> bool:
    due_at = tip + dt.timedelta(minutes=RESULT_AFTER_MINUTES)
    if not (due_at <= now <= due_at + dt.timedelta(hours=RESULT_BACKOFF_HOURS)):
        return False
    return last < due_at or now - last >= dt.timedelta(minutes=RESULT_RETRY_MINUTES)


def is_due(state: dict | None, now: dt.datetime) -> tuple[bool, str]:
    if not state:
        return True, "no state yet"
    last_text = state.get("last_run")
    if not last_text or now - _t(last_text) > dt.timedelta(hours=REFRESH_HOURS):
        return True, "periodic refresh"
    last = _t(last_text)
    for g in state.get("upcoming", []):
        tip = _t(g["tip"])
        if not g.get("final") and g.get("after") and now - _t(g["after"]) >= dt.timedelta(minutes=GAME_ONE_MINUTES):
            if now - last >= dt.timedelta(minutes=8):
                return True, f"doubleheader game 2 {g['id']}: is game 1 over?"
        if tip <= now:  # started since the last run: wait for its result like any other
            if _result_due(tip, now, last):
                return True, f"result for {g['id']}"
            continue
        left = tip - now
        if g.get("tv", True) and not g.get("final") and left <= dt.timedelta(minutes=FINAL_CHECK_MINUTES):
            return True, f"final lock window for {g['id']}"
        if not g.get("early") and left <= dt.timedelta(hours=EARLY_HOURS):
            return True, f"early lock for {g['id']}"
    for g in state.get("awaiting_results", []):
        if _result_due(_t(g["tip"]), now, last):
            return True, f"result for {g['id']}"
    return False, "nothing due"


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_STATE
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    due, reason = is_due(state, dt.datetime.now(dt.UTC))
    line = f"due={'true' if due else 'false'}"
    print(f"{line}  ({reason})")
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as handle:
            handle.write(line + "\n")


if __name__ == "__main__":
    main()
