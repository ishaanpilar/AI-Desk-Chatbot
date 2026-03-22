#pragma once
#include <stddef.h>
#include <stdint.h>
#include <functional>

// Callback types
using OnStateCallback        = std::function<void(const char* state)>;
using OnAudioStartCb         = std::function<void()>;
using OnAudioEndCb           = std::function<void()>;
using OnAudioDataCb          = std::function<void(const uint8_t* data, size_t len)>;
using OnErrorCb              = std::function<void(const char* msg)>;
using OnConnectedCb          = std::function<void()>;
using OnDisconnectedCb       = std::function<void()>;
using OnTtsSentenceStartCb   = std::function<void(const char* text)>;
using OnSttCb                = std::function<void(const char* text)>;

struct WSCallbacks {
    OnStateCallback        on_state;
    OnAudioStartCb         on_audio_start;    // fires on tts/start
    OnAudioEndCb           on_audio_end;      // fires on tts/stop
    OnAudioDataCb          on_audio_data;
    OnErrorCb              on_error;
    OnConnectedCb          on_connected;      // fires after hello handshake complete
    OnDisconnectedCb       on_disconnected;
    OnTtsSentenceStartCb   on_tts_sentence_start;  // fires on tts/sentence_start with text
    OnSttCb                on_stt;                 // fires on stt message with transcript
};

void ws_init(const WSCallbacks& callbacks);
void ws_loop();

void ws_send_audio(const int16_t* buffer, size_t samples);
void ws_send_binary(const uint8_t* data, size_t len);
void ws_send_json(const char* json);

bool ws_is_connected();
