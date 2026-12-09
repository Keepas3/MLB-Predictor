"""Report drift in the code the three forecasters share (NBA, NFL, MLB).

    uv run python scripts/check_core.py            # table of shared units: same / differs / missing
    uv run python scripts/check_core.py --diff     # also print the differences
    uv run python scripts/check_core.py --strict   # exit 1 if anything differs (for CI, once settled)

The shared pieces stay at the same paths in each repository (no shared package to version
and publish). This compares them after normalizing what is meant to differ: the package
name, the environment-variable prefix and the user agent. A unit is a whole file, or one
top-level function or class within a file. Sibling repositories are looked for next to this
one (../nba-predictor, ../nfl-predictor); a missing one is skipped.
"""

from __future__ import annotations

import ast
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPORTS = ("nba", "nfl", "mlb")
HERE = "mlb"

# file -> None for the whole file, or the top-level names that are shared
SHARED: dict[str, tuple[str, ...] | None] = {
    "ingest/http_session.py": None,
    "eval/metrics.py": None,
    "ingest/espn.py": ("RateLimiter", "_max_per_minute", "get", "_cache_file", "athlete_id"),
    "store.py": ("_write_csv", "_to_bool", "read_jsonl", "append_jsonl", "read_state", "write_state"),
    "export/site.py": ("_swap_in", "_listed", "_team_injuries", "_result"),
    "live.py": ("Availability", "name_key", "load_availability"),
    "tracking/locks.py": ("_tip", "locked_bases"),
}


def _normalize(text: str) -> str:
    text = re.sub(r"\b(nba|nfl|mlb)_predictor\b", "SPORT_predictor", text)
    text = re.sub(r"\b(NBA|NFL|MLB)_", "SPORT_", text)
    text = re.sub(r"\b(nba|nfl|mlb)-(forecaster|predictor)\b", r"SPORT-\2", text)
    return "\n".join(line.rstrip() for line in text.strip().splitlines())


def _units(path: Path, names: tuple[str, ...] | None) -> dict[str, str] | None:
    if not path.exists():
        return None
    source = path.read_text(encoding="utf-8")
    if names is None:
        return {"(file)": _normalize(source)}
    tree = ast.parse(source)
    found = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name in names:
            found[node.name] = _normalize(ast.get_source_segment(source, node) or "")
    return found


def main() -> int:
    show_diff = "--diff" in sys.argv
    strict = "--strict" in sys.argv
    repos = {s: ROOT.parent / f"{s}-predictor" / "src" / f"{s}_predictor" for s in SPORTS}
    repos[HERE] = ROOT / "src" / f"{HERE}_predictor"
    others = [s for s in SPORTS if s != HERE and repos[s].exists()]
    if not others:
        print("no sibling repositories found next to this one; nothing to compare")
        return 0
    drift = 0
    print(f"{'unit':52s} " + "  ".join(f"{s:8s}" for s in others))
    for rel, names in SHARED.items():
        mine = _units(repos[HERE] / rel, names) or {}
        theirs = {s: _units(repos[s] / rel, names) for s in others}
        for name in (names or ("(file)",)):
            cells = []
            for s in others:
                other = theirs[s]
                if other is None or name not in other or name not in mine:
                    cells.append("missing")
                elif other[name] == mine[name]:
                    cells.append("same")
                else:
                    cells.append("differs")
                    drift += 1
                    if show_diff:
                        print("\n".join(difflib.unified_diff(other[name].splitlines(), mine[name].splitlines(),
                                                             f"{s}:{rel}:{name}", f"{HERE}:{rel}:{name}", lineterm="")))
            print(f"{rel + ' ' + (name if names else ''):52s} " + "  ".join(f"{c:8s}" for c in cells))
    print(f"\n{drift} difference(s)")
    return 1 if strict and drift else 0


if __name__ == "__main__":
    sys.exit(main())
