#pragma once
#include <pebble.h>

// Keeps one layer moving: smoothly for a while after something happens, then once a second, which is all a timer needs
// and is kinder to the battery.
extern int g_beat;  // Milliseconds, for icon_draw.
void beat_on(Layer *layer);
void beat_off(Layer *layer);  // Does nothing if another layer has taken over.
void beat_wake(void);
