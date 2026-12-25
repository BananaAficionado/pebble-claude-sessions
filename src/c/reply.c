#include "ui.h"

// Ways to answer, in parts: what Claude suggests, saying it, and replies that suit anything. An incognito one can be ended too.

static Window *s_window;
static MenuLayer *s_menu;
static Table *s_rows;
static char s_id[ID_SIZE], s_to[64];
static DictationSession *s_dictation;
static void (*s_done)(const char *);

static void on_dictated(DictationSession *session, DictationSessionStatus status, char *text, void *context) {
  if (status == DictationSessionStatusSuccess && text && text[0] && s_done) s_done(text);
}

void dictate(void (*done)(const char *text)) {
  s_done = done;
  if (!s_dictation) {
    s_dictation = dictation_session_create(600, on_dictated, NULL);
    // Our own screen shows the words before anything is sent.
    if (s_dictation) dictation_session_enable_confirmation(s_dictation, false);
  }
  if (s_dictation) dictation_session_start(s_dictation);
  else vibes_double_pulse();
}

void dictate_stop(void) {
  if (s_dictation) dictation_session_destroy(s_dictation);
  s_dictation = NULL;
}

enum { SUGGESTED, SPOKEN, QUICK, ENDING, PARTS };

static int offers(void) {
  int n = 0;
  while (n < s_rows->count && s_rows->cell[n][0][0] == '1') n++;
  return n;
}
static int endings(void) { return s_rows->count && s_rows->cell[s_rows->count - 1][0][0] == '2'; }

static uint16_t part_count(MenuLayer *menu, void *context) { return PARTS; }
static uint16_t row_count(MenuLayer *menu, uint16_t part, void *context) {
  return part == SUGGESTED ? offers() : part == SPOKEN ? 1 : part == ENDING ? endings() : s_rows->count - offers() - endings();
}
static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) {
  return index->section == SUGGESTED ? FIT(68, 62, 46) : FIT(56, 46, 34);
}
static int16_t heading_height(MenuLayer *menu, uint16_t part, void *context) { return row_count(menu, part, NULL) ? HEADING : 0; }
static void draw_heading(GContext *ctx, const Layer *cell, uint16_t part, void *context) {
  if (!row_count(s_menu, part, NULL)) return;
  static const char icons[] = {'*', 'm', 'b', 'h'};
  static const char *const names[] = {"Claude suggests", "Say it", "Quick replies", "Incognito"};
  menu_heading(ctx, cell, icons[part], names[part]);
}

static const char *row_text(MenuIndex *index) {
  if (index->section == ENDING) return s_rows->cell[s_rows->count - 1][1];
  return index->section == SPOKEN ? "Dictate" : s_rows->cell[index->section == SUGGESTED ? index->row : offers() + index->row][1];
}

static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  int place = index->row + (index->section ? offers() : 0) + (index->section == QUICK);
  menu_words(ctx, cell, index->section == SPOKEN ? 'm' : index->section == ENDING ? 'X' : 0, row_text(index), "", menu_aside(place), 0);
  if (index->row + 1 < row_count(s_menu, index->section, NULL)) menu_line(ctx, cell);
}

static void confirm(const char *text) {
  send_window_push("reply", s_id, text, text, s_to, true, menu_chosen_y(s_menu, row_count, row_height, heading_height));
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  if (index->section == SPOKEN) dictate(confirm);
  else if (index->section == ENDING) send_window_push("end", s_id, "", "End this session and forget what was said?", s_to, true, menu_chosen_y(s_menu, row_count, row_height, heading_height));
  else confirm(row_text(index));
}

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  s_menu = menu_layer_create(layer_get_bounds(root));
  menu_layer_set_callbacks(s_menu, NULL, (MenuLayerCallbacks){
    .get_num_sections = part_count, .get_num_rows = row_count, .get_cell_height = row_height, .draw_row = draw_row,
    .get_header_height = heading_height, .draw_header = draw_heading, .select_click = on_select});
  menu_look(s_menu, g_look.accent, g_look.on_accent);
  menu_layer_set_click_config_onto_window(s_menu, window);
  layer_add_child(root, menu_layer_get_layer(s_menu));
  menu_layer_set_selected_index(s_menu, MenuIndex(offers() ? SUGGESTED : SPOKEN, 0), FIT(MenuRowAlignCenter, MenuRowAlignNone, MenuRowAlignNone), false);
  menu_enter(s_menu);
}

static void unload(Window *window) {
  dictate_stop();
  menu_leave(s_menu);
  menu_layer_destroy(s_menu);
  window_destroy(window);
  s_window = NULL;
}

void reply_menu_push(const char *id, const char *to, Table *rows) {
  if (s_window) return;
  s_rows = rows;
  snprintf(s_id, sizeof(s_id), "%s", id);
  snprintf(s_to, sizeof(s_to), "%s", to);
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .unload = unload});
  window_set_background_color(s_window, g_look.back);
  window_stack_push(s_window, true);
}

void reply_menu_reload(void) {
  if (!s_window) return;
  // What was under the cursor may have moved, and select must not send something else.
  menu_layer_reload_data(s_menu);
  menu_layer_set_selected_index(s_menu, MenuIndex(SPOKEN, 0), MenuRowAlignCenter, false);
}

void reply_menu_remove(void) {
  if (s_window) window_stack_remove(s_window, false);
}
