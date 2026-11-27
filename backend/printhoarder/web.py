"""Serve the built browser app on the same origin as the API."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import PROJECT_ROOT
from .main import create_app


def create_web_app() -> FastAPI:
    app = create_app()
    # Mount the UI after registering API routes so they retain priority.
    app.mount("/", StaticFiles(directory=PROJECT_ROOT / "frontend" / "dist", html=True), name="web")
    return app
