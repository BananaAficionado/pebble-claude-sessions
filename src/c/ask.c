#include "ui.h"

// Two screens for the two kinds of request: one to read a permission, then choose; one with a question's options.

#define MAX_OPTIONS 8

static Window *s_window, *s_choice;
static Reader *s_reader;
static MenuLayer *s_options, *s_choices;
static Table s_ask, s_new;
static char s_id[ID_SIZE], s_dismissed[ID_SIZE];
static const char *s_label[MAX_OPTIONS], *s_about[MAX_OPTIONS];
static int s_count;

static const char *field(int i) { return s_ask.count ? s_ask.cell[0][i] : ""; }
static bool is_question(void) { return !strcmp(field(2), "question"); }

// Allow or deny. It opens on Deny, so that pressing select twice by accident allows nothing.

static bool can_auto(void) { return field(9)[0] == '1'; }  // Allow this, and have it ask less from then on.
static uint16_t choice_rows(MenuLayer *menu, uint16_t section, void *context) { return can_auto() ? 3 : 2; }
static int16_t choice_height(MenuLayer *menu, MenuIndex *index, void *context) { return FIT(72, 72, 58); }
static int16_t choice_heading(MenuLayer *menu, uint16_t section, void *context) { return HEADING; }
static void choice_heading_draw(GContext *ctx, const Layer *cell, uint16_t section, void *context) { menu_heading(ctx, cell, 's', "Let Claude do it?"); }
static void choice_draw(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  static const char *const names[] = {"Deny", "Allow once", "Allow, then auto"}, *const abouts[] = {"Claude is told no", "Only this request", "It asks far less after"};
  menu_words(ctx, cell, index->row ? 'V' : 'X', names[index->row], abouts[index->row], menu_aside(index->row), 0);
  menu_line(ctx, cell);
}

static void choice_select(MenuLayer *menu, MenuIndex *index, void *context) {
  static const char *const answers[] = {"deny", "allow", "auto"};
  send_window_push("decide", s_id, answers[index->row], index->row ? "Allowing" : "Denying", field(3), false, menu_chosen_y(menu, choice_rows, choice_height, choice_heading));
}

static void choice_color(bool allow) { menu_look(s_choices, allow ? YES_GREEN : ERROR_RED, GColorWhite); }
static void choice_will_change(MenuLayer *menu, MenuIndex *now, MenuIndex before, void *context) { choice_color(now->row > 0); }

static void choice_load(Window *window) {
  Layer *root = window_get_root_layer(window);
  s_choices = menu_layer_create(layer_get_bounds(root));
  menu_layer_set_callbacks(s_choices, NULL, (MenuLayerCallbacks){
    .get_num_rows = choice_rows, .get_cell_height = choice_height, .draw_row = choice_draw, .select_click = choice_select,
    .get_header_height = choice_heading, .draw_header = choice_heading_draw, .selection_will_change = choice_will_change});
  choice_color(false);
  menu_layer_set_click_config_onto_window(s_choices, window);
  layer_add_child(root, menu_layer_get_layer(s_choices));
  menu_enter(s_choices);
}

static void choice_unload(Window *window) {
  menu_leave(s_choices);
  menu_layer_destroy(s_choices);
  window_destroy(window);
  s_choice = NULL;
}

static void choose(void) {
  if (s_choice || is_question()) return;
  s_choice = window_create();
  window_set_window_handlers(s_choice, (WindowHandlers){.load = choice_load, .unload = choice_unload});
  window_set_background_color(s_choice, g_look.back);
  window_stack_push(s_choice, true);
}

// A question's options, then Dictate.

static uint16_t option_rows(MenuLayer *menu, uint16_t section, void *context) { return s_count + 1; }
static int16_t option_height(MenuLayer *menu, MenuIndex *index, void *context) {
  return index->row < s_count && s_about[index->row][0] ? FIT(76, 72, 56) : FIT(60, 54, 42);
}
static void option_draw(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  bool dictate = index->row == s_count;
  menu_words(ctx, cell, dictate ? 'm' : 0, dictate ? "Dictate" : s_label[index->row], dictate ? "" : s_about[index->row], menu_aside(index->row), 0);
  menu_line(ctx, cell);
}

static GRect question_box(int width) { return GRect(FIT(40, 8, 6), FIT(40, 22, 16), width - 2 * FIT(40, 8, 6), 1000); }
static int16_t header_height(MenuLayer *menu, uint16_t section, void *context) {
  GRect box = question_box(layer_get_bounds(menu_layer_get_layer(menu)).size.w);
  return box.origin.y + graphics_text_layout_get_content_size(field(4), fonts_get_system_font(FONT_BODY_BOLD), box, GTextOverflowModeWordWrap, GTextAlignmentCenter).h + 12;
}
static void header_draw(GContext *ctx, const Layer *cell, uint16_t section, void *context) {
  GRect b = layer_get_bounds(cell);
  graphics_context_set_fill_color(ctx, state_color("needs"));
  graphics_fill_rect(ctx, b, 0, GCornerNone);
  graphics_context_set_text_color(ctx, GColorWhite);
  char top[60];
  if (atoi(field(8)) > 1) snprintf(top, sizeof(top), "Question %s of %s", field(7), field(8));
  else snprintf(top, sizeof(top), "%s", field(9)[0] == '1' ? "Pick one, or dictate" : "Claude asks");
  GFont small = fonts_get_system_font(FONT_SMALL_BOLD);
  int r = FIT(7, 7, 5), y = FIT(18, 1, 0);
  GSize size = graphics_text_layout_get_content_size(top, small, GRect(0, 0, b.size.w, 22), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
  int x = (b.size.w - size.w - 2 * r - 6) / 2;
  icon_draw(ctx, '?', GPoint(x + r, y + FIT(13, 13, 10)), r, GColorWhite, state_color("needs"), 0);
  graphics_draw_text(ctx, top, small, GRect(x + 2 * r + 6, y, size.w + 4, 22), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
  graphics_draw_text(ctx, field(4), fonts_get_system_font(FONT_BODY_BOLD), question_box(b.size.w), GTextOverflowModeWordWrap, GTextAlignmentCenter, NULL);
}

static void answer(const char *text) {
  static char numbered[700];
  snprintf(numbered, sizeof(numbered), "%s\x1f%s", field(7), text);
  send_window_push("answer", s_id, numbered, text, field(3), true, menu_chosen_y(s_options, option_rows, option_height, header_height));
}

static void option_select(MenuLayer *menu, MenuIndex *index, void *context) {
  if (index->row < s_count) answer(s_label[index->row]);
  else dictate(answer);
}

static void split_options(void) {
  s_count = 0;
  char *at = (char *)field(11);
  while (at && *at && s_count < MAX_OPTIONS) {
    char *end = strchr(at, '\x1d');
    if (end) *end = 0;
    char *about = strchr(at, '\n');
    if (about) *about++ = 0;
    s_label[s_count] = at;
    s_about[s_count++] = about ? about : "";
    at = end ? end + 1 : NULL;
  }
}

static void show_permission(void) {
  static Section sections[3];
  static char hidden[80];
  int count = 0;
  sections[count++] = (Section){'t', '*', field(10)[0] == '1' ? "A subagent wants to" : "Claude wants to", field(4), 0};
  if (field(5)[0]) sections[count++] = (Section){'t', '$', "Exactly", field(5), 0};
  if (atoi(field(6))) {
    snprintf(hidden, sizeof(hidden), "%s more letters don't fit here. Read them on your computer.", field(6));
    sections[count++] = (Section){'t', '!', "Not all shown", hidden, 0};
  }
  reader_show(s_reader, field(3), "Permission", 's', state_color("needs"), sections, count, true, true);
}

static void load(Window *window) {
  if (!is_question()) {
    s_reader = reader_create(window, choose);
    show_permission();
    return;
  }
  split_options();
  Layer *root = window_get_root_layer(window);
  s_options = menu_layer_create(layer_get_bounds(root));
  menu_layer_set_callbacks(s_options, NULL, (MenuLayerCallbacks){
    .get_num_rows = option_rows, .get_cell_height = option_height, .draw_row = option_draw, .select_click = option_select,
    .get_header_height = header_height, .draw_header = header_draw});
  menu_look(s_options, g_look.accent, g_look.on_accent);
  menu_layer_set_click_config_onto_window(s_options, window);
  layer_add_child(root, menu_layer_get_layer(s_options));
  menu_enter(s_options);
}

static void unload(Window *window) {
  dictate_stop();
  if (s_reader) reader_destroy(s_reader);
  if (s_options) {
    menu_leave(s_options);
    menu_layer_destroy(s_options);
  }
  s_reader = NULL;
  s_options = NULL;
  // Going back leaves it for later, from the list.
  snprintf(s_dismissed, sizeof(s_dismissed), "%s", s_id);
  s_id[0] = 0;
  window_destroy(window);
  s_window = NULL;
}

static void appear(Window *window) { if (s_reader) reader_appear(s_reader); }
static void disappear(Window *window) { if (s_reader) reader_disappear(s_reader); }

void ask_window_remove(void) {
  if (s_choice) window_stack_remove(s_choice, false);
  if (s_window) window_stack_remove(s_window, false);
}

void ask_window_data(const char *data, bool wanted) {
  table_parse(&s_new, data);
  const char *id = s_new.count ? s_new.cell[0][0] : "";
  bool same = s_window && !strcmp(id, s_id) && !strcmp(s_new.cell[0][7], field(7));
  if (same || send_window_open()) {
    // The sending screen asks again when it has finished.
    table_free(&s_new);
    return;
  }
  bool next = s_window && !strcmp(id, s_id);  // Another question of the same request.
  if (!id[0] || (!wanted && !next && !strcmp(id, s_dismissed))) {
    // Answered on the computer, or already put off here.
    if (!id[0]) ask_window_remove();
    table_free(&s_new);
    return;
  }
  ask_window_remove();
  table_free(&s_ask);
  s_ask = s_new;
  memset(&s_new, 0, sizeof(s_new));
  snprintf(s_id, sizeof(s_id), "%s", field(0));
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .appear = appear, .disappear = disappear, .unload = unload});
  window_set_background_color(s_window, g_look.back);
  window_stack_push(s_window, true);
  if (!wanted) vibes_double_pulse();
}
