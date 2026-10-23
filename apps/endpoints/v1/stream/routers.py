from fastapi import APIRouter

from apps.endpoints.v1.stream import service

router = APIRouter(prefix="/stream", tags=["stream"])


@router.get("")
async def stream_status():
    return service.status


@router.post("/start")
async def start_stream():
    return service.start()


@router.post("/stop")
async def stop_stream():
    return await service.stop()
