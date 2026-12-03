from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.aios_runtime.blackboard import Blackboard
from backend.aios_runtime.llm_providers import BaseLLMProvider
from backend.api.dependencies import AppContainer, build_container
from backend.config import ROOT_DIR, Settings
from backend.schemas.domain import TravelRequest
from backend.schemas.telemetry import SSEEvent


class CreateSessionBody(BaseModel):
    title: str = "新旅行规划"


def create_app(
    *,
    settings: Optional[Settings] = None,
    llm_provider: Optional[BaseLLMProvider] = None,
) -> FastAPI:
    container: AppContainer = build_container(settings=settings, llm_provider=llm_provider)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await container.store.init()
        yield

    app = FastAPI(
        title="Travel Navigator (AIOS) API",
        version="1.0.0",
        description="AIOS Blackboard + Neuro-Symbolic Multi-Agent Travel Planning Engine",
        lifespan=lifespan,
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/v1/health")
    async def health() -> Dict[str, Any]:
        mode = await container.runtime.resolve_runtime_mode()
        return {
            "status": "ok",
            "aios_runtime_mode": mode,
            "llm_provider": container.settings.llm_provider,
            "coordinator_model": container.settings.coordinator_model,
            "specialist_model": container.settings.specialist_model,
            "tools": container.runtime.tool_manager.list_tools(),
            "amap_configured": bool(container.settings.amap_api_key),
            "web_search_enabled": container.settings.enable_web_search,
        }

    @app.get("/api/v1/sessions")
    async def list_sessions(q: str = "") -> Dict[str, Any]:
        sessions = await container.store.list_sessions(query=q)
        return {"sessions": sessions}

    @app.post("/api/v1/sessions")
    async def create_session(body: CreateSessionBody) -> Dict[str, Any]:
        session = await container.store.create_session(title=body.title)
        return {"session": session}

    @app.get("/api/v1/sessions/{session_id}")
    async def get_session(session_id: str) -> Dict[str, Any]:
        session = await container.store.get_session(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found")
        return {"session": session}

    @app.delete("/api/v1/sessions/{session_id}")
    async def delete_session(session_id: str) -> Dict[str, Any]:
        deleted = await container.store.delete_session(session_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Session not found")
        return {"deleted": True, "session_id": session_id}

    @app.post("/api/v1/sessions/{session_id}/plan")
    async def run_plan_sync(session_id: str, request: TravelRequest) -> Dict[str, Any]:
        session = await container.store.get_session(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found")

        prior_bb = (
            Blackboard.from_serializable(
                session["blackboard"],
                access_manager=container.runtime.access_manager,
            )
            if session.get("blackboard")
            else None
        )
        await container.store.append_message(session_id, "user", request.prompt)

        itinerary, telemetry, bb = await container.orchestrator.run(
            request, blackboard=prior_bb
        )
        dest_str = " → ".join(
            seg["city"] for seg in itinerary.solved_plan.city_sequence
        )
        await container.store.save_planning_result(
            session_id,
            title=itinerary.title,
            destination=dest_str,
            blackboard_dict=bb.to_serializable(),
            itinerary_dict=itinerary.model_dump(),
            telemetry_dict=telemetry.model_dump(),
        )
        await container.store.append_message(
            session_id,
            "assistant",
            itinerary.executive_summary,
            metadata={"run_id": telemetry.run_id, "title": itinerary.title},
        )
        return {
            "session_id": session_id,
            "itinerary": itinerary.model_dump(),
            "telemetry": telemetry.model_dump(),
        }

    @app.post("/api/v1/sessions/{session_id}/plan/stream")
    async def run_plan_stream(session_id: str, request: TravelRequest) -> StreamingResponse:
        session = await container.store.get_session(session_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Session not found")

        prior_bb = (
            Blackboard.from_serializable(
                session["blackboard"],
                access_manager=container.runtime.access_manager,
            )
            if session.get("blackboard")
            else None
        )
        await container.store.append_message(session_id, "user", request.prompt)

        queue: asyncio.Queue[Optional[str]] = asyncio.Queue()

        async def _on_event(ev: SSEEvent) -> None:
            payload = json.dumps(ev.model_dump(), ensure_ascii=False)
            await queue.put(f"event: {ev.event}\ndata: {payload}\n\n")

        async def _runner() -> None:
            try:
                itinerary, telemetry, bb = await container.orchestrator.run(
                    request, blackboard=prior_bb, on_event=_on_event
                )
                dest_str = " → ".join(
                    seg["city"] for seg in itinerary.solved_plan.city_sequence
                )
                await container.store.save_planning_result(
                    session_id,
                    title=itinerary.title,
                    destination=dest_str,
                    blackboard_dict=bb.to_serializable(),
                    itinerary_dict=itinerary.model_dump(),
                    telemetry_dict=telemetry.model_dump(),
                )
                await container.store.append_message(
                    session_id,
                    "assistant",
                    itinerary.executive_summary,
                    metadata={"run_id": telemetry.run_id, "title": itinerary.title},
                )
            except Exception as exc:
                err_ev = SSEEvent(event="error", data={"message": str(exc)})
                await queue.put(
                    f"event: error\ndata: {json.dumps(err_ev.model_dump(), ensure_ascii=False)}\n\n"
                )
            finally:
                await queue.put(None)

        task = asyncio.create_task(_runner())

        async def _event_gen() -> AsyncIterator[str]:
            try:
                while True:
                    chunk = await queue.get()
                    if chunk is None:
                        break
                    yield chunk
            finally:
                if not task.done():
                    task.cancel()

        return StreamingResponse(
            _event_gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/v1/benchmark")
    async def run_benchmark(request: TravelRequest) -> Dict[str, Any]:
        result = await container.orchestrator.run_benchmark(request)
        return {"benchmark": result.model_dump()}

    # Serve built frontend bundle on the same port when available
    dist_dir = Path(ROOT_DIR) / "frontend" / "dist"
    if dist_dir.exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str) -> FileResponse:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="API endpoint not found")
            candidate = dist_dir / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
