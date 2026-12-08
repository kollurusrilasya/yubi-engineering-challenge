"""FastAPI entry point.  Local:  PYTHONPATH=src uvicorn api.main:app --reload
Render:  uvicorn api.main:app --host 0.0.0.0 --port $PORT   (with PYTHONPATH=src)"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from api.routes import router
from api.schemas import SimulationRequest
from api.services import engine
from api.services.runs import DEFAULT_ID, RunManager
from api.settings import Settings, get_settings


def create_app(settings: Settings | None = None, executor=None) -> FastAPI:
    s = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.runs = RunManager(executor or engine.execute, s.max_stored_runs)
        if s.autorun_default:  # the default sample evaluation, same as `python -m apms run`
            app.state.runs.submit(SimulationRequest(), run_id=DEFAULT_ID)
        yield

    app = FastAPI(title="APMS API", version="1.0.0",
                  description="REST wrapper over the Autonomous Portfolio Management System (synthetic data).",
                  lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=list(s.cors_origins),
                       allow_origin_regex=s.cors_origin_regex, allow_methods=["GET", "POST"],
                       allow_headers=["Content-Type"])

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"detail": f"internal error: {type(exc).__name__}"})

    app.include_router(router)
    return app


app = create_app()
