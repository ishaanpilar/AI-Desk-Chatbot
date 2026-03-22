#pragma once
#include <stddef.h>
#include <stdint.h>

void audio_playback_init();
void audio_playback_opus_init();
void audio_playback_start();

/**
 * Feed incoming audio data to the playback ring buffer.
 * Accepts two frame formats (detected by first byte):
 *   FRAME_TYPE_OPUS (0x02): Opus-encoded frame — decoded to PCM first.
 *   Any other first byte  : treated as raw 16kHz/16-bit/mono PCM (legacy).
 */
void audio_playback_feed(const uint8_t* data, size_t len);

void audio_playback_stop();
bool audio_playback_is_active();

/**
 * Called from a FreeRTOS task to continuously drain the ring buffer to I2S.
 * Run this on Core 0 in a dedicated task.
 */
void audio_playback_task(void* param);
