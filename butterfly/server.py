"""FastAPI app: serves the UI and streams one agent run as server-sent events."""
from __future__ import annotations

import json
import os
import queue
import threading
import traceback

from fastapi import FastAPI
from fastapi.responses import FileResponse, StreamingResponse

from butterfly.agent import Run
from butterfly.executor import get_executor

WEB_DIR = os.environ.get("BUTTERFLY_WEB_DIR") or (
    "/root/web" if os.path.isdir("/root/web") else os.path.join(os.path.dirname(os.path.dirname(__file__)), "web"))

api = FastAPI(title="Butterfly City")


@api.get("/")
def index():
    return FileResponse(os.path.join(WEB_DIR, "index.html"))


@api.get("/api/run")
def run(question: str = "How do we clear this jam with the smallest possible change?"):
    q: queue.Queue = queue.Queue()

    def work():
        try:
            Run(get_executor(), q.put, question[:500]).go()
        except Exception as exc:
            traceback.print_exc()
            q.put({"type": "error", "text": f"{type(exc).__name__}: {exc}"})
        q.put(None)

    threading.Thread(target=work, daemon=True).start()

    def stream():
        while True:
            try:
                ev = q.get(timeout=10)
            except queue.Empty:
                yield ": keepalive\n\n"
                continue
            if ev is None:
                yield "event: end\ndata: {}\n\n"
                return
            yield f"data: {json.dumps(ev, separators=(',', ':'))}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
