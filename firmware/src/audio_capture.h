#pragma once
#include <stddef.h>
#include <stdint.h>

// Initialise the I2S microphone peripheral.
void audio_capture_init();

// Initialise the Opus encoder (call after audio_capture_init).
void audio_capture_opus_init();

/**
 * Read up to `samples` raw PCM samples from the I2S DMA buffer.
 * Non-blocking — returns 0 if the buffer is empty.
 * Used internally by audio_capture_read_opus; exposed for diagnostics.
 */
size_t audio_capture_read(int16_t* buffer, size_t samples);

/**
 * Accumulate I2S PCM into a 960-sample (60 ms) Opus frame.
 * When a full frame is ready, encodes it and writes:
 *   out_buf[0]        = FRAME_TYPE_OPUS (0x02)
 *   out_buf[1..n]     = Opus-encoded bytes
 * Returns total bytes written (>0) when a frame is ready, 0 while still
 * accumulating.  out_max must be >= OPUS_MAX_PACKET + 1.
 */
size_t audio_capture_read_opus(uint8_t* out_buf, size_t out_max);
/**
 * Returns the RMS energy (0–32767) of the most recently completed Opus frame.
 * Call immediately after audio_capture_read_opus returns > 0.
 * Used by main.cpp for device-side Voice Activity Detection.
 */
int32_t audio_capture_last_rms();