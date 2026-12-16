"""Runs batches of parallel worlds, on Modal when available, otherwise in local processes."""
from __future__ import annotations

import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed


def _local_job(job):
    from butterfly.city import simulate

    t0 = time.time()
    res = simulate(job.get("scenario"), plan=job.get("plan"), seed=job.get("seed", 0),
                   return_frames=job.get("frames", False),
                   with_incident=job.get("with_incident", True))
    if not job.get("frames"):
        res.pop("series", None)
    res["job_id"] = job.get("job_id")
    res["container"] = f"local-{os.getpid()}"
    res["sim_seconds"] = round(time.time() - t0, 3)
    return res


class ModalExecutor:
    name = "modal"

    def __init__(self):
        import modal

        self.fn = modal.Function.from_name("butterfly-city", "simulate_world")

    def run(self, jobs):
        yield from self.fn.map(jobs, order_outputs=False)


class LocalExecutor:
    name = "local"

    def run(self, jobs):
        with ProcessPoolExecutor(max_workers=os.cpu_count()) as pool:
            for fut in as_completed([pool.submit(_local_job, j) for j in jobs]):
                yield fut.result()


def get_executor():
    mode = os.environ.get("BUTTERFLY_EXECUTOR", "auto")
    has_modal = (os.environ.get("MODAL_TASK_ID") or os.environ.get("MODAL_TOKEN_ID")
                 or os.path.exists(os.path.expanduser("~/.modal.toml")))
    if mode == "modal" or (mode == "auto" and has_modal):
        return ModalExecutor()
    return LocalExecutor()
