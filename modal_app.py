"""Modal deployment: one container per parallel world + the web app that hosts the agent.

    modal deploy modal_app.py
"""
import os

import modal

app = modal.App("butterfly-city")

sim_image = modal.Image.debian_slim(python_version="3.12").add_local_python_source("butterfly")
web_image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("fastapi[standard]==0.115.6", "anthropic>=0.40")
    .add_local_python_source("butterfly")
    .add_local_dir("web", "/root/web")
)


@app.function(image=sim_image, cpu=1.0, timeout=300, max_containers=100)
def simulate_world(job: dict) -> dict:
    """Simulate one parallel world: the whole city under one intervention plan and one demand seed."""
    import time

    from butterfly.city import simulate

    t0 = time.time()
    res = simulate(job.get("scenario"), plan=job.get("plan"), seed=job.get("seed", 0),
                   return_frames=job.get("frames", False),
                   with_incident=job.get("with_incident", True))
    if not job.get("frames"):
        res.pop("series", None)
    res["job_id"] = job.get("job_id")
    res["container"] = os.environ.get("MODAL_TASK_ID", "local")
    res["sim_seconds"] = round(time.time() - t0, 3)
    return res


@app.function(image=web_image, timeout=1800, secrets=[modal.Secret.from_name("butterfly-anthropic")],
              min_containers=1)
@modal.concurrent(max_inputs=20)
@modal.asgi_app()
def web():
    from butterfly.server import api

    return api
