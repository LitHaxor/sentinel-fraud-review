from fastapi import APIRouter

from apps.endpoints.v1.base import router as v1_router

router = APIRouter(prefix="/api")

router.include_router(v1_router)
