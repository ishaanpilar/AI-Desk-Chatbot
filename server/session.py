import asyncio
import logging
from io import BytesIO

from fastapi import WebSocket

from protocol import (
    BotState,
    error_message,
    stt_message,
    state_message,
    tts_sentence_start_message,
    tts_start_message,
    tts_stop_message,
)
from stt import STT, OpusDecoder
from doe_orchestrator import DOEOrchestrator
from tts import TTS
from vad import VoiceActivityDetector
from wake import WakeDetector

logger = logging.getLogger(__name__)

# Shared model instances — loaded once at startup, reused across sessions.
# LLM is intentionally NOT shared: each Session gets its own DOEOrchestrator
# so conversation history is isolated per device/connection.
_wake_detector: WakeDetector | None = None
_vad: VoiceActivityDetector | None = None
_stt: STT | None = None
_tts: TTS | None = None


def init_models():
    """Load all ML models at server startup (not per-session)."""
    global _wake_detector, _vad, _stt, _tts
    logger.info("Loading all models...")
    _wake_detector = WakeDetector()
    _vad = VoiceActivityDetector()
    _stt = STT()
    _tts = TTS()
    logger.info("All models ready.")


class Session:
    def __init__(self, websocket: WebSocket, session_id: str):
        self.websocket = websocket
        self.session_id = session_id
        self.state = BotState.LISTENING   # device starts listening immediately
        self.audio_buffer = BytesIO()
        self._timer_task: asyncio.Task | None = None

        # Per-session instances
        self.llm = DOEOrchestrator(
            send_state_callback=self._update_oled_display,
            timer_callback=self._schedule_timer,
        )
        self._opus_decoder = OpusDecoder()

    # -------------------------------------------------------------------------
    # Message senders
    # -------------------------------------------------------------------------

    async def send_state(self, state: BotState):
        self.state = state
        await self.websocket.send_text(state_message(state))
        logger.info(f"[{self.session_id}] State → {state.value}")

    async def send_json(self, text: str):
        await self.websocket.send_text(text)

    # -------------------------------------------------------------------------
    # Timer support (unchanged)
    # -------------------------------------------------------------------------

    async def _schedule_timer(self, seconds: float) -> None:
        if self._timer_task and not self._timer_task.done():
            self._timer_task.cancel()
            logger.info(f"[{self.session_id}] Previous timer cancelled")
        self._timer_task = asyncio.create_task(self._fire_timer_alert(seconds))
        logger.info(f"[{self.session_id}] Timer scheduled for {seconds:.0f}s")

    async def _fire_timer_alert(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        logger.info(f"[{self.session_id}] Timer fired")
        await self._speak_proactively("Time's up!")

    async def _speak_proactively(self, text: str) -> None:
        """TTS-speak a message to the device outside of the normal listen/stop flow."""
        try:
            # Wait up to 15 s if TTS is already playing; otherwise interrupt.
            for _ in range(30):
                if self.state not in (BotState.THINKING, BotState.SPEAKING):
                    break
                await asyncio.sleep(0.5)
            await self.send_state(BotState.SPEAKING)
            await self.send_json(tts_start_message())
            await self.send_json(tts_sentence_start_message(text))
            async for frame in _tts.synthesize_stream(text):
                await self.websocket.send_bytes(frame)
            await self.send_json(tts_stop_message())
            self.state = BotState.LISTENING  # device will re-listen after tts/stop
        except Exception as e:
            logger.error(f"[{self.session_id}] Proactive speak error: {e}")
            try:
                await self.send_json(tts_stop_message())
            except Exception:
                pass

    # -------------------------------------------------------------------------
    # Display helper (called by DOEOrchestrator tool results)
    # -------------------------------------------------------------------------

    async def _update_oled_display(self, display_value: str):
        import json as _json
        await self.websocket.send_text(
            _json.dumps({"type": "display", "text": display_value})
        )

    # -------------------------------------------------------------------------
    # Incoming message handlers (new listen/start + listen/stop protocol)
    # -------------------------------------------------------------------------

    async def handle_listen_start(self, mode: str = "auto"):
        """Device is ready to listen — reset the audio buffer."""
        if self.state in (BotState.THINKING, BotState.SPEAKING):
            logger.debug(f"[{self.session_id}] Ignoring listen/start during {self.state.value}")
            return
        self.audio_buffer = BytesIO()
        await self.send_state(BotState.LISTENING)
        logger.info(f"[{self.session_id}] Listening ({mode} mode)")

    async def handle_listen_stop(self):
        """Device detected end of utterance — run the STT→LLM→TTS pipeline."""
        if self.state != BotState.LISTENING:
            logger.debug(f"[{self.session_id}] Ignoring listen/stop from state={self.state.value}")
            return
        await self.send_state(BotState.THINKING)
        await self._run_pipeline()

    async def handle_audio_chunk(self, pcm_data: bytes):
        """Buffer incoming Opus audio frames while device is in LISTENING state."""
        # Decode Opus frame to raw PCM.
        if OpusDecoder.is_opus_frame(pcm_data):
            pcm_data = self._opus_decoder.decode_frame(pcm_data[1:])
            if not pcm_data:
                return  # decode error — silently drop

        if self.state == BotState.LISTENING:
            self.audio_buffer.write(pcm_data)

        # Ignore audio during THINKING / SPEAKING to prevent feedback loops.

    # -------------------------------------------------------------------------
    # Pipeline: STT → LLM (streaming) → TTS (concurrent) → WebSocket
    # -------------------------------------------------------------------------

    async def _run_pipeline(self):
        try:
            # 1. Transcribe speech → text
            audio_bytes = self.audio_buffer.getvalue()
            transcript = await _stt.transcribe(audio_bytes)

            if not transcript.strip():
                logger.info(f"[{self.session_id}] Empty transcript — returning to listen")
                await self.send_json(tts_stop_message())  # gives device its re-listen cue
                self.state = BotState.LISTENING
                return

            # 2. Echo back transcript to device (Serial log + future OLED text)
            await self.send_json(stt_message(transcript))

            # 3. Stream sentences from DOE + run TTS concurrently.
            #
            # Architecture:
            #   produce()  — iterates chat_stream(), creates a TTS asyncio.Task for
            #                each sentence, enqueues a (text, Future) in arrival order.
            #   consume()  — awaits each Future in order, sends sentence_start then frames.
            #
            # TTS for sentence N+1 overlaps with playback of sentence N; order is
            # preserved because we consume Futures sequentially.

            audio_queue: asyncio.Queue = asyncio.Queue()
            loop = asyncio.get_running_loop()

            async def _tts_to_future(sentence: str, fut: asyncio.Future) -> None:
                try:
                    frames: list[bytes] = []
                    async for frame in _tts.synthesize_stream(sentence):
                        frames.append(frame)
                    fut.set_result(frames)
                except Exception as exc:
                    fut.set_exception(exc)

            async def produce() -> None:
                async for sentence in self.llm.chat_stream(transcript):
                    fut: asyncio.Future = loop.create_future()
                    await audio_queue.put((sentence, fut))
                    asyncio.create_task(_tts_to_future(sentence, fut))
                await audio_queue.put(None)  # sentinel

            async def consume() -> None:
                first_chunk = True
                while True:
                    item = await audio_queue.get()
                    if item is None:
                        break
                    sentence_text, fut = item
                    frames: list[bytes] = await fut
                    if not frames:
                        continue
                    if first_chunk:
                        await self.send_state(BotState.SPEAKING)
                        await self.send_json(tts_start_message())
                        first_chunk = False
                    # Notify device of upcoming sentence text (OLED / Serial display)
                    await self.send_json(tts_sentence_start_message(sentence_text))
                    for frame in frames:
                        await self.websocket.send_bytes(frame)

                # Signal end of TTS — device will mute mic 200 ms then re-listen.
                await self.send_json(tts_stop_message())
                self.state = BotState.LISTENING

            await asyncio.gather(produce(), consume())

        except Exception as e:
            logger.exception(f"[{self.session_id}] Pipeline error: {e}")
            await self.send_state(BotState.ERROR)
            await self.send_json(error_message(str(e)))
            await asyncio.sleep(2)
            # Always send tts/stop so device can recover and re-listen.
            await self.send_json(tts_stop_message())
            self.state = BotState.LISTENING
