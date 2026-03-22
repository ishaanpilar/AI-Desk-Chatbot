# Desktop AI Bot — Complete Build Plan

## Project: "Mauvi Bot" — Physical AI Agent Desktop Companion

**Hardware:** Mini ESP32-S3-N16R8 (dual INMP441 mics, MAX98357A amp, 0.96" SSD1306 OLED)  
**Goal:** A polished working prototype — speak to it, it responds with voice + animated face expressions  
**Framework:** Arduino (PlatformIO) for firmware, Python (FastAPI) for server, Docker for packaging


---

## 1. Project Structure

```
desktop-bot/
│
├── firmware/                          ← PlatformIO project (ESP32-S3)
│   ├── platformio.ini                 ← Board config, libs, build flags
│   ├── include/
│   │   └── config.h                   ← WiFi creds, server URL, pin definitions
│   ├── src/
│   │   ├── main.cpp                   ← Setup + loop, top-level orchestration
│   │   ├── audio_capture.h / .cpp     ← I2S mic input, PCM ring buffer
│   │   ├── audio_playback.h / .cpp    ← I2S speaker output, double buffering
│   │   ├── display.h / .cpp           ← OLED driver + IrisOLED face state machine
│   │   ├── websocket_client.h / .cpp  ← WiFi connect + WS client + message router
│   │   └── protocol.h                 ← Shared message type definitions
│   └── lib/
│       └── Irisoled/                  ← Vendored from github.com/orji123/Irisoled
│           ├── Irisoled.h
│           ├── Irisoled.cpp
│           └── IrisoledAnimation.h
│
├── server/
│   ├── main.py                        ← FastAPI app, WebSocket endpoint, startup
│   ├── config.py                      ← Settings from .env (pydantic-settings)
│   ├── protocol.py                    ← Message type enums + JSON schemas
│   ├── session.py                     ← Per-device session state machine
│   ├── wake.py                        ← OpenWakeWord detector wrapper
│   ├── vad.py                         ← Silero-VAD for end-of-speech detection
│   ├── stt.py                         ← faster-whisper wrapper
│   ├── llm.py                         ← Anthropic Claude API wrapper
│   ├── tts.py                         ← Edge-TTS → PCM converter
│   ├── requirements.txt               ← Pinned Python dependencies
│   └── .env.example                   ← Template for API keys + config
│
├── Dockerfile                         ← Python server container
├── docker-compose.yml                 ← One-command launch
└── README.md                          ← Setup instructions + wiring diagram
```


---

## 2. Hardware — Pin Mapping

Based on the Mini ESP32-S3-N16R8 board (Xiaozhi "Breadboard Mini" variant).
These are the standard Xiaozhi pinouts confirmed from multiple sources:

| Component        | Signal  | GPIO  | Notes                          |
|-----------------|---------|-------|--------------------------------|
| **INMP441 Mic** | WS      | GPIO4 | Word Select / LRCK             |
|                 | SCK     | GPIO5 | Bit Clock                      |
|                 | SD      | GPIO6 | Serial Data (mic output)       |
| **MAX98357A**   | DIN     | GPIO7 | Serial Data In                 |
|                 | BCLK    | GPIO15| Bit Clock                      |
|                 | LRC     | GPIO16| Left/Right Clock               |
| **SSD1306 OLED**| SDA     | GPIO1 | I2C Data                       |
|                 | SCL     | GPIO2 | I2C Clock                      |
| **Boot Button** | —       | GPIO0 | Can be used as manual trigger   |

**IMPORTANT:** These pins must be verified against YOUR specific board's silkscreen.
If they differ, only `config.h` needs updating — all code references config.h constants.

**I2S Configuration:**
- Mic: 16kHz sample rate, 16-bit depth, mono, I2S standard mode
- Speaker: 16kHz sample rate, 16-bit depth, mono, I2S standard mode
- Both use DMA with double buffering


---

## 3. WebSocket Protocol Specification

A deliberately simple binary+JSON protocol. No OPUS encoding (unlike Xiaozhi) — 
we use raw PCM to keep the ESP32 firmware minimal. The server handles all heavy lifting.

### 3.1 Connection Flow

```
ESP32 boots → connects WiFi → connects ws://<server_ip>:8000/ws
ESP32 sends:  {"type": "hello", "device": "mauvi-bot-v1", "sample_rate": 16000, "channels": 1, "bits": 16}
Server sends: {"type": "hello", "status": "ok", "session_id": "abc123"}
ESP32 begins streaming audio immediately (always-on for wake word detection)
```

### 3.2 ESP32 → Server Messages

| Frame Type | Content                          | When                        |
|-----------|----------------------------------|-----------------------------|
| Binary    | Raw PCM audio (16kHz, 16-bit, mono, 512 samples = 1024 bytes per chunk) | Continuously, ~31 chunks/sec |
| Text/JSON | `{"type": "hello", ...}`         | On WebSocket connect         |
| Text/JSON | `{"type": "button", "action": "press"}` | When BOOT button pressed (manual trigger fallback) |

**Audio streaming rate:** 512 samples × 2 bytes × 31.25 chunks/sec = ~32 KB/s.
On a local WiFi network this is negligible.

### 3.3 Server → ESP32 Messages

| Frame Type | Content                          | When                         |
|-----------|----------------------------------|------------------------------|
| Text/JSON | `{"type": "state", "state": "<state>"}` | On every state transition    |
| Text/JSON | `{"type": "audio_start"}`        | Before first TTS audio chunk |
| Binary    | Raw PCM audio (16kHz, 16-bit, mono) chunks | During TTS playback       |
| Text/JSON | `{"type": "audio_end"}`          | After last TTS audio chunk   |
| Text/JSON | `{"type": "error", "message": "..."}` | On any pipeline error      |

### 3.4 State Values

| State       | OLED Face         | Description                              |
|------------|-------------------|------------------------------------------|
| `idle`     | normal + periodic blink | Waiting, always listening for wake word |
| `waking`   | excited           | Wake word detected, brief acknowledgment  |
| `listening`| focused           | Capturing user speech after wake          |
| `thinking` | blink animation   | Processing: STT → LLM → TTS             |
| `speaking` | happy             | Playing back TTS audio                   |
| `error`    | alert             | Something went wrong, auto-returns to idle|

### 3.5 Why raw PCM instead of OPUS?

Xiaozhi uses OPUS encoding on-device to reduce bandwidth. We skip this because:
1. On local WiFi, 32 KB/s is nothing — no bandwidth pressure
2. OPUS encoding/decoding adds complexity to ESP32 firmware
3. Raw PCM means zero audio processing on ESP32 — simpler code, easier debugging
4. Students can understand PCM immediately; OPUS is a black box
5. If we need to add OPUS later for remote use, it's an isolated change


---

## 4. Firmware — Detailed File Specs

### 4.1 `platformio.ini`

```ini
[env:esp32s3]
platform = espressif32
board = esp32-s3-devkitc-1
framework = arduino
monitor_speed = 115200
board_build.mcu = esp32s3
board_build.f_cpu = 240000000L
board_build.flash_size = 16MB
board_build.psram = enabled

lib_deps =
    adafruit/Adafruit GFX Library
    adafruit/Adafruit SSD1306
    links2004/WebSockets @ ^2.4.1
    bblanchon/ArduinoJson @ ^7.0.0

build_flags =
    -DBOARD_HAS_PSRAM
    -DARDUINO_USB_CDC_ON_BOOT=1
```

### 4.2 `config.h` — All hardware + network config in one place

```
- WiFi SSID + password
- Server WebSocket URL (ws://192.168.x.x:8000/ws)
- All GPIO pin definitions (mic, speaker, OLED, button)
- I2S port numbers (I2S_NUM_0 for mic, I2S_NUM_1 for speaker)
- Audio buffer sizes (512 samples per chunk, 2 DMA buffers of 4096 bytes)
- OLED I2C address (0x3C) and dimensions (128x64)
```

### 4.3 `audio_capture.h / .cpp`

**Responsibility:** Initialize I2S input, capture mic audio into a ring buffer, 
provide chunks for WebSocket streaming.

**Key functions:**
- `audio_capture_init()` — Configure I2S port 0 as input with DMA
- `audio_capture_read(int16_t* buffer, size_t samples)` — Non-blocking read from DMA
- Runs on Core 0 via a FreeRTOS task (separate from display on Core 1)

**DMA config:**
- 2 DMA buffers × 1024 bytes each
- I2S reads fill buffers automatically via DMA
- We read from the DMA buffer every ~32ms (512 samples at 16kHz)

### 4.4 `audio_playback.h / .cpp`

**Responsibility:** Receive PCM chunks from WebSocket, buffer them, play via I2S speaker.

**Key functions:**
- `audio_playback_init()` — Configure I2S port 1 as output with DMA
- `audio_playback_start()` — Called when server sends "audio_start"
- `audio_playback_feed(uint8_t* data, size_t len)` — Feed PCM chunks into play buffer
- `audio_playback_stop()` — Called when server sends "audio_end"
- `audio_playback_is_playing()` — Check if still playing (for state transitions)

**Buffering strategy:**
- Circular buffer of 16KB (can hold ~0.5 seconds of audio at 16kHz/16bit)
- Double-buffer approach: one half fills from WebSocket, other half drains to I2S DMA
- If buffer underruns (network lag), output silence instead of glitching
- Runs as a FreeRTOS task on Core 0

### 4.5 `display.h / .cpp`

**Responsibility:** Manage OLED display, map bot states to IrisOLED face expressions, 
run non-blocking animations.

**Key functions:**
- `display_init()` — Init I2C, init SSD1306, show boot logo
- `display_set_state(BotState state)` — Map state enum → IrisOLED expression
- `display_update()` — Called every loop iteration, advances animation frames
- Uses `IrisoledAnimation` for non-blocking blink cycles

**State → Face mapping:**
| State     | Primary Expression    | Animation                    |
|----------|----------------------|-------------------------------|
| idle     | `Irisoled::normal`   | Random blink every 3-8 seconds (normal → blink → normal) |
| waking   | `Irisoled::excited`  | Hold for 500ms               |
| listening| `Irisoled::focused`  | Static, slight look variations|
| thinking | `Irisoled::blink_up` | Cycle: blink_up → blink_down → blink_up (300ms each) |
| speaking | `Irisoled::happy`    | Alternate happy/normal at ~200ms for "talking" effect |
| error    | `Irisoled::alert`    | Hold 2 seconds, then → idle  |

**Runs on Core 1** — Display updates never compete with audio I2S on Core 0.

### 4.6 `websocket_client.h / .cpp`

**Responsibility:** WiFi connection, WebSocket client, message routing.

**Key functions:**
- `ws_init()` — Connect WiFi, then connect WebSocket to server
- `ws_loop()` — Called every loop(), handles WS events
- `ws_send_audio(int16_t* buffer, size_t samples)` — Send binary PCM frame
- `ws_send_json(const char* json)` — Send text frame
- `ws_on_message(callback)` — Register handler for incoming messages

**Reconnection logic:**
- If WiFi drops: auto-reconnect with exponential backoff (1s, 2s, 4s, max 30s)
- If WebSocket drops: reconnect and re-send hello message
- During disconnection: OLED shows `Irisoled::sad`, audio capture pauses

**Message routing (incoming):**
- Text frame → parse JSON → check "type" field:
  - "state" → call `display_set_state()`
  - "audio_start" → call `audio_playback_start()`
  - "audio_end" → call `audio_playback_stop()`
  - "error" → call `display_set_state(ERROR)`, log message
- Binary frame → feed to `audio_playback_feed()`

### 4.7 `main.cpp` — The orchestrator

```
setup():
  1. Serial.begin(115200)
  2. display_init()           → show boot logo on OLED
  3. audio_capture_init()     → configure I2S mic
  4. audio_playback_init()    → configure I2S speaker
  5. ws_init()                → connect WiFi + WebSocket
  6. Create FreeRTOS tasks:
     - audio_stream_task (Core 0): reads mic → sends via WS
     - audio_play_task (Core 0): drains play buffer → I2S out
     - display_task (Core 1): runs display_update() at 30fps

loop():
  1. ws_loop()                → process WebSocket events
  2. Check BOOT button        → send manual trigger if pressed
  3. yield / vTaskDelay(1)
```


---

## 5. Server — Detailed File Specs

### 5.1 `requirements.txt`

```
fastapi==0.115.0
uvicorn[standard]==0.30.0
websockets==12.0
faster-whisper==1.0.3
openwakeword==0.6.0
anthropic==0.39.0
edge-tts==6.1.12
numpy==1.26.4
soundfile==0.12.1
pydub==0.25.1
python-dotenv==1.0.1
pydantic-settings==2.5.2
torch==2.4.0            # for silero-vad (CPU only)
torchaudio==2.4.0       # for silero-vad
```

**Total Docker image size estimate:** ~2.5 GB (mostly torch + faster-whisper model)

### 5.2 `.env.example`

```env
# Required
ANTHROPIC_API_KEY=sk-ant-...

# Optional overrides
WHISPER_MODEL=base           # tiny, base, small, medium, large-v3
WHISPER_DEVICE=cpu           # cpu or cuda
WAKE_WORD=hey_jarvis         # openwakeword model name
EDGE_TTS_VOICE=en-US-AriaNeural   # Edge TTS voice
VAD_THRESHOLD=0.5            # Silero VAD confidence threshold
SILENCE_DURATION=1.5         # Seconds of silence to end listening
SERVER_HOST=0.0.0.0
SERVER_PORT=8000
LOG_LEVEL=info

# Claude config
CLAUDE_MODEL=claude-sonnet-4-20250514
CLAUDE_SYSTEM_PROMPT=You are a friendly desktop AI assistant named Mauvi Bot. Keep responses short and conversational — 1-3 sentences max. You're speaking out loud, so be natural.
CLAUDE_MAX_TOKENS=150
```

### 5.3 `config.py`

Pydantic-settings class that reads from `.env`.
All other modules import from config — no scattered env reads.

### 5.4 `protocol.py`

Shared message type definitions + JSON constructors:
- `StateMessage(state: str)` → `{"type": "state", "state": "idle"}`
- `AudioStartMessage()` → `{"type": "audio_start"}`
- `AudioEndMessage()` → `{"type": "audio_end"}`
- `ErrorMessage(msg: str)` → `{"type": "error", "message": "..."}`
- `BotState` enum: IDLE, WAKING, LISTENING, THINKING, SPEAKING, ERROR

### 5.5 `session.py` — The core state machine

**This is the heart of the server.** One Session object per connected ESP32 device.

```
class Session:
    state: BotState = IDLE
    audio_buffer: BytesIO         # accumulates PCM while listening
    wake_detector: WakeDetector
    vad: VoiceActivityDetector
    websocket: WebSocket
    
    async def handle_audio_chunk(self, pcm_data: bytes):
        """Called for every binary frame from ESP32"""
        
        if self.state == IDLE:
            # Feed to wake word detector
            if self.wake_detector.detect(pcm_data):
                self.state = WAKING
                await self.send_state("waking")
                await asyncio.sleep(0.5)   # brief pause for face animation
                self.state = LISTENING
                await self.send_state("listening")
                self.audio_buffer.reset()
                
        elif self.state == LISTENING:
            # Accumulate audio + check VAD for end-of-speech
            self.audio_buffer.write(pcm_data)
            if self.vad.is_silence(pcm_data, duration=SILENCE_DURATION):
                self.state = THINKING
                await self.send_state("thinking")
                await self.process_pipeline()
                
    async def process_pipeline(self):
        """STT → LLM → TTS → stream back"""
        try:
            # 1. Transcribe
            audio_bytes = self.audio_buffer.getvalue()
            transcript = await stt.transcribe(audio_bytes)
            
            if not transcript.strip():
                # No speech detected, back to idle
                self.state = IDLE
                await self.send_state("idle")
                return
            
            # 2. Think (Claude)
            response_text = await llm.chat(transcript)
            
            # 3. Speak (Edge-TTS → PCM → stream)
            self.state = SPEAKING
            await self.send_state("speaking")
            await self.send_json(AudioStartMessage())
            
            async for pcm_chunk in tts.synthesize_stream(response_text):
                await self.websocket.send_bytes(pcm_chunk)
                
            await self.send_json(AudioEndMessage())
            
            # 4. Done
            self.state = IDLE
            await self.send_state("idle")
            
        except Exception as e:
            self.state = ERROR
            await self.send_state("error")
            await self.send_json(ErrorMessage(str(e)))
            await asyncio.sleep(2)
            self.state = IDLE
            await self.send_state("idle")
```

### 5.6 `wake.py` — OpenWakeWord wrapper

```
class WakeDetector:
    def __init__(self, model_name: str = "hey_jarvis"):
        self.model = openwakeword.Model(wakeword_models=[model_name])
        
    def detect(self, pcm_chunk: bytes) -> bool:
        """Feed 16kHz 16-bit PCM, returns True if wake word detected"""
        audio_np = np.frombuffer(pcm_chunk, dtype=np.int16).astype(np.float32) / 32768.0
        prediction = self.model.predict(audio_np)
        return any(score > 0.5 for score in prediction.values())
```

**Available wake word models (built-in):**
- `hey_jarvis` ← recommended default
- `alexa`
- `hey_mycroft`
- `timer` / `weather` (command words)

Custom wake words can be trained with OpenWakeWord's tools — good course expansion topic.

### 5.7 `vad.py` — Silero VAD for end-of-speech

```
class VoiceActivityDetector:
    def __init__(self, threshold=0.5, silence_duration=1.5, sample_rate=16000):
        self.model = load silero VAD model (torch.hub)
        self.threshold = threshold
        self.silence_start = None
        self.silence_duration = silence_duration
        
    def is_silence(self, pcm_chunk: bytes) -> bool:
        """Returns True when silence has lasted >= silence_duration seconds"""
        audio_tensor = convert pcm_chunk to torch tensor
        speech_prob = self.model(audio_tensor, sample_rate)
        
        if speech_prob < self.threshold:
            if self.silence_start is None:
                self.silence_start = time.time()
            elif time.time() - self.silence_start >= self.silence_duration:
                self.silence_start = None
                return True
        else:
            self.silence_start = None  # reset on speech
            
        return False
```

### 5.8 `stt.py` — faster-whisper wrapper

```
class STT:
    def __init__(self, model_size="base", device="cpu"):
        self.model = WhisperModel(model_size, device=device, compute_type="int8")
        
    async def transcribe(self, pcm_bytes: bytes) -> str:
        """Convert raw PCM bytes to text"""
        # Convert bytes → numpy float32 array
        audio_np = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        
        # Run in thread pool (faster-whisper is synchronous)
        segments, info = await asyncio.to_thread(
            self.model.transcribe, audio_np, language="en"
        )
        
        return " ".join(segment.text for segment in segments).strip()
```

**Model sizes and tradeoffs:**
| Model  | Size  | Speed (CPU) | Quality | Recommendation       |
|--------|-------|-------------|---------|---------------------|
| tiny   | 39MB  | ~100ms      | Fair    | Fast but misses words|
| base   | 74MB  | ~300ms      | Good    | ← Default           |
| small  | 244MB | ~800ms      | Great   | If you have the RAM  |

### 5.9 `llm.py` — Claude API wrapper

```
class LLM:
    def __init__(self):
        self.client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY from env
        self.system_prompt = config.CLAUDE_SYSTEM_PROMPT
        self.conversation_history = []  # for multi-turn (later)
        
    async def chat(self, user_text: str) -> str:
        """Send user text to Claude, get response"""
        response = await asyncio.to_thread(
            self.client.messages.create,
            model=config.CLAUDE_MODEL,
            max_tokens=config.CLAUDE_MAX_TOKENS,
            system=self.system_prompt,
            messages=[{"role": "user", "content": user_text}]
        )
        return response.content[0].text
```

**System prompt is critical for voice UX:**
- Must instruct Claude to keep responses SHORT (1-3 sentences)
- Must be conversational, not essay-like
- Must avoid markdown, lists, code blocks (these don't make sense as speech)
- Configurable via .env so users can customize personality

### 5.10 `tts.py` — Edge-TTS → PCM stream

```
class TTS:
    def __init__(self, voice="en-US-AriaNeural"):
        self.voice = voice
        
    async def synthesize_stream(self, text: str) -> AsyncGenerator[bytes, None]:
        """Convert text to streaming PCM chunks (16kHz, 16-bit, mono)"""
        
        communicate = edge_tts.Communicate(text, self.voice)
        
        mp3_buffer = BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                mp3_buffer.write(chunk["data"])
        
        # Decode full MP3 → PCM
        mp3_buffer.seek(0)
        audio = AudioSegment.from_mp3(mp3_buffer)
        audio = audio.set_frame_rate(16000).set_channels(1).set_sample_width(2)
        pcm_data = audio.raw_data
        
        # Stream in 1024-byte chunks (matching ESP32's expected chunk size)
        for i in range(0, len(pcm_data), 1024):
            yield pcm_data[i:i+1024]
```

**Voice options worth trying:**
- `en-US-AriaNeural` — female, natural, friendly (default)
- `en-US-GuyNeural` — male, clear
- `en-IN-NeerjaNeural` — Indian English female
- `en-IN-PrabhatNeural` — Indian English male

### 5.11 `main.py` — FastAPI WebSocket server

```
app = FastAPI()
sessions: dict[str, Session] = {}

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    session = None
    
    try:
        # Wait for hello message
        hello_raw = await asyncio.wait_for(websocket.receive_text(), timeout=10)
        hello = json.loads(hello_raw)
        
        if hello.get("type") != "hello":
            await websocket.close(code=4000, reason="Expected hello")
            return
            
        # Create session
        session_id = str(uuid4())
        session = Session(websocket=websocket, session_id=session_id)
        sessions[session_id] = session
        
        # Send hello response
        await websocket.send_text(json.dumps({
            "type": "hello", "status": "ok", "session_id": session_id
        }))
        await session.send_state("idle")
        
        # Main message loop
        while True:
            message = await websocket.receive()
            
            if "bytes" in message:
                # Binary frame = PCM audio
                await session.handle_audio_chunk(message["bytes"])
            elif "text" in message:
                # Text frame = JSON command
                data = json.loads(message["text"])
                if data.get("type") == "button":
                    await session.handle_button(data.get("action"))
                    
    except WebSocketDisconnect:
        pass
    finally:
        if session and session.session_id in sessions:
            del sessions[session.session_id]


if __name__ == "__main__":
    uvicorn.run(app, host=config.SERVER_HOST, port=config.SERVER_PORT)
```


---

## 6. Docker Packaging

### 6.1 `Dockerfile`

```dockerfile
FROM python:3.11-slim

WORKDIR /app

# System deps for audio processing
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY server/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download models on build (not on first run)
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu')"
RUN python -c "import openwakeword; openwakeword.Model(wakeword_models=['hey_jarvis'])"

COPY server/ .

EXPOSE 8000

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### 6.2 `docker-compose.yml`

```yaml
version: "3.8"
services:
  bot-server:
    build: .
    ports:
      - "8000:8000"
    env_file:
      - server/.env
    restart: unless-stopped
    volumes:
      - whisper-cache:/root/.cache
    
volumes:
  whisper-cache:
```

### 6.3 Usage

```bash
# 1. Copy .env.example to .env, add your ANTHROPIC_API_KEY
cp server/.env.example server/.env
nano server/.env

# 2. Build and run
docker-compose up --build

# 3. Note the server IP (your PC's local IP, not localhost)
# 4. Update firmware config.h with the server IP
# 5. Flash firmware to ESP32 via PlatformIO
```


---

## 7. Build Milestones (in order)

### Milestone 1: Silent round-trip (2-3 hours)
- [ ] Firmware: WiFi connect + WebSocket connect + send hello
- [ ] Server: Accept WebSocket + respond hello + log incoming audio chunks
- [ ] Verify: ESP32 connects, server receives binary audio frames
- [ ] NO audio playback, NO AI, NO display — just the transport layer

### Milestone 2: Display faces (1-2 hours)
- [ ] Firmware: Init OLED + vendor IrisOLED library
- [ ] Firmware: State machine that maps server state messages → face expressions
- [ ] Server: Send test state changes on a timer (idle → listening → thinking → idle)
- [ ] Verify: OLED cycles through faces based on server commands

### Milestone 3: Full audio pipeline (3-4 hours)
- [ ] Server: Wire up OpenWakeWord → VAD → faster-whisper → Claude → Edge-TTS
- [ ] Server: Stream PCM audio back to ESP32 via WebSocket binary frames
- [ ] Firmware: Receive binary frames → buffer → play via I2S speaker
- [ ] Verify: Say "hey jarvis" → speak → hear Claude's response from speaker

### Milestone 4: Polish + Docker (1-2 hours)
- [ ] Tune VAD silence threshold (avoid cutting off too early)
- [ ] Add reconnection logic in firmware
- [ ] Add error handling in server pipeline
- [ ] Build Docker image, test docker-compose up
- [ ] Write README with setup instructions

### Total estimated time: 7-11 hours for a working prototype


---

## 8. Future Expansions (not in MVP)

These are all additive — none require changing the core architecture:

| Feature                | Effort   | Where          | Notes                              |
|-----------------------|----------|----------------|------------------------------------|
| Servo motor (nodding) | Easy     | Firmware + server | Add servo GPIO, new command type `{"type":"servo","angle":30}` |
| WS2812 RGB LED strip  | Easy     | Firmware + server | NeoPixel lib, new command type `{"type":"led","r":255,"g":0,"b":0}` |
| Conversation memory   | Easy     | Server (llm.py)| Keep messages list in Session, send to Claude as context |
| Custom wake word      | Medium   | Server         | Train OpenWakeWord model with personal recordings |
| On-device wake word   | Medium   | Firmware       | ESP-SR library, stops constant streaming |
| Tool calling / MCP    | Medium   | Server         | Add function calling to Claude, route tool results to firmware |
| OTA firmware updates  | Medium   | Firmware       | ESP32 OTA partition, server serves firmware binary |
| ElevenLabs TTS        | Easy     | Server (tts.py)| Add alternative TTS backend, switch via .env |
| Multi-language        | Easy     | Server config  | Change Whisper language + TTS voice in .env |
| Web dashboard         | Medium   | Server         | FastAPI serves a simple HTML page showing session status, logs |


---

## 9. Key Technical Risks + Mitigations

| Risk                                    | Mitigation                                      |
|----------------------------------------|------------------------------------------------|
| Pin mapping wrong for your specific board | Verify against silkscreen before flashing. Only config.h needs changing. |
| Audio feedback loop (speaker → mic)     | Server ignores audio during SPEAKING state. Can add echo cancellation later. |
| WiFi latency spikes cause audio gaps    | 16KB play buffer holds 0.5s of audio. Server sends ahead. |
| Wake word false positives              | Tune confidence threshold in .env. "hey_jarvis" is well-trained. |
| faster-whisper slow on CPU             | Use "base" model (not "small"). Typical: 300ms for 3s of speech. |
| Docker image too large                 | Use python:3.11-slim, pre-download models in build step. |
| ESP32 runs out of RAM                  | PSRAM is enabled (8MB). Audio buffers allocated in PSRAM. |


---

## 10. Open Questions for You

1. **Wake word phrase** — "hey jarvis" is the best pre-trained option in OpenWakeWord. 
   Do you want this, or do you want to train a custom one like "hey mauvi"?

2. **TTS voice** — en-US-AriaNeural is the default. Do you want Indian English 
   (en-IN-NeerjaNeural) or something else?

3. **Bot personality** — The Claude system prompt shapes the entire experience. 
   What personality do you want? Friendly assistant? Sarcastic buddy? Professional?

4. **Board pin verification** — Can you check the silkscreen on your actual board 
   and confirm the pin mapping in Section 2 matches?
