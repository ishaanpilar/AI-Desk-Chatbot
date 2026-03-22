#pragma once

// Bot states — must match server's BotState enum values exactly
typedef enum {
    STATE_IDLE = 0,
    STATE_WAKING,
    STATE_LISTENING,
    STATE_THINKING,
    STATE_SPEAKING,
    STATE_ERROR,
    STATE_DISCONNECTED,
} BotState;

// ── JSON message types ─────────────────────────────────────────────────────────
// Server → device
#define MSG_TYPE_STATE        "state"
#define MSG_TYPE_ERROR        "error"
#define MSG_TYPE_HELLO        "hello"
#define MSG_TYPE_TTS          "tts"     // {"type":"tts","state":"start|stop|sentence_start"}
#define MSG_TYPE_STT          "stt"     // {"type":"stt","text":"..."}
#define MSG_TYPE_DISPLAY      "display" // {"type":"display","text":"..."}

// Device → server
#define MSG_TYPE_LISTEN       "listen"  // {"type":"listen","state":"start|stop","mode":"auto"}

// ── TTS sub-states (server → device) ──────────────────────────────────────────
#define TTS_STATE_START           "start"
#define TTS_STATE_STOP            "stop"
#define TTS_STATE_SENTENCE_START  "sentence_start"

// ── Listen sub-states (device → server) ───────────────────────────────────────
#define LISTEN_STATE_START  "start"
#define LISTEN_STATE_STOP   "stop"
#define LISTEN_MODE_AUTO    "auto"

// ── Bot-state string values (match server BotState enum) ──────────────────────
#define STATE_STR_IDLE        "idle"
#define STATE_STR_WAKING      "waking"
#define STATE_STR_LISTENING   "listening"
#define STATE_STR_THINKING    "thinking"
#define STATE_STR_SPEAKING    "speaking"
#define STATE_STR_ERROR       "error"

// ── Binary frame format ────────────────────────────────────────────────────────
// First byte of every binary WebSocket message.
#define FRAME_TYPE_OPUS  0x02
