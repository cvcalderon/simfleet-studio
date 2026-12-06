from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path
from typing import Any

from fastapi import (
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .configuration import (
    OPTIONS,
    default_config,
    normalize_config,
    predefined_config,
    validate_config,
)
from .desktop import desktop_sessions
from .locations import GeocodingError, LOCATION_CATALOG, geocode_city
from .results import result_files, build_results_workbook, results_workbook_filename, WorkbookUnavailable
from .educational_results import load_results
from .results_archive import build_results_archive, archive_filename, ArchiveUnavailable
from .runner import SimulationManager, TERMINAL_STATES
from .spade_server import SpadeServerController
from .storage import Storage


SOURCE_DIR = Path(__file__).resolve().parent.parent
RESOURCE_DIR = (
    Path(getattr(sys, "_MEIPASS"))
    if getattr(sys, "frozen", False)
    else SOURCE_DIR
)
DEFAULT_DATA_DIR = (
    Path(os.environ.get("LOCALAPPDATA", Path.home()))
    / "SimFleet Studio"
    / "data"
    if getattr(sys, "frozen", False)
    else SOURCE_DIR / "data"
)
DATA_DIR = Path(os.environ.get("SIMFLEET_WEB_DATA", DEFAULT_DATA_DIR))
STATIC_DIR = RESOURCE_DIR / "web"


class ProjectPayload(BaseModel):
    name: str = Field(default="Untitled scenario", max_length=120)
    config: dict[str, Any]


class ValidationPayload(BaseModel):
    config: dict[str, Any]


class RunPayload(BaseModel):
    project_id: str | None = None
    project_name: str | None = Field(default=None, max_length=120)
    scenario_name: str | None = Field(default=None, max_length=120)
    config: dict[str, Any]


def create_app(data_dir: Path | None = None) -> FastAPI:
    storage = Storage(data_dir or DATA_DIR)
    manager = SimulationManager(storage)
    spade_controller = SpadeServerController(storage.root / "spade", SOURCE_DIR)
    app = FastAPI(title="Multi-Agent Simulator", version="0.1.0")
    app.state.storage = storage
    app.state.manager = manager
    app.state.spade_controller = spade_controller

    @app.middleware("http")
    async def prevent_stale_frontend(request: Request, call_next: Any) -> Response:
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "application": "simfleet-studio"}

    @app.post("/api/desktop/heartbeat", status_code=204)
    def desktop_heartbeat(client_id: str = Query(min_length=8, max_length=80)) -> Response:
        desktop_sessions.heartbeat(client_id)
        return Response(status_code=204)

    @app.post("/api/desktop/disconnect", status_code=204)
    def desktop_disconnect(client_id: str = Query(min_length=8, max_length=80)) -> Response:
        desktop_sessions.disconnect(client_id)
        return Response(status_code=204)

    @app.on_event("shutdown")
    def stop_active_simulation() -> None:
        active = manager.active_run()
        if active:
            manager.stop(active["id"])
        spade_controller.stop()

    @app.get("/api/bootstrap")
    def bootstrap() -> dict[str, Any]:
        storage.load_predefined_project("Predefined Valencia scenario", predefined_config())
        projects = storage.list_projects()
        return {
            "default_config": default_config(),
            "predefined_config": predefined_config(),
            "options": OPTIONS,
            "locations": LOCATION_CATALOG,
            "projects": projects,
            "runs": storage.list_runs()[:20],
        }

    @app.get("/api/geocode")
    def geocode(query: str = Query(min_length=2, max_length=160)) -> dict[str, Any]:
        if os.environ.get("SIMFLEET_GEOCODING_DISABLED") == "1":
            return {"found": False, "reason": "service_unavailable"}
        try:
            result = geocode_city(query)
        except GeocodingError:
            return {"found": False, "reason": "service_unavailable"}
        if result is None:
            return {"found": False, "reason": "not_found"}
        return {"found": True, "location": result}

    @app.get("/api/projects")
    def list_projects() -> list[dict[str, Any]]:
        return storage.list_projects()

    @app.post("/api/projects", status_code=201)
    def create_project(payload: ProjectPayload) -> dict[str, Any]:
        if not payload.name.strip():
            raise HTTPException(status_code=422, detail="A scenario name is required.")
        return storage.create_project(payload.name, payload.config)

    @app.post("/api/projects/predefined")
    def get_or_create_predefined_project() -> dict[str, Any]:
        return storage.load_predefined_project("Predefined Valencia scenario", predefined_config())

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str) -> dict[str, Any]:
        try:
            return storage.get_project(project_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Project not found.")

    @app.put("/api/projects/{project_id}")
    def update_project(project_id: str, payload: ProjectPayload) -> dict[str, Any]:
        try:
            if storage.get_project(project_id).get("kind") == "predefined":
                raise HTTPException(status_code=403, detail="The predefined scenario is protected.")
            if not payload.name.strip():
                raise HTTPException(status_code=422, detail="A scenario name is required.")
            return storage.update_project(project_id, payload.name, payload.config)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Project not found.")

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str) -> dict[str, int]:
        try:
            if storage.get_project(project_id).get("kind") == "predefined":
                raise HTTPException(status_code=403, detail="The predefined scenario is protected.")
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Project not found.")
        active = manager.active_run()
        if active and active.get("project_id") == project_id:
            raise HTTPException(
                status_code=409,
                detail="Stop the active run before deleting its scenario.",
            )
        try:
            deleted_runs = storage.delete_project_with_runs(project_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Project not found.")
        return {"deleted_runs": deleted_runs}

    @app.post("/api/validate")
    def validate(payload: ValidationPayload) -> dict[str, Any]:
        errors = validate_config(payload.config)
        return {"valid": not errors, "errors": errors}

    @app.get("/api/spade/status")
    def spade_status() -> dict[str, Any]:
        return spade_controller.status_payload()

    @app.post("/api/spade/start")
    def start_spade_server() -> dict[str, Any]:
        if not spade_controller.start():
            return JSONResponse(
                status_code=500,
                content={
                    "detail": (
                        spade_controller.status_payload().get("last_error")
                        or "SPADE server could not be started."
                    )
                },
            )
        return spade_controller.status_payload()

    @app.post("/api/spade/stop")
    def stop_spade_server() -> dict[str, Any]:
        spade_controller.stop()
        return spade_controller.status_payload()

    @app.post("/api/runs", status_code=201)
    def start_run(payload: RunPayload) -> dict[str, Any]:
        errors = validate_config(payload.config)
        if errors:
            return JSONResponse(
                status_code=422, content={"detail": "Invalid configuration", "errors": errors}
            )
        try:
            return manager.start(
                normalize_config(payload.config),
                payload.project_id,
                project_name=payload.project_name,
                scenario_name=payload.scenario_name,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    @app.get("/api/runs")
    def list_runs() -> list[dict[str, Any]]:
        return storage.list_runs()

    @app.delete("/api/runs")
    def delete_all_runs() -> dict[str, int]:
        active = manager.active_run()
        if active:
            raise HTTPException(
                status_code=409,
                detail="Stop the active run before deleting the run history.",
            )
        return {"deleted": storage.delete_all_runs()}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        try:
            return storage.get_run(run_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Run not found.")

    @app.delete("/api/runs/{run_id}", status_code=204)
    def delete_run(run_id: str) -> Response:
        if manager.is_running(run_id):
            raise HTTPException(
                status_code=409,
                detail="Stop this run before deleting it.",
            )
        try:
            storage.delete_run(run_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Run not found.")
        return Response(status_code=204)

    @app.post("/api/runs/{run_id}/stop")
    def stop_run(run_id: str) -> dict[str, Any]:
        try:
            return manager.stop(run_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Run not found.")

    @app.get("/api/runs/{run_id}/results")
    def get_results(run_id: str) -> dict[str, Any]:
        try:
            directory = storage.run_dir(run_id)
            status = storage.get_run(run_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Run not found.")
        if status.get("id") != run_id:
            raise HTTPException(status_code=409, detail="Run status identity does not match the run directory.")
        return {
            "results": load_results(directory, status.get("status"), require_config=True),
            "files": [
                path.relative_to(directory).as_posix() for path in result_files(directory)
            ],
        }

    @app.get("/api/runs/{run_id}/download")
    def download_results(run_id: str) -> Response:
        try:
            directory = storage.run_dir(run_id)
            storage.get_run(run_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Run not found.")
        try:
            content = build_results_workbook(directory)
        except WorkbookUnavailable as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return Response(content=content, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{results_workbook_filename(directory)}"',
                                 "Cache-Control": "no-store"})

    @app.get("/api/runs/{run_id}/download/zip")
    def download_archive(run_id: str) -> Response:
        try:
            directory = storage.run_dir(run_id)
            storage.get_run(run_id)
        except (FileNotFoundError, ValueError):
            raise HTTPException(status_code=404, detail="Run not found.")
        if manager.is_running(run_id):
            raise HTTPException(status_code=409, detail="Simulation is still running.")
        try:
            content = build_results_archive(directory)
        except ArchiveUnavailable as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return Response(content=content, media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{archive_filename(run_id)}"',
                                 "Cache-Control": "no-store"})

    @app.websocket("/api/runs/{run_id}/logs")
    async def run_logs(websocket: WebSocket, run_id: str) -> None:
        await websocket.accept()
        cursor = 0
        try:
            while True:
                try:
                    status = storage.get_run(run_id)
                    lines, cursor = manager.log_lines(run_id, cursor)
                except (FileNotFoundError, ValueError):
                    await websocket.send_json({"type": "error", "message": "Run not found."})
                    return
                if lines:
                    await websocket.send_json({"type": "logs", "lines": lines})
                await websocket.send_json({"type": "status", "run": status})
                if status["status"] in TERMINAL_STATES:
                    final_lines, cursor = manager.log_lines(run_id, cursor)
                    if final_lines:
                        await websocket.send_json({"type": "logs", "lines": final_lines})
                    return
                await asyncio.sleep(0.35)
        except WebSocketDisconnect:
            return

    if STATIC_DIR.exists():
        app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="web")

    return app


app = create_app()
