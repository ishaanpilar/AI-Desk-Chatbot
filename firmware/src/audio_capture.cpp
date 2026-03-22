#include "audio_capture.h"
#include "config.h"
#include "protocol.h"

#include <driver/i2s.h>
#include <Arduino.h>
#include <opus.h>
#include <math.h>  // sqrtf

// ── I2S init ──────────────────────────────────────────────────────────────────

void audio_capture_init() {
    i2s_config_t cfg = {
        .mode                 = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
        .sample_rate          = SAMPLE_RATE,
        .bits_per_sample      = I2S_BITS_PER_SAMPLE_16BIT,
        .channel_format       = I2S_CHANNEL_FMT_ONLY_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags     = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count        = DMA_BUF_COUNT,
        .dma_buf_len          = DMA_BUF_LEN,
        .use_apll             = false,
        .tx_desc_auto_clear   = false,
        .fixed_mclk           = 0,
    };

    i2s_pin_config_t pins = {
        .bck_io_num   = MIC_SCK_PIN,
        .ws_io_num    = MIC_WS_PIN,
        .data_out_num = I2S_PIN_NO_CHANGE,
        .data_in_num  = MIC_SD_PIN,
    };

    i2s_driver_install(MIC_I2S_PORT, &cfg, 0, NULL);
    i2s_set_pin(MIC_I2S_PORT, &pins);
    i2s_zero_dma_buffer(MIC_I2S_PORT);

    Serial.println("[MIC] I2S capture initialized");
}

// ── Opus encoder ─────────────────────────────────────────────────────────────

static OpusEncoder* s_encoder   = nullptr;
static int16_t      s_acc_buf[OPUS_FRAME_SAMPLES];
static size_t       s_acc_count = 0;
static int32_t      s_last_rms  = 0;  // RMS of most recently completed frame

void audio_capture_opus_init() {
    int err = OPUS_OK;
    s_encoder = opus_encoder_create(SAMPLE_RATE, /*channels=*/1,
                                    OPUS_APPLICATION_VOIP, &err);
    if (err != OPUS_OK || !s_encoder) {
        Serial.printf("[MIC] Opus encoder create failed: %d\n", err);
        return;
    }
    opus_encoder_ctl(s_encoder, OPUS_SET_BITRATE(OPUS_BITRATE));
    opus_encoder_ctl(s_encoder, OPUS_SET_COMPLEXITY(OPUS_COMPLEXITY));
    opus_encoder_ctl(s_encoder, OPUS_SET_SIGNAL(OPUS_SIGNAL_VOICE));

    s_acc_count = 0;
    Serial.printf("[MIC] Opus encoder initialized (%d bps, complexity %d)\n",
                  OPUS_BITRATE, OPUS_COMPLEXITY);
}

// ── Read functions ─────────────────────────────────────────────────────────────

size_t audio_capture_read(int16_t* buffer, size_t samples) {
    size_t bytes_read = 0;
    i2s_read(MIC_I2S_PORT, buffer, samples * sizeof(int16_t), &bytes_read, 0);
    return bytes_read / sizeof(int16_t);
}

size_t audio_capture_read_opus(uint8_t* out_buf, size_t out_max) {
    if (!s_encoder || out_max < (size_t)(OPUS_MAX_PACKET + 1)) return 0;

    // Pull samples from the I2S DMA ring buffer until the 960-sample
    // accumulation buffer is full.
    // static: keeps 1024 bytes off the task stack (prevents stack overflow with opus_encode).
    static int16_t tmp[MIC_CHUNK_SAMPLES];
    while (s_acc_count < (size_t)OPUS_FRAME_SAMPLES) {
        size_t got = audio_capture_read(tmp, MIC_CHUNK_SAMPLES);
        if (got == 0) break;  // DMA buffer empty — come back next call
        size_t to_copy = min((size_t)(OPUS_FRAME_SAMPLES - s_acc_count), got);
        memcpy(s_acc_buf + s_acc_count, tmp, to_copy * sizeof(int16_t));
        s_acc_count += to_copy;
    }

    if (s_acc_count < (size_t)OPUS_FRAME_SAMPLES) return 0;  // still accumulating

    // Compute RMS energy of this frame (used by device-side VAD in main.cpp).
    {
        int64_t sum = 0;
        for (int i = 0; i < OPUS_FRAME_SAMPLES; i++) {
            int32_t s = s_acc_buf[i];
            sum += s * s;
        }
        s_last_rms = (int32_t)sqrtf((float)(sum / OPUS_FRAME_SAMPLES));
    }

    // Encode the full frame.
    // Frame layout: [FRAME_TYPE_OPUS (1 byte)][opus_data (encoded bytes)]
    out_buf[0] = FRAME_TYPE_OPUS;
    opus_int32 encoded = opus_encode(s_encoder,
                                     s_acc_buf, OPUS_FRAME_SAMPLES,
                                     out_buf + 1, (opus_int32)(out_max - 1));
    s_acc_count = 0;  // reset accumulator regardless of result

    if (encoded < 0) {
        Serial.printf("[MIC] opus_encode error: %d\n", (int)encoded);
        return 0;
    }

    return (size_t)(encoded + 1);  // +1 for the type byte
}

// ── VAD helper ────────────────────────────────────────────────────────────────

/**
 * Returns the RMS energy of the most recently completed Opus frame.
 * Call this immediately after audio_capture_read_opus returns > 0.
 * Safe to call from any task (value is written once per frame, read once).
 */
int32_t audio_capture_last_rms() {
    return s_last_rms;
}
