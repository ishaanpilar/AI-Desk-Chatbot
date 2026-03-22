// display.cpp — IrisOLED animated eye expressions mapped to bot states
// Uses Adafruit_SSD1306 + IrisoledAnimation (non-blocking, max refresh rate).
#include "display.h"
#include "config.h"
#include "protocol.h"

#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Irisoled.h>
#include <IrisoledAnimation.h>
#include <Arduino.h>

// __ Display object ___________________________________________________________
static Adafruit_SSD1306 display(128, 64, &Wire, -1);

// __ Animation sequences per state ____________________________________________
// IDLE — relaxed blink loop: normal eyes, brief blink every ~3 s
static const unsigned char* idle_frames[] = {
    Irisoled::normal, Irisoled::normal, Irisoled::normal, Irisoled::normal,
    Irisoled::blink,  Irisoled::normal
};
static const uint16_t idle_delays[] = { 500, 500, 500, 500, 80, 500 };
static IrisoledAnimation idle_anim(idle_frames, 6, idle_delays, 500, true);

// WAKING — surprised alert on wake word, then settle to excited
static const unsigned char* waking_frames[] = {
    Irisoled::surprised, Irisoled::alert, Irisoled::excited,
    Irisoled::alert,     Irisoled::excited
};
static const uint16_t waking_delays[] = { 200, 250, 300, 250, 300 };
static IrisoledAnimation waking_anim(waking_frames, 5, waking_delays, 250, true);

// LISTENING — focused, scanning left/right attentively
static const unsigned char* listening_frames[] = {
    Irisoled::focused,    Irisoled::look_left,
    Irisoled::focused,    Irisoled::look_right,
    Irisoled::focused
};
static const uint16_t listening_delays[] = { 400, 300, 400, 300, 400 };
static IrisoledAnimation listening_anim(listening_frames, 5, listening_delays, 350, true);

// THINKING — disoriented, worried, bored cycle (confused processing)
static const unsigned char* thinking_frames[] = {
    Irisoled::disoriented, Irisoled::worried,
    Irisoled::look_up,     Irisoled::disoriented,
    Irisoled::bored
};
static const uint16_t thinking_delays[] = { 300, 350, 400, 300, 500 };
static IrisoledAnimation thinking_anim(thinking_frames, 5, thinking_delays, 350, true);

// SPEAKING — happy and excited with quick blink (talking energy)
static const unsigned char* speaking_frames[] = {
    Irisoled::happy,   Irisoled::excited,
    Irisoled::happy,   Irisoled::blink,
    Irisoled::excited, Irisoled::happy
};
static const uint16_t speaking_delays[] = { 150, 150, 150, 80, 150, 150 };
static IrisoledAnimation speaking_anim(speaking_frames, 6, speaking_delays, 150, true);

// ERROR — sad into despair loop
static const unsigned char* error_frames[] = {
    Irisoled::sad, Irisoled::despair, Irisoled::sad
};
static const uint16_t error_delays[] = { 500, 600, 500 };
static IrisoledAnimation error_anim(error_frames, 3, error_delays, 500, true);

// DISCONNECTED — sleepy waiting loop
static const unsigned char* disconnected_frames[] = {
    Irisoled::sleepy, Irisoled::blink_down,
    Irisoled::sleepy, Irisoled::normal
};
static const uint16_t disconnected_delays[] = { 600, 200, 600, 400 };
static IrisoledAnimation disconnected_anim(disconnected_frames, 4, disconnected_delays, 500, true);

// __ State tracking ___________________________________________________________
static BotState s_state = STATE_DISCONNECTED;

static IrisoledAnimation* current_anim() {
    switch (s_state) {
        case STATE_IDLE:         return &idle_anim;
        case STATE_WAKING:       return &waking_anim;
        case STATE_LISTENING:    return &listening_anim;
        case STATE_THINKING:     return &thinking_anim;
        case STATE_SPEAKING:     return &speaking_anim;
        case STATE_ERROR:        return &error_anim;
        case STATE_DISCONNECTED: return &disconnected_anim;
        default:                 return &idle_anim;
    }
}

// __ Public API _______________________________________________________________
void display_init() {
    Wire.begin(OLED_SDA_PIN, OLED_SCL_PIN);
    display.begin(SSD1306_SWITCHCAPVCC, 0x3C);
    display.clearDisplay();
    display.display();

    // Start all animations so they're ready to run
    idle_anim.start();
    waking_anim.start();
    listening_anim.start();
    thinking_anim.start();
    speaking_anim.start();
    error_anim.start();
    disconnected_anim.start();

    Serial.println("[OLED] IrisOLED display initialized");
}

void display_set_state(BotState state) {
    if (state == s_state) return;
    s_state = state;
    // Reset and restart the incoming animation from frame 0
    IrisoledAnimation* anim = current_anim();
    anim->reset();
    anim->start();
}

void display_update() {
    // Non-blocking: IrisoledAnimation internally checks millis()
    // Call as fast as possible from the display task for max responsiveness.
    current_anim()->update(display, 0, 0, 128, 64);
}