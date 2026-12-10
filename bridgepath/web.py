"""Serve the local BridgePath demo and stream Session events to each tab."""

import asyncio
import json
import logging
import os
import shlex
import sys
from collections.abc import AsyncIterator, Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from time import monotonic
from pathlib import Path
from typing import Annotated, Any
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

from bridgepath.agent import Event, Language, Session
from bridgepath.config import Config
from bridgepath import search as semantic
from bridgepath.llm import check_models, local_ollama

STATIC = Path(__file__).with_name("static")
PLAN_QUERY = Path(__file__).with_name("queries") / "plan.cypher"
CaseId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class Start(BaseModel):
    persistent: bool = True
    case_id: CaseId | None = None


class Message(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    language: Language = "en"


class Confirmation(BaseModel):
    proposal_id: Annotated[str, StringConstraints(max_length=200)]
    confirm: bool
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


@dataclass
class Tab:
    session: Session
    case_id: str
    persistent: bool
    last: float = field(default_factory=monotonic)
    job: asyncio.Task[None] | None = None
    closing: asyncio.Task[bool] | None = None


def sse(events: AsyncIterator[Event], status: int = 200) -> StreamingResponse:
    async def encode() -> AsyncIterator[str]:
        async for event in events:
            yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"

    return StreamingResponse(encode(), status_code=status, media_type="text/event-stream",
                             headers={"Cache-Control": "no-store"})


def create_app(config: Config) -> FastAPI:
    tabs: dict[str, Tab] = {}

    async def retire(session_id: str, tab: Tab, delete: bool = False) -> bool:
        if tab.job:
            await tab.job
        try:
            await asyncio.to_thread(tab.session.delete if delete else tab.session.close)
        except Exception as exc:
            logging.getLogger("bridgepath").warning("closing a case failed: %s",
                                                    type(exc).__name__)
            tab.closing = None
            return False
        tabs.pop(session_id)
        return True

    async def reap() -> None:
        while True:
            await asyncio.sleep(60)
            for sid, tab in list(tabs.items()):
                idle = monotonic() - tab.last > config.session_ttl
                if idle and not tab.closing and not (tab.job and not tab.job.done()):
                    tab.closing = asyncio.create_task(retire(sid, tab))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if not config.model:
            logging.getLogger("bridgepath").warning(
                "Viewer mode. No language model is configured, so chat is off.")
        reaper = asyncio.create_task(reap())
        yield
        reaper.cancel()
        await asyncio.gather(*(tab.closing or retire(sid, tab)
                               for sid, tab in tabs.items()))

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    max_tabs = int(config.env.get("BRIDGEPATH_MAX_SESSIONS") or "20")

    @app.middleware("http")
    async def headers(request: Request, call_next: Callable) -> Any:
        response = await call_next(request)
        response.headers.update({
            "Content-Security-Policy": "default-src 'self'; base-uri 'none'; "
                                       "form-action 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})
        return response
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.exception_handler(HTTPException)
    @app.exception_handler(RequestValidationError)
    async def error(_: Request, exc: HTTPException | RequestValidationError) -> StreamingResponse:
        async def events() -> AsyncIterator[Event]:
            yield {"type": "error", "message_key": exc.detail if isinstance(exc, HTTPException)
                   else "invalidRequest"}

        return sse(events(), exc.status_code if isinstance(exc, HTTPException) else 422)

    def lookup(session_id: str) -> Tab:
        tab = tabs.get(session_id)
        if tab is None or tab.closing:
            raise HTTPException(404, "sessionClosed")
        tab.last = monotonic()
        return tab

    def stream(tab: Tab, operation: Callable[[], Iterable[Event]],
               opening: str | None = None) -> StreamingResponse:
        if tab.job and not tab.job.done():
            raise HTTPException(409, "waitForReply")
        queue: asyncio.Queue[Event | None] = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def run() -> None:
            for event in operation():
                loop.call_soon_threadsafe(queue.put_nowait, event)

        async def work() -> None:
            try:
                await asyncio.to_thread(run)
            except Exception as exc:
                logging.getLogger("bridgepath").warning("request failed: %s", type(exc).__name__)
                if opening and not tab.closing:
                    tabs.pop(opening, None)
                    await asyncio.to_thread(tab.session.close)
                queue.put_nowait({"type": "error",
                                  "message_key": "openFailed" if opening else "stepError"})
            finally:
                queue.put_nowait(None)

        async def events() -> AsyncIterator[Event]:
            while (event := await queue.get()) is not None:
                yield event

        tab.job = asyncio.create_task(work())
        return sse(events())

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    def model_info() -> dict[str, str | bool]:
        return {"provider": config.model.partition(":")[0],
                "embeddings_provider": config.embeddings.partition(":")[0],
                "local": local_ollama(config)}

    def query_info(case_id: str, persistent: bool) -> dict[str, str | None]:
        store = (config.data_dir / case_id).resolve()
        if store.is_relative_to(Path.cwd()):
            store = store.relative_to(Path.cwd())
        cli = (f"relate -d {shlex.quote(str(store))} --read-only=live --param 'case=\"{case_id}\"' --mode json "
               f"query < bridgepath/queries/plan.cypher") if persistent else None
        return {"cypher": PLAN_QUERY.read_text(), "cli": cli}

    @app.get("/api/model")
    async def model() -> dict[str, str | bool]:
        return model_info()

    @app.post("/api/sessions")
    async def start(request: Start) -> StreamingResponse:
        if not config.model and not request.case_id:
            raise HTTPException(403, "viewerMode")
        if len(tabs) >= max_tabs:
            raise HTTPException(429, "tooManyCases")
        case_id, session_id = request.case_id or uuid4().hex, uuid4().hex
        persistent = request.persistent or request.case_id is not None
        if persistent and any(t.persistent and t.case_id == case_id for t in tabs.values()):
            raise HTTPException(409, "caseAlreadyOpen")
        if request.case_id:
            path = config.data_dir / case_id
            if path.is_symlink() or not (path / "manifest.json").is_file():
                raise HTTPException(404, "caseNotFound")
        tab = tabs[session_id] = Tab(Session(config), case_id, persistent)

        def open_case() -> Iterable[Event]:
            tab.session.start(case_id, persistent)
            yield {"type": "graph_update", "graph": tab.session.view(),
                   "session_id": session_id, "case_id": case_id, "persistent": persistent,
                   "catalog_changes": tab.session.catalog_changes,
                   "query": query_info(case_id, persistent)}

        return stream(tab, open_case, opening=session_id)

    @app.post("/api/sessions/{session_id}/messages")
    async def send(session_id: str, request: Message) -> StreamingResponse:
        if not config.model:
            raise HTTPException(403, "viewerMode")
        tab = lookup(session_id)
        return stream(tab, lambda: tab.session.send(request.text, language=request.language))

    @app.post("/api/sessions/{session_id}/confirmation")
    async def confirm(session_id: str, request: Confirmation) -> StreamingResponse:
        if not config.model:
            raise HTTPException(403, "viewerMode")
        tab = lookup(session_id)
        return stream(tab, lambda: tab.session.resume(
            request.proposal_id, request.confirm, request.note))

    @app.delete("/api/sessions/{session_id}")
    @app.post("/api/sessions/{session_id}/close")
    async def end(session_id: str, request: Request) -> StreamingResponse:
        delete = request.method == "DELETE"
        if delete and not config.model:
            raise HTTPException(403, "viewerMode")
        tab = lookup(session_id)
        tab.closing = task = asyncio.create_task(retire(session_id, tab, delete))

        async def events() -> AsyncIterator[Event]:
            if await asyncio.shield(task):
                yield {"type": "closed"}
            else:
                yield {"type": "error", "message_key": "deleteFailed" if delete else "closeFailed"}

        return sse(events())

    return app


def main() -> None:
    logging.basicConfig(level=os.getenv("BRIDGEPATH_LOG_LEVEL", "WARNING"),
                        format="%(levelname)s %(name)s: %(message)s")
    settings = Config.load()
    if settings.model:
        if problems := check_models(settings):
            sys.exit("BridgePath cannot start:\n- " + "\n- ".join(problems))
        print("Preparing catalog search index (first start only) …", flush=True)
        semantic.ensure_index(settings)
    uvicorn.run(create_app(settings), host="127.0.0.1", port=settings.web_port,
                access_log=False)


if __name__ == "__main__":
    main()
