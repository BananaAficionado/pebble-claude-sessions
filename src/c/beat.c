#include "beat.h"
#include "fx.h"

#define LIVELY_MS 8000

int g_beat;
static Layer *s_layer;
static AppTimer *s_timer;
static int s_left;

static void step(void *context) {
  int now = fx_clock();
  s_left -= now - g_beat;
  g_beat = now;
  layer_mark_dirty(s_layer);
  s_timer = app_timer_register(s_left > 0 ? 80 : 1000, step, NULL);
}

void beat_on(Layer *layer) {
  if (s_layer != layer) s_left = LIVELY_MS;
  s_layer = layer;
  if (s_timer) return;
  g_beat = fx_clock();
  s_timer = app_timer_register(80, step, NULL);
}

void beat_off(Layer *layer) {
  if (s_layer != layer) return;
  if (s_timer) app_timer_cancel(s_timer);
  s_timer = NULL;
  s_layer = NULL;
}

void beat_wake(void) {
  if (s_timer && s_left <= 0) app_timer_reschedule(s_timer, 10);
  s_left = LIVELY_MS;
}
