"""Optional persistent Modal deployment of the web app and simulation function.

    modal deploy modal_app.py
"""
import os
from pathlib import Path

import modal

from butterfly import executor

app = modal.App("butterfly-city").include(executor.workers)

web_image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install("fastapi>=0.115,<1", "anthropic>=0.40")
    .add_local_python_source("butterfly")
    .add_local_dir(Path(__file__).parent / "web", "/root/web")
)
secret = os.getenv("BUTTERFLY_CLAUDE_SECRET")


@app.function(image=web_image, timeout=1800, max_containers=1,
              secrets=[modal.Secret.from_name(secret)] if secret else [])
@modal.concurrent(max_inputs=10)
@modal.asgi_app()
def web():
    from butterfly.server import api

    return api
