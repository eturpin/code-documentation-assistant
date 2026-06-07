import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import init_db
from .routes import chats, repos

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Code Docs Assistant", lifespan=lifespan)
app.include_router(repos.router)
app.include_router(chats.router)


if settings.dev:

    @app.middleware("http")
    async def no_cache_static(request, call_next):
        response = await call_next(request)
        if not request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"  # always refetch edited modules in dev
        return response


web_dir = Path(__file__).parent.parent / "web"


@app.get("/chat/{repo_id}")
@app.get("/chat/{repo_id}/{chat_id}")
async def chat_page(repo_id: int, chat_id: int | None = None):
    return FileResponse(web_dir / "chat.html")


app.mount("/", StaticFiles(directory=web_dir, html=True))
