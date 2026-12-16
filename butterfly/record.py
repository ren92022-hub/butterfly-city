"""Record the initial, offline-capable comparison using the actual local planner."""
import gzip
import json
from pathlib import Path

from butterfly.agent import Run
from butterfly.executor import get_executor

QUESTION = "What is the smallest signal change that can clear this traffic jam?"
TRIAL = "What if we give east-west traffic 7s more green at F6?"


def record(engine, question, filename):
    events = []

    def collect(event):
        if event["type"] in ("world", "candidate"):
            return
        events.append(event)
        if event["type"] == "round_done":
            print(f"Round {event['round']}: {len(event['rows'])} plans in {event['seconds']}s", flush=True)

    Run(engine, collect, question).go()
    final = events[-1]
    print(f"{final['worlds']} worlds. {final['headline']}.")
    for key in ("baseline", "metrics", "clean", "holdout"):
        print(key, final[key])
    # Both examples share the very same untreated world.
    if question == TRIAL:
        events = [ev for ev in events if ev["type"] != "baseline"]
    payload = json.dumps(events, separators=(",", ":")).encode()
    path = Path(__file__).resolve().parents[1] / "web" / filename
    path.write_bytes(gzip.compress(payload, mtime=0))


if __name__ == "__main__":
    with get_executor("local") as engine:
        record(engine, QUESTION, "replay.json.gz")
        record(engine, TRIAL, "trial.json.gz")
