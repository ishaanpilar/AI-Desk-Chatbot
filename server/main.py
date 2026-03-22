import json
import logging
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from config import config
from protocol import hello_response
from session import Session, init_models

logging.basicConfig(
    level=config.log_level.upper(),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Serina Server")
sessions: dict[str, Session] = {}


@app.on_event("startup")
async def startup():
    import asyncio
    await asyncio.to_thread(init_models)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    session: Session | None = None

    try:
        # Expect hello handshake within 10 seconds
        hello_raw = await websocket.receive_text()
        hello = json.loads(hello_raw)

        if hello.get("type") != "hello":
            await websocket.close(code=4000, reason="Expected hello message")
            return

        device = hello.get("device", "unknown")
        session_id = str(uuid4())
        session = Session(websocket=websocket, session_id=session_id)
        sessions[session_id] = session

        logger.info(f"Device connected: {device} → session {session_id}")

        # Reply with server hello (includes TTS audio_params: 24 kHz Opus)
        await websocket.send_text(hello_response(session_id))
        # Do NOT send an initial state — the device fires listen/start on its own
        # after receiving the server hello, triggering handle_listen_start().

        # Main receive loop
        while True:
            message = await websocket.receive()

            if message.get("type") == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))

            if "bytes" in message:
                await session.handle_audio_chunk(message["bytes"])
            elif "text" in message:
                data = json.loads(message["text"])
                msg_type = data.get("type")

                if msg_type == "listen":
                    listen_state = data.get("state")
                    if listen_state == "start":
                        await session.handle_listen_start(data.get("mode", "auto"))
                    elif listen_state == "stop":
                        await session.handle_listen_stop()
                    else:
                        logger.warning(f"Unknown listen state: {listen_state}")
                else:
                    logger.warning(f"Unknown message type: {msg_type}")

    except WebSocketDisconnect:
        logger.info(f"Client disconnected: {session.session_id if session else 'unknown'}")
    except Exception as e:
        logger.exception(f"WebSocket error: {e}")
    finally:
        if session and session.session_id in sessions:
            del sessions[session.session_id]


if __name__ == "__main__":
    uvicorn.run(app, host=config.server_host, port=config.server_port, log_level=config.log_level)
