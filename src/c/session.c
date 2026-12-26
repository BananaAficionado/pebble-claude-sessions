#include "ui.h"

static Window *s_window;
static Reader *s_reader;
static Table s_data, s_replies;
static char s_id[ID_SIZE], s_title[128], s_state[12];

static bool needs(void) { return !strcmp(s_state, "needs"); }

static bool can(void) { return s_data.cell[0][3][0] == '1'; }

static void on_select(void) {
  if (needs()) comm_request("ask", s_id, NULL);
  else if (s_data.count && (can() || s_replies.count)) reply_menu_push(s_id, s_title, &s_replies, can());
}

static void load(Window *window) {
  s_reader = reader_create(window, on_select);
  reader_show(s_reader, s_title, state_name(s_state), state_icon(s_state), state_color(s_state), NULL, 0, false, true);
  reader_say(s_reader, NULL, false);
}

static void unload(Window *window) {
  reader_destroy(s_reader);
  s_reader = NULL;
  table_free(&s_data);
  table_free(&s_replies);
  window_destroy(window);
  s_window = NULL;
  comm_request("close", "", NULL);
}

static void appear(Window *window) { reader_appear(s_reader); }
static void disappear(Window *window) { reader_disappear(s_reader); }

void session_window_push(const char *id, const char *title, const char *state) {
  snprintf(s_id, sizeof(s_id), "%s", id);
  snprintf(s_title, sizeof(s_title), "%s", title);
  snprintf(s_state, sizeof(s_state), "%s", state);
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .appear = appear, .disappear = disappear, .unload = unload});
  window_stack_push(s_window, true);
  comm_request("session", s_id, NULL);
}

void session_window_replies(const char *id, const char *data) {
  if (!s_window || strcmp(id, s_id)) return;
  table_parse(&s_replies, data);
  reply_menu_reload();
}

void session_window_data(const char *id, const char *data, const char *error) {
  if (!s_window || strcmp(id, s_id)) return;
  if (error) {
    if (!s_data.count) reader_say(s_reader, error, true);
    return;
  }
  bool first = !s_data.count;
  table_parse(&s_data, data);
  if (!s_data.count) return;
  static Section sections[MAX_SECTIONS];
  const char **head = s_data.cell[0];
  int count = reader_sections(&s_data, 1, sections);
  bool running = head[5][0] == '1';
  snprintf(s_state, sizeof(s_state), "%s", head[0]);
  snprintf(s_title, sizeof(s_title), "%s", head[1]);
  static char subtitle[40];
  // While it works, the reader adds how long for.
  if (running) snprintf(subtitle, sizeof(subtitle), "%s", state_name(s_state));
  else snprintf(subtitle, sizeof(subtitle), "%s · %s", state_name(s_state), head[2]);
  reader_meter(s_reader, atoi(head[4]), running, head[6], head[7]);
  reader_show(s_reader, s_title, subtitle, state_icon(s_state), state_color(s_state), sections, count, needs() || can() || s_replies.count, first);
}

bool session_window_open(void) { return s_window; }

void session_window_remove(void) {
  if (s_window) window_stack_remove(s_window, false);
}
