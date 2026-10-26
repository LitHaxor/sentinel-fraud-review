from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from apps import configs
from apps.core import model, store
from apps.endpoints.base import router
from apps.endpoints.v1.stream import service as stream


@asynccontextmanager
async def lifespan(app):
    # Fail at startup, naming the missing bucket or table, rather than on the first transaction.
    if configs.MODEL_SOURCE == "s3":
        model.fetch_model_files()
    if configs.MODEL_SOURCE == "dir":
        model.check_model_files()
    store.check_tables()
    store.load()
    stream.resume_clock()
    stream.start_consumer()
    if configs.STREAM_ON_START:
        stream.start()
    yield
    await stream.stop()
    await stream.stop_consumer()


app = FastAPI(title="Fraud review", lifespan=lifespan)
app.include_router(router)
# Mounted last so /api routes win over static files.
app.mount("/", StaticFiles(directory=configs.STATIC_DIR, html=True), name="static")
