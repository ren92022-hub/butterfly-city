"""Run the same simulation locally, in a temporary Modal app, or on a deployment."""
from __future__ import annotations

import asyncio
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager

import modal

from butterfly.city import simulate

workers = modal.App("butterfly-city")
image = modal.Image.debian_slim(python_version="3.12").add_local_python_source("butterfly")


def _job(job):
    t0 = time.monotonic()
    res = simulate(job.get("scenario"), plan=job.get("plan"), seed=job.get("seed", 0),
                   return_frames=job.get("frames", False),
                   with_incident=job.get("with_incident", True))
    if not job.get("frames"):
        res.pop("series", None)
    res["job_id"] = job.get("job_id")
    res["container"] = os.environ.get("MODAL_TASK_ID", f"local-{os.getpid()}")
    res["sim_seconds"] = round(time.monotonic() - t0, 3)
    return res


@workers.function(image=image, cpu=1, max_containers=32, scaledown_window=10, timeout=60)
def simulate_world(job: dict) -> dict:
    """One intervention and one demand seed. No model credentials on workers."""
    return _job(job)


class ModalExecutor:
    name = "modal"

    def __init__(self, fn, dashboard=None):
        self.fn = fn
        self.dashboard = dashboard

    def run(self, jobs):
        yield from self.fn.map(jobs, order_outputs=False)

    async def observe(self, emit):
        """Poll the function independently of the map iterator, including during cold starts."""
        while True:
            try:
                stats = await self.fn.get_current_stats.aio()
            except Exception:
                # Live telemetry is optional; never fail or retry a paid batch because of it.
                return
            emit({"type": "capacity", "runners": stats.num_total_runners,
                  "running": getattr(stats, "num_running_inputs", None)})
            await asyncio.sleep(1)


class LocalExecutor:
    name = "local"

    def __init__(self, pool):
        self.pool = pool

    def run(self, jobs):
        futures = [self.pool.submit(_job, job) for job in jobs]
        try:
            for fut in as_completed(futures):
                yield fut.result()
        finally:
            for fut in futures:
                fut.cancel()


def default_mode():
    if os.environ.get("MODAL_TASK_ID") or os.environ.get("BUTTERFLY_EXECUTOR") == "modal":
        return "modal"
    return "local"


def modal_configured():
    return bool(os.environ.get("MODAL_TASK_ID")
                or (os.environ.get("MODAL_TOKEN_ID") and os.environ.get("MODAL_TOKEN_SECRET"))
                or os.path.isfile(os.path.expanduser(os.getenv("MODAL_CONFIG_PATH", "~/.modal.toml"))))


@contextmanager
def get_executor(mode="auto"):
    if mode == "auto":
        mode = default_mode()
    if mode == "local":
        with ProcessPoolExecutor(max_workers=min(8, os.cpu_count() or 1)) as pool:
            yield LocalExecutor(pool)
    elif os.environ.get("MODAL_TASK_ID"):
        yield ModalExecutor(modal.Function.from_name("butterfly-city", "simulate_world"))
    else:
        with workers.run():
            yield ModalExecutor(simulate_world, workers.get_dashboard_url())
