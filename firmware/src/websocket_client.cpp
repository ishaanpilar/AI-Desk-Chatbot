#include "websocket_client.h"
#include "config.h"
#include "protocol.h"

#include <WiFi.h>
#include <WebSocketsClient.h>
#include <ArduinoJson.h>
#include <Arduino.h>
#include <freertos/semphr.h>

static WebSocketsClient  s_ws;
static WSCallbacks        s_cb;
static bool               s_connected    = false;
// UINT32_MAX = never reconnect until first WStype_DISCONNECTED fires.
// Prevents ws_loop() calling s_ws.begin() before the initial connection settles.
static uint32_t           s_reconnect_at = UINT32_MAX;
static uint32_t           s_backoff_ms   = 1000;

// Mutex protecting s_ws (WebSocketsClient is NOT thread-safe).
// audio_stream_task (Core 0) calls ws_send_binary() while loop() (Core 1)
// calls ws_loop() / s_ws.loop() — both paths must hold this mutex.
static SemaphoreHandle_t  s_ws_mutex     = NULL;

// ── Incoming message handler ──────────────────────────────────────────────────
static void on_ws_event(WStype_t type, uint8_t* payload, size_t length) {
    switch (type) {

        case WStype_CONNECTED: {
            s_connected  = true;
            s_backoff_ms = 1000;
            Serial.printf("[WS] Connected to ws://%s:%d%s\n", WS_HOST, WS_PORT, WS_PATH);

            // Send hello handshake — include audio_params so server knows our capture format.
            // on_connected is NOT fired here; it fires when the server replies with its own hello.
            char hello[192];
            snprintf(hello, sizeof(hello),
                "{\"type\":\"hello\",\"version\":1,\"device\":\"mauvi-bot-v1\","
                "\"transport\":\"websocket\","
                "\"audio_params\":{\"format\":\"opus\","
                "\"sample_rate\":%d,\"channels\":%d,\"frame_duration\":60}}",
                SAMPLE_RATE, AUDIO_CHANNELS);
            s_ws.sendTXT(hello);
            break;
        }

        case WStype_DISCONNECTED:
            s_connected = false;
            Serial.println("[WS] Disconnected");
            if (s_cb.on_disconnected) s_cb.on_disconnected();

            // Schedule reconnect with backoff
            s_reconnect_at = millis() + s_backoff_ms;
            s_backoff_ms   = min(s_backoff_ms * 2, (uint32_t)30000);
            break;

        case WStype_TEXT: {
            JsonDocument doc;
            DeserializationError err = deserializeJson(doc, payload, length);
            if (err) {
                Serial.printf("[WS] JSON parse error: %s\n", err.c_str());
                break;
            }

            const char* msg_type = doc["type"];
            if (!msg_type) break;

            if (strcmp(msg_type, MSG_TYPE_STATE) == 0) {
                const char* state = doc["state"];
                if (state && s_cb.on_state) s_cb.on_state(state);

            } else if (strcmp(msg_type, MSG_TYPE_TTS) == 0) {
                // {"type":"tts","state":"start|stop|sentence_start"[,"text":"..."]}
                const char* tts_state = doc["state"];
                if (!tts_state) break;

                if (strcmp(tts_state, TTS_STATE_START) == 0) {
                    if (s_cb.on_audio_start) s_cb.on_audio_start();

                } else if (strcmp(tts_state, TTS_STATE_STOP) == 0) {
                    if (s_cb.on_audio_end) s_cb.on_audio_end();

                } else if (strcmp(tts_state, TTS_STATE_SENTENCE_START) == 0) {
                    const char* text = doc["text"];
                    if (text && s_cb.on_tts_sentence_start) s_cb.on_tts_sentence_start(text);
                }

            } else if (strcmp(msg_type, MSG_TYPE_STT) == 0) {
                const char* text = doc["text"];
                if (text && s_cb.on_stt) s_cb.on_stt(text);

            } else if (strcmp(msg_type, MSG_TYPE_ERROR) == 0) {
                const char* msg = doc["message"];
                if (s_cb.on_error) s_cb.on_error(msg ? msg : "unknown error");

            } else if (strcmp(msg_type, MSG_TYPE_HELLO) == 0) {
                // Server hello: {"type":"hello","session_id":"...","audio_params":{...}}
                // Read back TTS sample rate the server will use.
                int32_t tts_rate = doc["audio_params"]["sample_rate"] | 24000;
                Serial.printf("[WS] Server hello: session=%s, TTS rate=%d Hz\n",
                              doc["session_id"].as<const char*>(), tts_rate);
                // Now the handshake is complete — fire on_connected
                if (s_cb.on_connected) s_cb.on_connected();
            }
            break;
        }

        case WStype_BIN:
            // Raw PCM audio from TTS — feed to playback
            if (s_cb.on_audio_data) s_cb.on_audio_data(payload, length);
            break;

        default:
            break;
    }
}

// ── Init ──────────────────────────────────────────────────────────────────────
void ws_init(const WSCallbacks& callbacks) {
    s_cb = callbacks;

    // Create mutex before any tasks start.
    s_ws_mutex = xSemaphoreCreateMutex();

    // Connect WiFi
    Serial.printf("[WiFi] Connecting to %s", WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    while (WiFi.status() != WL_CONNECTED) {
        delay(500);
        Serial.print(".");
    }
    Serial.printf("\n[WiFi] Connected, IP: %s\n", WiFi.localIP().toString().c_str());

    // Connect WebSocket
    s_ws.begin(WS_HOST, WS_PORT, WS_PATH);
    s_ws.onEvent(on_ws_event);
    s_ws.setReconnectInterval(5000);
    s_ws.enableHeartbeat(15000, 3000, 2);
}

// ── Loop ──────────────────────────────────────────────────────────────────────
void ws_loop() {
    // Hold mutex for the entire s_ws.loop() call so that Core-0 send helpers
    // cannot write to the TCP socket at the same time.
    if (xSemaphoreTake(s_ws_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
        s_ws.loop();
        xSemaphoreGive(s_ws_mutex);
    }

    if (!s_connected && millis() >= s_reconnect_at) {
        Serial.println("[WS] Attempting reconnect...");
        s_reconnect_at = millis() + s_backoff_ms;
        s_backoff_ms   = min(s_backoff_ms * 2, (uint32_t)30000);
        if (xSemaphoreTake(s_ws_mutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            s_ws.begin(WS_HOST, WS_PORT, WS_PATH);
            xSemaphoreGive(s_ws_mutex);
        }
    }
}

// ── Send helpers ─────────────────────────────────────────────────────────────
// All sends use a short mutex timeout so the audio task never stalls;
// a frame is silently dropped if the loop is momentarily holding the mutex.
void ws_send_audio(const int16_t* buffer, size_t samples) {
    if (!s_connected) return;
    if (xSemaphoreTake(s_ws_mutex, pdMS_TO_TICKS(5)) == pdTRUE) {
        s_ws.sendBIN((const uint8_t*)buffer, samples * sizeof(int16_t));
        xSemaphoreGive(s_ws_mutex);
    }
}

void ws_send_binary(const uint8_t* data, size_t len) {
    if (!s_connected) return;
    if (xSemaphoreTake(s_ws_mutex, pdMS_TO_TICKS(5)) == pdTRUE) {
        s_ws.sendBIN(data, len);
        xSemaphoreGive(s_ws_mutex);
    }
}

void ws_send_json(const char* json) {
    if (!s_connected) return;
    if (xSemaphoreTake(s_ws_mutex, pdMS_TO_TICKS(10)) == pdTRUE) {
        s_ws.sendTXT(json);
        xSemaphoreGive(s_ws_mutex);
    }
}

bool ws_is_connected() {
    return s_connected;
}
