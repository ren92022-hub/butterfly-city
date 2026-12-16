"""Capture one adaptive experiment without replacing the submitted recording."""
import argparse
import gzip
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from butterfly.agent import Run
from butterfly.executor import get_executor

QUESTION = "What is the smallest signal change that can clear this traffic jam?"
TRIAL = "What if we give east-west traffic 7s more green at F6?"


def record(mode, question, path):
    events = []

    def collect(event):
        if event["type"] == "candidate":  # Omit only the intermediate map, not its scores.
            return
        events.append(event)
        if event["type"] == "round_done":
            print(f"Round {event['round']}: {len(event['rows'])} plans in {event['seconds']}s", flush=True)

    start = time.monotonic()
    with get_executor(mode) as engine:
        ready = time.monotonic()
        Run(engine, collect, question).go()
        payload = json.dumps(events, separators=(",", ":")).encode()
        with path.open("xb") as handle:
            handle.write(gzip.compress(payload, mtime=0))
    elapsed = time.monotonic() - start
    final = events[-1]
    print(json.dumps({"executor": engine.name, "dashboard": events[0]["dashboard"], "recording": str(path),
                      "startup_seconds": round(ready - start, 3), "total_seconds": round(elapsed, 2),
                      **{key: final[key] for key in ("worlds", "render_calls", "containers", "seconds", "plan",
                                                     "baseline", "metrics", "clean", "holdout")}}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executor", choices=("local", "modal"), default="local", help="Modal uses cloud credits.")
    parser.add_argument("--trial", action="store_true", help="Run the exact +7s trial instead of a search.")
    args = parser.parse_args()
    work = Path(__file__).resolve().parents[1] / ".work"
    work.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    record(args.executor, TRIAL if args.trial else QUESTION, work / f"{args.executor}-{stamp}.json.gz")
