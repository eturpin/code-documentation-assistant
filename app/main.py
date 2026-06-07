import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from .config import settings
from .db import init_db
from .routes import chats, pages, repos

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


app.include_router(pages.router)  # "/" and "/chat/..." — before the static mount
web_dir = Path(__file__).parent.parent / "web"
app.mount("/", StaticFiles(directory=web_dir))
