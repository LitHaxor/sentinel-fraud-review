from fastapi import APIRouter

from apps import configs
from apps.core import model
from apps.endpoints.v1.live.routers import router as live_router
from apps.endpoints.v1.stream.routers import router as stream_router
from apps.endpoints.v1.transactions.routers import router as transactions_router

router = APIRouter(prefix="/v1")

router.include_router(transactions_router)
router.include_router(stream_router)
router.include_router(live_router)


@router.get("/health", tags=["health"])
async def health():
    settings = model.settings()
    return {
        "status": "ok",
        "model": settings["name"],
        "threshold": settings["hold_threshold"],
        "store": configs.STORE,
        "stream_source": configs.STREAM_SOURCE,
        "model_source": configs.MODEL_SOURCE,
    }
