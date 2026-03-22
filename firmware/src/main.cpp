#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "config.h"
#include "protocol.h"
#include "audio_capture.h"
#include "audio_playback.h"
#include "display.h"
#include "websocket_client.h"

// ── Current bot state (read from both cores; written from Core 1 WS callbacks) ─
static volatile BotState  s_state            = STATE_DISCONNECTED;

// ── Continuous-listen control (written Core 1 loop/callbacks, read Core 0 task)─
// s_listening_active: audio task streams audio and runs VAD only when true.
// s_start_listen_pending: set inside a callback (mutex held), processed in loop()
//   after the mutex is released to avoid deadlock.
static volatile bool      s_listening_active    = false;
static volatile bool      s_start_listen_pending = false;

// ── Echo suppression ──────────────────────────────────────────────────────────
// After TTS ends, mute the mic for MIC_MUTE_AFTER_TTS_MS to absorb speaker echo.
static volatile uint32_t  s_mic_mute_until = 0;

// ── VAD counters (written/read only from Core 0 audio task) ──────────────────
static volatile int32_t   s_vad_silence_cnt = 0;
static volatile int32_t   s_vad_speech_cnt  = 0;

// ── Button debounce ───────────────────────────────────────────────────────────
static uint32_t s_btn_last_ms = 0;

// ── State string → enum ───────────────────────────────────────────────────────
static BotState parse_state(const char* s) {
    if (strcmp(s, STATE_STR_IDLE)      == 0) return STATE_IDLE;
    if (strcmp(s, STATE_STR_WAKING)    == 0) return STATE_WAKING;
    if (strcmp(s, STATE_STR_LISTENING) == 0) return STATE_LISTENING;
    if (strcmp(s, STATE_STR_THINKING)  == 0) return STATE_THINKING;
    if (strcmp(s, STATE_STR_SPEAKING)  == 0) return STATE_SPEAKING;
    if (strcmp(s, STATE_STR_ERROR)     == 0) return STATE_ERROR;
    return STATE_IDLE;
}

// ── FreeRTOS Tasks ────────────────────────────────────────────────────────────

// Task: stream mic audio to server + run device-side energy VAD (Core 0)
static void audio_stream_task(void* param) {
    static uint8_t opus_frame[OPUS_MAX_PACKET + 1];
    for (;;) {
        if (s_state == STATE_LISTENING && s_listening_active) {

            // Echo suppression: mic is muted for MIC_MUTE_AFTER_TTS_MS after TTS ends.
            if ((uint32_t)millis() < s_mic_mute_until) {
                vTaskDelay(pdMS_TO_TICKS(10));
                continue;
            }

            size_t frame_len = audio_capture_read_opus(opus_frame, sizeof(opus_frame));
            if (frame_len > 0) {
                ws_send_binary(opus_frame, frame_len);

                // Device-side VAD: track speech/silence to know when utterance ends.
                // ws_send_json is safe from Core 0 — it takes the WS mutex with timeout.
                int32_t rms = audio_capture_last_rms();
                if (rms >= VAD_ENERGY_THRESHOLD) {
                    s_vad_speech_cnt++;
                    s_vad_silence_cnt = 0;
                } else {
                    // Only count silence after the user has actually spoken something.
                    if (s_vad_speech_cnt >= VAD_MIN_SPEECH_FRAMES) {
                        s_vad_silence_cnt++;
                        if (s_vad_silence_cnt >= VAD_SILENCE_FRAMES) {
                            // End of utterance: stop sending audio and notify server.
                            s_listening_active = false;
                            ws_send_json("{\"type\":\"listen\",\"state\":\"stop\"}");
                            Serial.printf("[VAD] Silence detected (speech=%ld), sending stop\n",
                                          (long)s_vad_speech_cnt);
                        }
                    }
                }
            }
        }
        vTaskDelay(pdMS_TO_TICKS(1));
    }
}

// Task: drain ring buffer to I2S speaker (Core 0)
static void audio_play_task(void* param) {
    audio_playback_task(param);  // runs its own infinite loop
}

// Task: update OLED at 30fps (Core 1)
static void display_task(void* param) {
    for (;;) {
        display_set_state(s_state);
        display_update();
        vTaskDelay(pdMS_TO_TICKS(33));
    }
}

// ── WebSocket Callbacks ───────────────────────────────────────────────────────
// NOTE: all callbacks fire from within s_ws.loop() which holds s_ws_mutex.
//       Never call ws_send_* directly here — use the s_start_listen_pending flag
//       and process it in loop() after the mutex has been released.
static WSCallbacks build_callbacks() {
    WSCallbacks cb;

    // Server hello received → handshake complete → start listening immediately
    cb.on_connected = []() {
        s_state = STATE_LISTENING;
        s_start_listen_pending = true;  // processed in loop(), sends listen/start
        Serial.println("[MAIN] Handshake complete — starting continuous listen");
    };

    cb.on_disconnected = []() {
        s_state = STATE_DISCONNECTED;
        s_listening_active = false;
        s_start_listen_pending = false;
        Serial.println("[MAIN] Disconnected");
    };

    // State messages update the OLED (THINKING, SPEAKING, etc.)
    // Don't override LISTENING/SPEAKING states managed by audio flow.
    cb.on_state = [](const char* state) {
        BotState new_state = parse_state(state);
        // Let the audio callbacks manage SPEAKING; accept everything else.
        if (new_state != STATE_SPEAKING) {
            s_state = new_state;
        }
        Serial.printf("[MAIN] State: %s\n", state);
    };

    // tts/start → prepare ring buffer
    cb.on_audio_start = []() {
        s_state = STATE_SPEAKING;
        audio_playback_start();
        Serial.println("[MAIN] TTS start");
    };

    // tts/stop → drain speaker then re-listen after echo mute window
    cb.on_audio_end = []() {
        audio_playback_stop();
        s_state = STATE_LISTENING;
        s_mic_mute_until = (uint32_t)millis() + MIC_MUTE_AFTER_TTS_MS;
        s_start_listen_pending = true;  // processed in loop()
        Serial.println("[MAIN] TTS stop — will re-listen after echo mute");
    };

    cb.on_audio_data = [](const uint8_t* data, size_t len) {
        audio_playback_feed(data, len);
    };

    // tts/sentence_start — log the sentence (shown in Serial monitor)
    cb.on_tts_sentence_start = [](const char* text) {
        Serial.printf("[MAIN] Sentence: %s\n", text);
    };

    // stt — server sends back what it heard (for diagnostics / future OLED text)
    cb.on_stt = [](const char* text) {
        Serial.printf("[MAIN] Heard: %s\n", text);
    };

    cb.on_error = [](const char* msg) {
        Serial.printf("[MAIN] Error: %s\n", msg);
    };

    return cb;
}

// ── Setup ─────────────────────────────────────────────────────────────────────
void setup() {
    Serial.begin(115200);
    delay(500);
    Serial.println("\n\n=== Serina booting ===");

    display_init();
    audio_capture_init();
    audio_capture_opus_init();
    audio_playback_init();
    audio_playback_opus_init();

    pinMode(BOOT_BTN_PIN, INPUT_PULLUP);

    WSCallbacks cb = build_callbacks();
    ws_init(cb);

    // Core 0: audio streaming + playback
    // 16384-byte stacks: SILK encoder pitch analysis can use up to 12KB of stack
    // at higher complexity levels; 16KB gives safe headroom.
    xTaskCreatePinnedToCore(audio_stream_task, "mic_stream", 16384, NULL, 2, NULL, 0);
    xTaskCreatePinnedToCore(audio_play_task,   "spk_drain",  16384, NULL, 2, NULL, 0);

    // Core 1: display (I2C Wire is not thread-safe across cores, so isolate here)
    xTaskCreatePinnedToCore(display_task, "oled_update", 4096, NULL, 1, NULL, 1);

    Serial.println("[MAIN] All tasks started");
}

// ── Loop (runs on Core 1 by default in Arduino ESP32) ────────────────────────
void loop() {
    ws_loop();

    // Process deferred listen/start.
    // IMPORTANT: ws_send_json must NOT be called inside a WS callback because
    // ws_loop holds s_ws_mutex during callbacks.  We set the flag inside the
    // callback and send here, after the mutex has been released.
    if (s_start_listen_pending && ws_is_connected()) {
        s_start_listen_pending = false;
        s_vad_silence_cnt = 0;
        s_vad_speech_cnt  = 0;
        s_listening_active = true;
        ws_send_json("{\"type\":\"listen\",\"state\":\"start\",\"mode\":\"auto\"}");
        Serial.println("[MAIN] listen/start sent");
    }

    // BOOT button: manual re-trigger (debug / interrupt current state)
    if (digitalRead(BOOT_BTN_PIN) == LOW) {
        uint32_t now = millis();
        if (now - s_btn_last_ms > 500) {
            s_btn_last_ms = now;
            // Force back into listening regardless of current state
            s_state = STATE_LISTENING;
            s_vad_silence_cnt  = 0;
            s_vad_speech_cnt   = 0;
            s_listening_active = true;
            s_mic_mute_until   = 0;
            ws_send_json("{\"type\":\"listen\",\"state\":\"start\",\"mode\":\"auto\"}");
            Serial.println("[MAIN] Button: forced listen/start");
        }
    }

    vTaskDelay(pdMS_TO_TICKS(1));
}
