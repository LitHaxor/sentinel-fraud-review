from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from apps import configs
from apps.endpoints.base import router
from apps.endpoints.v1.stream import service as stream


@asynccontextmanager
async def lifespan(app):
    if configs.STREAM_ON_START:
        stream.start()
    yield
    await stream.stop()


app = FastAPI(title="Fraud review", lifespan=lifespan)
app.include_router(router)
# Mounted last so /api routes win over static files.
app.mount("/", StaticFiles(directory=configs.STATIC_DIR, html=True), name="static")
