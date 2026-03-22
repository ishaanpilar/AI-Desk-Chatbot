import json
from enum import Enum


class BotState(str, Enum):
    IDLE = "idle"
    WAKING = "waking"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    ERROR = "error"


# ── State / utility ───────────────────────────────────────────────────────────

def state_message(state: BotState) -> str:
    return json.dumps({"type": "state", "state": state.value})


def error_message(msg: str) -> str:
    return json.dumps({"type": "error", "message": msg})


def hello_response(session_id: str, tts_sample_rate: int = 24000) -> str:
    """Server hello: tells device the TTS audio parameters it will use."""
    return json.dumps({
        "type": "hello",
        "session_id": session_id,
        "audio_params": {
            "format": "opus",
            "sample_rate": tts_sample_rate,
            "channels": 1,
            "frame_duration": 60,
        },
    })


# ── TTS messages (server → device) ───────────────────────────────────────────

def tts_start_message() -> str:
    return json.dumps({"type": "tts", "state": "start"})


def tts_stop_message() -> str:
    return json.dumps({"type": "tts", "state": "stop"})


def tts_sentence_start_message(text: str) -> str:
    """Sent just before the Opus frames for `text` begin streaming."""
    return json.dumps({"type": "tts", "state": "sentence_start", "text": text})


# ── STT message (server → device) ────────────────────────────────────────────

def stt_message(text: str) -> str:
    """Send the recognised transcript back to the device for display."""
    return json.dumps({"type": "stt", "text": text})
