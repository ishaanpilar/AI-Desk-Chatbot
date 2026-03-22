#include "audio_playback.h"
#include "config.h"
#include "protocol.h"

#include <driver/i2s.h>
#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <opus.h>

// ── Ring buffer ───────────────────────────────────────────────────────────────
static uint8_t          s_ring_buf[PLAY_BUF_SIZE];
static volatile size_t  s_write_pos  = 0;
static volatile size_t  s_read_pos   = 0;
static volatile bool    s_playing    = false;
static volatile bool    s_draining   = false;

static SemaphoreHandle_t s_mutex;

static inline size_t ring_available_to_read() {
    size_t w = s_write_pos;
    size_t r = s_read_pos;
    return (w >= r) ? (w - r) : (PLAY_BUF_SIZE - r + w);
}

static inline size_t ring_available_to_write() {
    return PLAY_BUF_SIZE - ring_available_to_read() - 1;
}

// Block until all bytes in [data, data+len) are written into the ring buffer.
static void ring_write_blocking(const uint8_t* data, size_t len) {
    size_t written = 0;
    while (written < len) {
        xSemaphoreTake(s_mutex, portMAX_DELAY);
        size_t space    = ring_available_to_write();
        size_t to_write = (len - written < space) ? (len - written) : space;
        for (size_t i = 0; i < to_write; i++) {
            s_ring_buf[s_write_pos] = data[written + i];
            s_write_pos = (s_write_pos + 1) % PLAY_BUF_SIZE;
        }
        written += to_write;
        xSemaphoreGive(s_mutex);
        if (to_write == 0) {
            vTaskDelay(pdMS_TO_TICKS(5));  // ring buffer full — wait for drain
        }
    }
}

// ── Opus decoder ─────────────────────────────────────────────────────────────
// Downlink TTS is at 24 kHz; SPK_OPUS_FRAME_SAMPLES = 1440 (60 ms × 24 kHz)
static OpusDecoder* s_decoder    = nullptr;
static int16_t      s_decode_buf[SPK_OPUS_FRAME_SAMPLES];  // 1440 samples = 2880 bytes

void audio_playback_opus_init() {
    int err = OPUS_OK;
    s_decoder = opus_decoder_create(SPK_SAMPLE_RATE, /*channels=*/1, &err);
    if (err != OPUS_OK || !s_decoder) {
        Serial.printf("[SPK] Opus decoder create failed: %d\n", err);
        return;
    }
    Serial.println("[SPK] Opus decoder initialized");
}

// ── I2S init ─────────────────────────────────────────────────────────────────
void audio_playback_init() {
    s_mutex = xSemaphoreCreateMutex();

    i2s_config_t cfg = {
        .mode                 = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX),
        .sample_rate          = SPK_SAMPLE_RATE,  // 24 kHz for TTS downlink
        .bits_per_sample      = I2S_BITS_PER_SAMPLE_16BIT,
        .channel_format       = I2S_CHANNEL_FMT_ONLY_LEFT,
        .communication_format = I2S_COMM_FORMAT_STAND_I2S,
        .intr_alloc_flags     = ESP_INTR_FLAG_LEVEL1,
        .dma_buf_count        = DMA_BUF_COUNT,
        .dma_buf_len          = DMA_BUF_LEN,
        .use_apll             = false,
        .tx_desc_auto_clear   = true,   // output silence on underrun
        .fixed_mclk           = 0,
    };

    i2s_pin_config_t pins = {
        .bck_io_num   = SPK_BCLK_PIN,
        .ws_io_num    = SPK_LRC_PIN,
        .data_out_num = SPK_DIN_PIN,
        .data_in_num  = I2S_PIN_NO_CHANGE,
    };

    i2s_driver_install(SPK_I2S_PORT, &cfg, 0, NULL);
    i2s_set_pin(SPK_I2S_PORT, &pins);
    i2s_zero_dma_buffer(SPK_I2S_PORT);

    Serial.println("[SPK] I2S playback initialized");
}

// ── Control ───────────────────────────────────────────────────────────────────
void audio_playback_start() {
    xSemaphoreTake(s_mutex, portMAX_DELAY);
    s_write_pos = 0;
    s_read_pos  = 0;
    s_playing   = true;
    s_draining  = false;
    xSemaphoreGive(s_mutex);
    Serial.println("[SPK] Playback started");
}

void audio_playback_feed(const uint8_t* data, size_t len) {
    if (!s_playing || len == 0) return;

    if (data[0] == FRAME_TYPE_OPUS) {
        // Opus frame: [0x02][opus_bytes...]
        if (!s_decoder) return;
        int samples = opus_decode(s_decoder,
                                  data + 1,               // Opus payload
                                  (opus_int32)(len - 1),
                                  s_decode_buf,
                                  SPK_OPUS_FRAME_SAMPLES,  // 1440 @ 24 kHz
                                  /*decode_fec=*/0);
        if (samples > 0) {
            ring_write_blocking((const uint8_t*)s_decode_buf,
                                (size_t)samples * sizeof(int16_t));
        } else {
            Serial.printf("[SPK] opus_decode error: %d\n", samples);
        }
    } else {
        // Legacy raw PCM fallback
        ring_write_blocking(data, len);
    }
}

void audio_playback_stop() {
    xSemaphoreTake(s_mutex, portMAX_DELAY);
    s_draining = true;
    xSemaphoreGive(s_mutex);
    Serial.println("[SPK] Drain requested");
}

bool audio_playback_is_active() {
    return s_playing;
}

// ── Drain task (Core 0) ───────────────────────────────────────────────────────
void audio_playback_task(void* param) {
    static uint8_t out_buf[DMA_BUF_LEN];

    while (true) {
        xSemaphoreTake(s_mutex, portMAX_DELAY);
        size_t avail    = ring_available_to_read();
        bool   draining = s_draining;
        xSemaphoreGive(s_mutex);

        if (avail == 0) {
            if (draining && s_playing) {
                xSemaphoreTake(s_mutex, portMAX_DELAY);
                s_playing  = false;
                s_draining = false;
                xSemaphoreGive(s_mutex);
                i2s_zero_dma_buffer(SPK_I2S_PORT);
                Serial.println("[SPK] Playback finished");
            }
            vTaskDelay(pdMS_TO_TICKS(5));
            continue;
        }

        size_t to_read = (avail < (size_t)DMA_BUF_LEN) ? avail : (size_t)DMA_BUF_LEN;
        xSemaphoreTake(s_mutex, portMAX_DELAY);
        for (size_t i = 0; i < to_read; i++) {
            out_buf[i]  = s_ring_buf[s_read_pos];
            s_read_pos  = (s_read_pos + 1) % PLAY_BUF_SIZE;
        }
        xSemaphoreGive(s_mutex);

        size_t bytes_written = 0;
        i2s_write(SPK_I2S_PORT, out_buf, to_read, &bytes_written, portMAX_DELAY);
    }
}
