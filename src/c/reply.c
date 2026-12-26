#include "ui.h"

// Ways to answer, in parts: what Claude suggests, saying it, and replies that suit anything. Then what can be done with the
// session: asking about it aside, changing how much it asks, and ending one that isn't kept.

static Window *s_window;
static MenuLayer *s_menu;
static Table *s_rows;
static char s_id[ID_SIZE], s_to[64];
static bool s_can;  // Whether it can be replied to.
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

enum { SUGGESTED, SPOKEN, QUICK, SESSION, ENDING, PARTS };

// The rows of one kind (see comm.h) are together: how many, and where the first is.
static int count(char kind) {
  int n = 0;
  for (int i = 0; i < s_rows->count; i++) n += s_rows->cell[i][0][0] == kind;
  return n;
}
static int first(char kind) {
  int i = 0;
  while (i < s_rows->count && s_rows->cell[i][0][0] != kind) i++;
  return i;
}
static bool is_side(MenuIndex *index) { return index->section == SESSION && index->row == 0 && count('3'); }

static uint16_t part_count(MenuLayer *menu, void *context) { return PARTS; }
static uint16_t row_count(MenuLayer *menu, uint16_t part, void *context) {
  return part == SUGGESTED ? count('1') : part == SPOKEN ? s_can : part == QUICK ? count('0') : part == ENDING ? count('2') : count('3') + (count('4') > 0);
}
static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) {
  return index->section == SUGGESTED || index->section == SESSION ? FIT(68, 62, 46) : FIT(56, 46, 34);
}
static int16_t heading_height(MenuLayer *menu, uint16_t part, void *context) { return row_count(menu, part, NULL) ? HEADING : 0; }
static void draw_heading(GContext *ctx, const Layer *cell, uint16_t part, void *context) {
  if (!row_count(s_menu, part, NULL)) return;
  static const char icons[] = {'*', 'm', 'b', '$', 'h'};
  static const char *const names[] = {"Claude suggests", "Say it", "Quick replies", "This session", "Not kept"};
  menu_heading(ctx, cell, icons[part], names[part]);
}

static const char *row_text(MenuIndex *index) {
  if (index->section == SPOKEN) return "Dictate";
  if (index->section == SESSION) return is_side(index) ? "Side chat" : "Permissions";
  return s_rows->cell[first(index->section == SUGGESTED ? '1' : index->section == QUICK ? '0' : '2') + index->row][1];
}

// The mode it's in, or that it can be asked something without adding to it.
static const char *row_under(MenuIndex *index) {
  if (index->section != SESSION) return "";
  if (is_side(index)) return "Ask without adding to it";
  for (int i = first('4'); i < s_rows->count && s_rows->cell[i][0][0] == '4'; i++) {
    if (s_rows->cell[i][4][0] == '1') return s_rows->cell[i][1];
  }
  return "";
}

static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  int place = index->row;
  for (int i = 0; i < index->section; i++) place += row_count(s_menu, i, NULL);
  char icon = index->section == SPOKEN ? 'm' : index->section == ENDING ? 'X' : index->section != SESSION ? 0 : is_side(index) ? 'b' : 's';
  menu_words(ctx, cell, icon, row_text(index), row_under(index), menu_aside(place), 0);
  if (index->row + 1 < row_count(s_menu, index->section, NULL)) menu_line(ctx, cell);
}

static void confirm(const char *text) {
  send_window_push("reply", s_id, text, text, s_to, true, menu_chosen_y(s_menu, row_count, row_height, heading_height));
}

static void aside(const char *text) {
  send_window_push("side", s_id, text, text, "Side chat", true, menu_chosen_y(s_menu, row_count, row_height, heading_height));
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  if (index->section == SPOKEN) dictate(confirm);
  else if (is_side(index)) dictate(aside);
  else if (index->section == SESSION) mode_menu_push(s_id, s_rows, first('4'), count('4'));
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
  menu_layer_set_selected_index(s_menu, MenuIndex(count('1') ? SUGGESTED : s_can ? SPOKEN : SESSION, 0), FIT(MenuRowAlignCenter, MenuRowAlignNone, MenuRowAlignNone), false);
  menu_enter(s_menu);
}

static void unload(Window *window) {
  dictate_stop();
  menu_leave(s_menu);
  menu_layer_destroy(s_menu);
  window_destroy(window);
  s_window = NULL;
}

void reply_menu_push(const char *id, const char *to, Table *rows, bool can) {
  if (s_window) return;
  s_can = can;
  s_rows = rows;
  snprintf(s_id, sizeof(s_id), "%s", id);
  snprintf(s_to, sizeof(s_to), "%s", to);
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .unload = unload});
  window_set_background_color(s_window, g_look.back);
  window_stack_push(s_window, true);
}

void reply_menu_reload(void) {
  mode_menu_remove();  // It shows the rows that have gone.
  if (!s_window) return;
  // What was under the cursor may have moved, and select must not send something else.
  menu_layer_reload_data(s_menu);
  menu_layer_set_selected_index(s_menu, MenuIndex(s_can ? SPOKEN : SESSION, 0), MenuRowAlignCenter, false);
}

void reply_menu_remove(void) {
  if (s_window) window_stack_remove(s_window, false);
}
