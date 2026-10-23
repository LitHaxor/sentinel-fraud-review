from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from apps.core import state

router = APIRouter(tags=["live"])


@router.websocket("/ws")
async def live(websocket: WebSocket):
    await websocket.accept()
    state.clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        state.clients.discard(websocket)
