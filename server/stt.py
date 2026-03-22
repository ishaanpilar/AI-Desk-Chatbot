import asyncio
import logging

import numpy as np
from faster_whisper import WhisperModel

from config import config

logger = logging.getLogger(__name__)

# Frame type byte used for Opus-encoded audio (must match firmware protocol.h)
_FRAME_TYPE_OPUS = 0x02
_OPUS_FRAME_SAMPLES = 960           # 60 ms @ 16 kHz
_OPUS_SAMPLE_RATE   = 16000


class OpusDecoder:
    """
    Per-session Opus decoder for inbound WebSocket audio frames.

    Each binary WebSocket message from the firmware is one complete Opus frame:
        [0x02][opus_payload_bytes...]

    Uses pyogg.opus (raw ctypes bindings to the bundled libopus DLL).
    Instances are NOT thread-safe — create one per session.
    """

    _OPUS_APPLICATION_VOIP = 2048
    _OPUS_OK = 0

    def __init__(self):
        import ctypes
        from pyogg import opus as _libopus
        self._ct = ctypes
        self._lib = _libopus

        err = ctypes.c_int(0)
        self._dec = _libopus.opus_decoder_create(
            _OPUS_SAMPLE_RATE, 1, ctypes.byref(err)
        )
        if err.value != 0:
            raise RuntimeError(f"opus_decoder_create failed: {err.value}")

    def __del__(self):
        if hasattr(self, "_dec") and self._dec:
            self._lib.opus_decoder_destroy(self._dec)

    def decode_frame(self, opus_data: bytes) -> bytes:
        """
        Decode one Opus packet → raw 16 kHz/16-bit/mono PCM bytes.
        Returns b"" on error (frame silently dropped).
        """
        try:
            n = len(opus_data)
            in_buf = (self._ct.c_ubyte * n)(*opus_data)
            out_buf = (self._ct.c_int16 * _OPUS_FRAME_SAMPLES)()
            samples = self._lib.opus_decode(
                self._dec, in_buf, n, out_buf, _OPUS_FRAME_SAMPLES, 0
            )
            if samples < 0:
                raise RuntimeError(f"opus_decode error {samples}")
            return bytes(out_buf)[:samples * 2]
        except Exception as exc:
            logger.warning(f"Opus decode error: {exc}")
            return b""

    @staticmethod
    def is_opus_frame(data: bytes) -> bool:
        return bool(data) and data[0] == _FRAME_TYPE_OPUS


class STT:
    def __init__(self):
        logger.info(f"Loading Whisper model: {config.whisper_model} on {config.whisper_device}")
        self.model = WhisperModel(
            config.whisper_model,
            device=config.whisper_device,
            compute_type="int8",
        )
        logger.info("Whisper model loaded.")

    async def transcribe(self, pcm_bytes: bytes) -> str:
        """
        Convert raw 16kHz 16-bit mono PCM bytes to text.
        Runs faster-whisper in a thread pool so it doesn't block the event loop.
        The caller (session.py) is responsible for Opus decoding BEFORE this call
        so that pcm_bytes is always raw PCM by the time it reaches here.
        """
        if not pcm_bytes:
            return ""

        audio_np = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0

        segments, info = await asyncio.to_thread(
            self.model.transcribe,
            audio_np,
            language="en",
            beam_size=5,
        )

        transcript = " ".join(segment.text for segment in segments).strip()
        logger.info(
            f"Transcribed: '{transcript}' "
            f"(detected lang: {info.language}, prob: {info.language_probability:.2f})"
        )
        return transcript
