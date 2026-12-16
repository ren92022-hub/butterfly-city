"""FastAPI app: serves the UI and streams one agent run as server-sent events."""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictInt

from butterfly.agent import Run
from butterfly.city import DEFAULT_SCENARIO, build_network
from butterfly.executor import default_mode, get_executor, modal_configured
from butterfly.search import Request

WEB_DIR = os.environ.get("BUTTERFLY_WEB_DIR") or (
    "/root/web" if os.path.isdir("/root/web") else os.path.join(os.path.dirname(os.path.dirname(__file__)), "web"))

api = FastAPI(title="Butterfly City")
active = threading.Lock()


@api.get("/api/config")
def config():
    return {"executor": default_mode(), "modal": modal_configured(),
            "hosted": bool(os.getenv("MODAL_TASK_ID")), "claude": bool(os.getenv("ANTHROPIC_API_KEY"))}


class Experiment(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    executor: Literal["auto", "local", "modal"] = "auto"
    planner: Literal["auto", "adaptive", "claude"] = "auto"
    incident_node: tuple[StrictInt, StrictInt] | None = None
    clear_after_minutes: StrictInt | None = Field(default=None, ge=1)

    def scenario(self):
        sc = DEFAULT_SCENARIO
        inc = dict(sc["incident"])
        if self.incident_node is not None:
            row, col = self.incident_node
            if not (0 <= row < sc["n"] and 0 < col < sc["n"]):
                raise ValueError("Select a junction with an eastbound approach (B1 to L12).")
            inc["node"] = [row, col]
        if self.clear_after_minutes is not None:
            inc["end"] = inc["start"] + self.clear_after_minutes * 60
            if inc["end"] > sc["duration"]:
                raise ValueError("The incident must end within the simulation.")
        return {**sc, "incident": inc}


@api.post("/api/run")
async def run(experiment: Experiment):
    question = experiment.question.strip()
    if not question:
        raise HTTPException(422, "Ask a traffic question first.")
    try:
        scenario = experiment.scenario()
        n = scenario["n"]
        request = Request.parse(question, n)
        if request.exact:
            _, _, signals = build_network(scenario)
            row, col = request.node
            if not request.accepts(request.trial_action(), signals[row * n + col]):
                raise ValueError("Choose a smaller change. Both directions need at least 8 seconds of green.")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    executor, planner = experiment.executor, experiment.planner
    if executor == "auto" or os.getenv("MODAL_TASK_ID"):
        executor = default_mode()
    if executor == "modal" and not modal_configured():
        raise HTTPException(409, "Sign in with the Modal CLI, then restart the server.")
    use_llm = not request.exact and (planner == "claude" or (planner == "auto" and bool(os.getenv("ANTHROPIC_API_KEY"))))
    if use_llm and not os.getenv("ANTHROPIC_API_KEY"):
        raise HTTPException(409, "Set ANTHROPIC_API_KEY or select the adaptive planner.")
    if not active.acquire(blocking=False):
        raise HTTPException(409, "An experiment is already running. Please try again shortly.")
    loop = asyncio.get_running_loop()
    q = asyncio.Queue()
    cancelled = threading.Event()
    final = None

    def emit(event):
        nonlocal final
        if cancelled.is_set():
            raise InterruptedError
        if event["type"] == "final":
            # Publish only after shutdown, so total wall time includes teardown.
            final = event
        else:
            loop.call_soon_threadsafe(q.put_nowait, event)

    def work():
        try:
            start = time.monotonic()
            with get_executor(executor) as engine:
                startup = time.monotonic() - start
                observer = asyncio.run_coroutine_threadsafe(engine.observe(emit), loop) if executor == "modal" else None
                try:
                    Run(engine, emit, question, scenario=scenario, use_llm=use_llm, request=request).go()
                finally:
                    if observer:
                        observer.cancel()
            if final is not None:
                final.update(startup_seconds=round(startup, 3), total_seconds=round(time.monotonic() - start, 3))
                loop.call_soon_threadsafe(q.put_nowait, final)
        except InterruptedError:
            pass
        except ValueError as exc:
            loop.call_soon_threadsafe(q.put_nowait, {"type": "error", "text": str(exc)})
        except Exception as exc:
            message = f"{type(exc).__name__}: check the {executor} executor and planner settings."
            loop.call_soon_threadsafe(q.put_nowait, {"type": "error", "text": message})
        finally:
            active.release()
            loop.call_soon_threadsafe(q.put_nowait, None)

    threading.Thread(target=work, daemon=True).start()

    async def stream():
        # Keep the wait cancellable: a disconnected browser must not start
        # another search round or leave its remaining local jobs queued.
        try:
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=5)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if ev is None:
                    yield "event: end\ndata: {}\n\n"
                    return
                yield f"data: {json.dumps(ev, separators=(',', ':'))}\n\n"
        finally:
            cancelled.set()

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@api.get("/api/run", include_in_schema=False)
async def local_preview(question: str = "How do we clear this jam with the smallest possible change?"):
    # Retain the original local SSE demo URL. Cloud/API spending requires POST.
    if os.getenv("MODAL_TASK_ID"):
        raise HTTPException(405, "Use POST for a cloud run.")
    return await run(Experiment(question=question[:500] or "Find the cheapest change", executor="local", planner="adaptive"))


api.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
