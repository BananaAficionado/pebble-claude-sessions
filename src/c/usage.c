#include "ui.h"

static Window *s_window;
static Reader *s_reader;
static Table s_data;

static void load(Window *window) {
  s_reader = reader_create(window, NULL);
  reader_show(s_reader, "Usage", "Claude plan", 'g', state_color("asks"), NULL, 0, false, true);
  reader_say(s_reader, NULL, false);
}

static void unload(Window *window) {
  reader_destroy(s_reader);
  table_free(&s_data);
  window_destroy(window);
  s_window = NULL;
}

static void appear(Window *window) { reader_appear(s_reader); }
static void disappear(Window *window) { reader_disappear(s_reader); }

void usage_window_push(void) {
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .appear = appear, .disappear = disappear, .unload = unload});
  window_stack_push(s_window, true);
  comm_request("usage", "", NULL);
}

void usage_window_data(const char *data, const char *error) {
  if (!s_window) return;
  if (error) {
    reader_say(s_reader, error, true);
    return;
  }
  table_parse(&s_data, data);
  static Section sections[MAX_SECTIONS];
  int count = reader_sections(&s_data, 0, sections);
  reader_show(s_reader, "Usage", "Claude plan", 'g', state_color("asks"), sections, count, false, true);
}
