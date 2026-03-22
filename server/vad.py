import logging
import time

import numpy as np
import torch

from config import config

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000


class VoiceActivityDetector:
    def __init__(self):
        logger.info("Loading Silero VAD model...")
        self.model, utils = torch.hub.load(
            repo_or_dir="snakers4/silero-vad",
            model="silero_vad",
            force_reload=False,
            trust_repo=True,
        )
        self.model.eval()
        self.threshold = config.vad_threshold
        self.silence_duration = config.silence_duration
        self.silence_start: float | None = None
        logger.info("Silero VAD loaded.")

    def reset(self):
        """Reset silence tracking — call when starting a new listening session."""
        self.silence_start = None

    def is_end_of_speech(self, pcm_chunk: bytes) -> bool:
        """
        Feed raw 16kHz 16-bit mono PCM (any size).
        Silero VAD requires exactly 512 samples per call; this method splits
        the chunk into 512-sample windows and returns True as soon as
        continuous silence has lasted >= silence_duration seconds.
        """
        _VAD_SAMPLES = 512  # required by Silero at 16kHz

        audio_np = np.frombuffer(pcm_chunk, dtype=np.int16).astype(np.float32) / 32768.0

        # Process in 512-sample windows; ignore a trailing partial window.
        for start in range(0, len(audio_np) - _VAD_SAMPLES + 1, _VAD_SAMPLES):
            window = audio_np[start : start + _VAD_SAMPLES]
            tensor = torch.from_numpy(window)

            with torch.no_grad():
                speech_prob = self.model(tensor, SAMPLE_RATE).item()

            if speech_prob < self.threshold:
                if self.silence_start is None:
                    self.silence_start = time.monotonic()
                elif time.monotonic() - self.silence_start >= self.silence_duration:
                    self.silence_start = None
                    logger.debug(f"End of speech detected (silence >= {self.silence_duration}s)")
                    return True
            else:
                self.silence_start = None  # speech detected, reset timer

        return False
