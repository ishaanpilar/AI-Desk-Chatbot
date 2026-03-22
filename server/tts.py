import asyncio
import logging
import subprocess
from typing import AsyncGenerator

import edge_tts

from config import config

logger = logging.getLogger(__name__)

# Opus encoding parameters — downlink TTS at 24 kHz to match firmware config.h
_OPUS_FRAME_SAMPLES = 1440       # 60 ms @ 24 kHz
_OPUS_FRAME_BYTES   = _OPUS_FRAME_SAMPLES * 2   # int16 mono = 2880 bytes
_OPUS_BITRATE       = 32000
_OPUS_MAX_PACKET    = 4000      # max encoded Opus packet size in bytes
_FRAME_TYPE_OPUS    = 0x02

# ffmpeg: decode MP3 bytes -> raw 24kHz/16-bit/mono PCM
_FFMPEG_CMD = [
    "ffmpeg",
    "-hide_banner", "-loglevel", "error",
    "-i", "pipe:0",
    "-f", "s16le",
    "-ar", "24000",
    "-ac", "1",
    "pipe:1",
]


def _mp3_to_pcm(mp3_bytes: bytes) -> bytes:
    """Synchronous: run ffmpeg to decode MP3 -> PCM. Safe to call in thread."""
    result = subprocess.run(_FFMPEG_CMD, input=mp3_bytes, capture_output=True)
    return result.stdout


def _pcm_to_opus_frames(pcm_bytes: bytes) -> list[bytes]:
    """
    Encode raw 24kHz/16-bit/mono PCM to a list of Opus frames.
    Each frame: b'\\x02' + opus_packet  (one WebSocket binary message each).
    The last incomplete 1440-sample block is zero-padded.
    Uses pyogg.opus (raw ctypes bindings to the bundled libopus DLL).
    """
    import ctypes
    from pyogg import opus as _libopus

    _OPUS_APPLICATION_VOIP = 2048
    _OPUS_SET_BITRATE_REQUEST = 4002

    err = ctypes.c_int(0)
    enc = _libopus.opus_encoder_create(24000, 1, _OPUS_APPLICATION_VOIP, ctypes.byref(err))
    if err.value != 0:
        raise RuntimeError(f"opus_encoder_create failed: {err.value}")
    _libopus.opus_encoder_ctl(enc, _OPUS_SET_BITRATE_REQUEST, _OPUS_BITRATE)

    out_buf = (ctypes.c_ubyte * _OPUS_MAX_PACKET)()
    frames: list[bytes] = []
    try:
        for i in range(0, len(pcm_bytes), _OPUS_FRAME_BYTES):
            chunk = pcm_bytes[i : i + _OPUS_FRAME_BYTES]
            if len(chunk) < _OPUS_FRAME_BYTES:
                chunk = chunk + b"\x00" * (_OPUS_FRAME_BYTES - len(chunk))
            pcm_arr = (ctypes.c_int16 * _OPUS_FRAME_SAMPLES).from_buffer_copy(chunk)
            n = _libopus.opus_encode(enc, pcm_arr, _OPUS_FRAME_SAMPLES, out_buf, _OPUS_MAX_PACKET)
            if n < 0:
                logger.warning(f"opus_encode error {n} — skipping frame")
                continue
            frames.append(bytes([_FRAME_TYPE_OPUS]) + bytes(out_buf[:n]))
    finally:
        _libopus.opus_encoder_destroy(enc)
    return frames


class TTS:
    def __init__(self):
        self.voice = config.edge_tts_voice
        logger.info(f"TTS initialized with voice: {self.voice}")

    async def synthesize_stream(self, text: str) -> AsyncGenerator[bytes, None]:
        """
        Convert text to a stream of Opus frames (one per yield).
        Each yielded item is a complete WebSocket binary message:
            byte 0  : 0x02  (FRAME_TYPE_OPUS)
            bytes 1+: Opus-encoded audio
        """
        logger.info(f"TTS synthesizing: '{text}'")

        # 1. Collect all MP3 bytes from Edge-TTS
        mp3_buffer = bytearray()
        communicate = edge_tts.Communicate(text, self.voice)
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                mp3_buffer.extend(chunk["data"])

        if not mp3_buffer:
            logger.warning("TTS: Edge-TTS returned no audio bytes")
            return

        # 2. Decode MP3 -> PCM in a thread (subprocess.run is blocking)
        pcm_bytes = await asyncio.to_thread(_mp3_to_pcm, bytes(mp3_buffer))

        if not pcm_bytes:
            logger.error("TTS: ffmpeg produced no PCM output — is ffmpeg installed?")
            return

        # 3. Encode PCM -> Opus frames in a thread (CPU-bound)
        frames = await asyncio.to_thread(_pcm_to_opus_frames, pcm_bytes)

        pcm_duration = len(pcm_bytes) / (24000 * 2)  # 24kHz, 16-bit mono
        logger.info(
            f"TTS produced {len(frames)} Opus frames "
            f"({pcm_duration:.2f}s, {len(pcm_bytes)} PCM bytes)"
        )

        for frame in frames:
            yield frame
