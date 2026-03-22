#pragma once
#include "protocol.h"

void display_init();
void display_set_state(BotState state);

/**
 * Advance animations and refresh OLED.
 * Call this from a FreeRTOS task at ~30fps (every ~33ms).
 */
void display_update();
