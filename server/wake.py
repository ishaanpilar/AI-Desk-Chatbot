import logging

import numpy as np
import openwakeword

from config import config

logger = logging.getLogger(__name__)


class WakeDetector:
    def __init__(self):
        logger.info(f"Loading wake word model: {config.wake_word}")
        # Use onnxruntime backend — tflite-runtime has no Windows/Python 3.11 build
        self.model = openwakeword.Model(
            wakeword_models=[config.wake_word],
            inference_framework="onnx",
        )
        logger.info("Wake word model loaded.")

    def detect(self, pcm_chunk: bytes) -> bool:
        """Feed raw 16kHz 16-bit mono PCM bytes. Returns True if wake word detected."""
        audio_np = np.frombuffer(pcm_chunk, dtype=np.int16).astype(np.float32) / 32768.0
        prediction = self.model.predict(audio_np)

        max_score = max(prediction.values()) if prediction else 0.0

        # Log any non-trivial score so we can tune the threshold
        if max_score > 0.1:
            logger.info(f"Wake score: {max_score:.3f} {prediction}")

        detected = max_score > 0.35
        if detected:
            logger.info(f"Wake word detected! score={max_score:.3f}")
        return detected
