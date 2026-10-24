from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from apps import configs
from apps.endpoints.base import router
from apps.core import store
from apps.endpoints.v1.stream import service as stream


@asynccontextmanager
async def lifespan(app):
    # Fail at startup, with the table's name, rather than on the first transaction.
    store.check_tables()
    store.load()
    if configs.STREAM_ON_START:
        stream.start()
    yield
    await stream.stop()


app = FastAPI(title="Fraud review", lifespan=lifespan)
app.include_router(router)
# Mounted last so /api routes win over static files.
app.mount("/", StaticFiles(directory=configs.STATIC_DIR, html=True), name="static")
