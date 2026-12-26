#include "ui.h"

static Window *s_window;
static MenuLayer *s_menu;
static TextLayer *s_status;
static Layer *s_star, *s_mark;
static char s_mark_icon;
static Table s_sessions;
static char s_message[180];
static AppTimer *s_ready_timer;
static time_t s_got;  // When the list came, as the watch counts on from there.

static const char SETUP[] = "Not paired yet.\n\nIn the Pebble app on your phone, open Claude Sessions' settings.";

static void show_status(const char *text, bool failed) {
  if (!s_menu) return;
  snprintf(s_message, sizeof(s_message), "%s", text ? text : "");
  text_layer_set_text(s_status, s_message);
  text_layer_set_text_color(s_status, failed ? GColorWhite : g_look.fore);
  window_set_background_color(s_window, failed ? ERROR_RED : g_look.back);
  GRect b = layer_get_bounds(window_get_root_layer(s_window));
  // It only measures what fits, so it needs all the room first.
  layer_set_frame(text_layer_get_layer(s_status), GRect(EDGE, 0, b.size.w - 2 * EDGE, b.size.h));
  GSize size = text_layer_get_content_size(s_status);
  int mark = FIT(16, 14, 11), top = (b.size.h - size.h - 2 * mark - 8) / 2;
  layer_set_frame(text_layer_get_layer(s_status), GRect(EDGE, top + 2 * mark + 2, b.size.w - 2 * EDGE, size.h + 12));
  s_mark_icon = failed ? '!' : '$';
  layer_set_frame(s_mark, GRect(b.size.w / 2 - mark - 1, top - 1, 2 * mark + 3, 2 * mark + 3));
  layer_set_hidden(s_mark, !text || !text[0]);
  layer_set_hidden(text_layer_get_layer(s_status), !text);
  layer_set_hidden(menu_layer_get_layer(s_menu), text != NULL);
  star_show(s_star, false);
}

static void draw_mark(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  bool failed = s_mark_icon == '!';
  icon_draw(ctx, s_mark_icon, grect_center_point(&b), b.size.w / 2 - 1, failed ? GColorWhite : g_look.accent, failed ? ERROR_RED : g_look.back, 0);
}

// A new session, those there are, and usage.
#define EXTRAS 2
static bool is_new(int row) { return row == 0; }
static bool is_usage(int row) { return row == s_sessions.count + 1; }
static const char **session_at(int row) { return row > 0 && row <= s_sessions.count ? s_sessions.cell[row - 1] : NULL; }
static uint16_t row_count(MenuLayer *menu, uint16_t section, void *context) { return s_sessions.count + EXTRAS; }
static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) { return session_at(index->row) ? FIT(92, 80, 60) : FIT(72, 56, 42); }

// A name too long for its row slides along while it's chosen, so all of it can be read. After a few times it rests, which
// is kinder to the battery, until another row is chosen.
#define SLIDE_WAIT_MS 700  // At each end, and short enough for fx_clock.
#define SLIDE_PIXELS 70    // A second.
#define SLIDE_TIMES 3
static bool s_front;
static AppTimer *s_slide;
static int s_slide_from, s_slide_over;  // When it started, and how much of the name doesn't fit.

// How far along the name is, or -1 once it rests.
static int slide_now(void) {
  int moving = s_slide_over * 1000 / SLIDE_PIXELS, once = moving + 2 * SLIDE_WAIT_MS, t = fx_clock() - s_slide_from;
  if (t >= once * SLIDE_TIMES) return -1;
  t = t % once - SLIDE_WAIT_MS;
  return t <= 0 ? 0 : t >= moving ? s_slide_over : t * SLIDE_PIXELS / 1000;
}

static void slide_step(void *context) {
  s_slide = NULL;
  if (!s_front || !s_slide_over) return;
  int at = slide_now();
  layer_mark_dirty(menu_layer_get_layer(s_menu));
  if (at >= 0) s_slide = app_timer_register(at == 0 || at == s_slide_over ? 60 : FX_FRAME_MS(10), slide_step, NULL);
}

static void slide_stop(void) {
  if (s_slide) app_timer_cancel(s_slide);
  s_slide = NULL;
}

static void slide_start(void) {
  slide_stop();
  s_slide_from = fx_clock();
  s_slide_over = 0;  // Found out when the row is drawn.
  s_slide = app_timer_register(SLIDE_WAIT_MS, slide_step, NULL);
}

static void draw_name(GContext *ctx, const char *name, GRect box, bool lit) {
  GFont font = fonts_get_system_font(FONT_BODY_BOLD);
  if (lit) {
    GSize all = graphics_text_layout_get_content_size(name, font, GRect(0, 0, 2000, box.size.h), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
    s_slide_over = all.w > box.size.w ? all.w - box.size.w : 0;
    int at = s_slide_over && s_slide ? slide_now() : -1;
    if (at >= 0) {
      graphics_draw_text(ctx, name, font, GRect(box.origin.x - at, box.origin.y, all.w + 4, box.size.h), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
      return;
    }
  }
  graphics_draw_text(ctx, name, font, box, GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
}

static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  GRect b = layer_get_bounds(cell);
  int aside = menu_aside(index->row);
  const char **s = session_at(index->row);
  if (!s) {
    if (is_new(index->row)) menu_words(ctx, cell, '+', "New session", s_sessions.count ? "" : "None are running", aside, 0);
    else menu_words(ctx, cell, 'g', "Usage", FIT("Plan limits and tokens", "", ""), aside, 0);
    menu_line(ctx, cell);
    return;
  }
  bool lit = menu_cell_layer_is_highlighted(cell);
  // Round rows away from the middle are cut short by the edge.
  int side = FIT(lit ? 26 : 46, 8, 6), width = b.size.w - 2 * side;
  draw_name(ctx, s[2], GRect(side + aside, FIT(3, -1, -2), width, 30), lit);

  char state[48], since[16];
  if (s[8][0] == '1') time_text(since, sizeof(since), atoi(s[7]) + (int)(time(NULL) - s_got));
  else snprintf(since, sizeof(since), "%s", s[4]);
  snprintf(state, sizeof(state), s[6][0] ? "%s %s · %s" : "%s%s · %s", state_name(s[1]), s[6], since);
  GFont small = fonts_get_system_font(FONT_SMALL_BOLD);
  int r = FIT(7, 7, 5), indent = 2 * r + 5;
  GSize size = graphics_text_layout_get_content_size(state, small, GRect(0, 0, width - indent, 24), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
  // The state is a pill in its own colour, so it can be told from across a desk.
  int x = FIT((b.size.w - size.w - indent) / 2, side + 6, side + 5) + aside, y = FIT(33, 29, 21), height = FIT(23, 22, 18);
  GColor pill = lit ? g_look.on_accent : state_color(s[1]), ink = lit ? g_look.accent : GColorWhite;
  graphics_context_set_fill_color(ctx, pill);
  graphics_fill_rect(ctx, GRect(x - 7, y, size.w + indent + 14, height), height / 2, GCornersAll);
  icon_draw(ctx, state_icon(s[1]), GPoint(x + r, y + height / 2), r, ink, pill, g_beat);
  graphics_context_set_text_color(ctx, ink);
  graphics_draw_text(ctx, state, small, GRect(x + indent, y - FIT(2, 2, 1), size.w + 4, height), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);

  graphics_context_set_text_color(ctx, lit ? g_look.on_accent : g_look.dim);
  graphics_draw_text(ctx, s[3], fonts_get_system_font(FONT_SMALL), GRect(side + aside, FIT(58, 52, 39), width, 22), GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
  menu_line(ctx, cell);
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  const char **s = session_at(index->row);
  if (is_new(index->row)) start_window_push();
  else if (is_usage(index->row)) usage_window_push();
  if (!s) return;
  if (!strcmp(s[1], "needs")) comm_request("ask", s[0], NULL);
  else session_window_push(s[0], s[2], s[1]);
}

static void will_change(MenuLayer *menu, MenuIndex *now, MenuIndex before, void *context) {
  beat_wake();
  slide_start();
}

static void keep_moving(void) {
  bool any = false;
  for (int i = 0; i < s_sessions.count; i++) any |= s_sessions.cell[i][8][0] == '1';
  if (s_front && any) beat_on(menu_layer_get_layer(s_menu));
  else beat_off(menu_layer_get_layer(s_menu));
}

static void appear(Window *window) {
  s_front = true;
  menu_look(s_menu, g_look.accent, g_look.on_accent);
  beat_wake();
  slide_start();
  keep_moving();
}
static void disappear(Window *window) {
  s_front = false;
  slide_stop();
  keep_moving();
}

// Keeps the cursor on the same session when they change places, so select never opens another.
static void show_sessions(const char *data) {
  static char chosen[ID_SIZE], name[128];
  static bool shown;
  int row = menu_layer_get_selected_index(s_menu).row, now;
  bool usage = shown && is_usage(row), first = !shown;
  const char **s = session_at(row);
  snprintf(chosen, sizeof(chosen), "%s", s ? s[0] : "");
  snprintf(name, sizeof(name), "%s", s ? s[2] : "");
  table_parse(&s_sessions, data);
  s_got = time(NULL);
  menu_layer_reload_data(s_menu);
  // It opens on the newest session, with New session just above. If the chosen one has closed, on whatever is first now.
  now = usage ? s_sessions.count + 1 : (first || chosen[0]) && s_sessions.count ? 1 : 0;
  for (int i = 0; i < s_sessions.count; i++) {
    if (chosen[0] && !strcmp(s_sessions.cell[i][0], chosen)) now = i + 1;
  }
  menu_layer_set_selected_index(s_menu, MenuIndex(0, now), MenuRowAlignCenter, false);
  show_status(NULL, false);
  s = session_at(now);
  if (s_front && s && strncmp(name, s[2], sizeof(name) - 1)) slide_start();
  keep_moving();
  if (!shown) menu_enter(s_menu);
  shown = true;
}

static void apply_look(void) {
  if (s_front) menu_look(s_menu, g_look.accent, g_look.on_accent);
  window_set_background_color(s_window, g_look.back);
  text_layer_set_text_color(s_status, g_look.fore);
}

static void on_no_phone(void *unused) {
  s_ready_timer = NULL;
  show_status("No answer from the Pebble app on your phone", true);
}

static void on_message(const char *cmd, uint32_t seq, const char *id, const char *data, const char *error) {
  if (!strcmp(cmd, "ready")) {
    if (s_ready_timer) app_timer_cancel(s_ready_timer);
    s_ready_timer = NULL;
    comm_request("state", "", NULL);
  } else if (!strcmp(cmd, "setup")) {
    show_status(SETUP, false);
  } else if (!strcmp(cmd, "look")) {
    look_set(data[0] == '1');
    apply_look();
  } else if (!strcmp(cmd, "sessions") || !strcmp(cmd, "state")) {
    if (error) show_status(error, true);
    else show_sessions(data);
  } else if (!strcmp(cmd, "session")) {
    session_window_data(id, data, error);
  } else if (!strcmp(cmd, "replies")) {
    session_window_replies(id, data);
  } else if (!strcmp(cmd, "ask") && !error) {
    ask_window_data(data, seq == 1);
  } else if (!strcmp(cmd, "new")) {
    start_window_data(data, error);
  } else if (!strcmp(cmd, "usage")) {
    usage_window_data(data, error);
  } else if (!strcmp(cmd, "result")) {
    send_window_result(seq, id, data, error);
  } else if (!strcmp(cmd, "buzz")) {
    vibes_short_pulse();
  }
}

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_bounds(root);
  s_menu = menu_layer_create(b);
  menu_layer_set_callbacks(s_menu, NULL, (MenuLayerCallbacks){
    .get_num_rows = row_count, .get_cell_height = row_height, .draw_row = draw_row, .select_click = on_select,
    .selection_will_change = will_change});
  menu_layer_set_click_config_onto_window(s_menu, window);
  layer_add_child(root, menu_layer_get_layer(s_menu));
  s_status = text_layer_create(GRect(EDGE, 0, b.size.w - 2 * EDGE, b.size.h));
  text_layer_set_font(s_status, fonts_get_system_font(FONT_BODY_BOLD));
  text_layer_set_text_alignment(s_status, GTextAlignmentCenter);
  text_layer_set_background_color(s_status, GColorClear);
  layer_add_child(root, text_layer_get_layer(s_status));
  s_mark = layer_create(GRectZero);
  layer_set_update_proc(s_mark, draw_mark);
  layer_add_child(root, s_mark);
  s_star = star_create(b);
  layer_add_child(root, s_star);
  apply_look();
  show_status("", false);
  star_show(s_star, true);
}

static void unload(Window *window) {
  slide_stop();
  menu_leave(s_menu);
  star_destroy(s_star);
  layer_destroy(s_mark);
  text_layer_destroy(s_status);
  menu_layer_destroy(s_menu);
  s_menu = NULL;
}

int main(void) {
  look_init();
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .appear = appear, .disappear = disappear, .unload = unload});
  window_stack_push(s_window, true);
#ifdef PBL_TOUCH
  // Lists and long messages scroll with a finger, and a swipe right goes back.
  app_touch_navigation_enable(true);
#endif
  comm_init(on_message);
  s_ready_timer = app_timer_register(15000, on_no_phone, NULL);
  app_event_loop();
  table_free(&s_sessions);
  window_destroy(s_window);
}
