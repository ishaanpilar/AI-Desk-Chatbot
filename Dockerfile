FROM python:3.11-slim

WORKDIR /app

# System dependencies for audio processing (pydub needs ffmpeg)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download models at build time so first run is instant
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')"
RUN python -c "import openwakeword; openwakeword.utils.download_models(['hey_jarvis']); openwakeword.Model(wakeword_models=['hey_jarvis'])"

# Pre-download Silero VAD
RUN python -c "import torch; torch.hub.load('snakers4/silero-vad', 'silero_vad', trust_repo=True)"

COPY server/ .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
