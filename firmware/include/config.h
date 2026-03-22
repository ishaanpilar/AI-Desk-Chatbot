#pragma once

// ============================================================
// WiFi Configuration
// ============================================================
#define WIFI_SSID       "Opportunity MER-1"
#define WIFI_PASSWORD   "spykids1815"

// ============================================================
// Server WebSocket URL
// Replace with your PC's local IP address (not localhost)
// Find it with: ipconfig (Windows) or ip addr (Linux)
// ============================================================
#define WS_HOST         "192.168.0.111"
#define WS_PORT         8000
#define WS_PATH         "/ws"

// ============================================================
// I2S Microphone (INMP441)
// ============================================================
#define MIC_WS_PIN      4   // Word Select (LRCK)
#define MIC_SCK_PIN     5   // Bit Clock
#define MIC_SD_PIN      6   // Serial Data
#define MIC_I2S_PORT    I2S_NUM_0

// ============================================================
// I2S Speaker (MAX98357A)
// ============================================================
#define SPK_DIN_PIN     7   // Serial Data In
#define SPK_BCLK_PIN    15  // Bit Clock
#define SPK_LRC_PIN     16  // Left/Right Clock
#define SPK_I2S_PORT    I2S_NUM_1

// ============================================================
// OLED Display (SSD1306, 128x64, I2C)
// Xiaozhi AI Mini ESP32-S3 onboard OLED
// ============================================================
#define OLED_SDA_PIN    41
#define OLED_SCL_PIN    42
#define OLED_ADDR       0x3C
#define OLED_WIDTH      128
#define OLED_HEIGHT     64

// ============================================================
// Button
// ============================================================
#define BOOT_BTN_PIN    0   // Built-in BOOT button (active LOW)

// ============================================================
// Audio Parameters
// ============================================================
#define SAMPLE_RATE     16000
#define BITS_PER_SAMPLE 16
#define AUDIO_CHANNELS  1
#define DMA_BUF_COUNT   4
#define DMA_BUF_LEN     1024

// Mic capture chunk: 512 samples = 1024 bytes @ 16kHz → ~31 chunks/sec
#define MIC_CHUNK_SAMPLES   512
#define MIC_CHUNK_BYTES     (MIC_CHUNK_SAMPLES * 2)

// Playback ring buffer: 16KB ≈ 0.5 seconds at 16kHz/16-bit
#define PLAY_BUF_SIZE   (16 * 1024)

// ============================================================
// Opus Codec Parameters — MIC (uplink, 16 kHz)
// ============================================================
#define OPUS_FRAME_SAMPLES  960    // 60ms @ 16kHz
#define OPUS_MAX_PACKET     256    // max encoded bytes per frame (uplink)
#define OPUS_BITRATE        32000  // 32 kbps
#define OPUS_COMPLEXITY     0      // 0=lowest stack/CPU usage (prevents task stack overflow on ESP32-S3)

// ============================================================
// Opus Codec Parameters — Speaker (downlink TTS, 24 kHz)
// ============================================================
#define SPK_SAMPLE_RATE         24000  // TTS is synthesized at 24 kHz
#define SPK_OPUS_FRAME_SAMPLES  1440   // 60 ms × 24 000 Hz / 1000 = 1440 samples
#define SPK_OPUS_MAX_PACKET     512    // max decoded Opus packet (downlink)

// ============================================================
// Device-side Voice Activity Detection (VAD)
// ============================================================
// RMS energy threshold — tune this in the field.
// INMP441 with ~1 m speech typically gives RMS 500-2000+; silence ≈ 50-150.
#define VAD_ENERGY_THRESHOLD   300    // RMS below this is considered silence
#define VAD_SILENCE_FRAMES     40     // 40 × 60 ms = 2.4 s silence → send listen/stop
#define VAD_MIN_SPEECH_FRAMES  5      // need ≥ 300 ms of speech before silence counts

// ============================================================
// Echo Suppression
// ============================================================
#define MIC_MUTE_AFTER_TTS_MS  200    // mute mic for 200 ms after TTS ends (echo decay)
