import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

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
app.mount("/", StaticFiles(directory=Path(__file__).parent.parent / "web", html=True))
