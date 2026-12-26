#include "ui.h"

// A new session: what to do, whether it's Claude Code or a chat, and what to do it with. Select steps through the choices.

#define MOST 8
enum { SAY, KIND, MODEL, EFFORT, MODE, PRIVATE, FOLDER, ROWS };
enum { CODE, CHAT };

typedef struct {
  const char *name[MOST];
  int count, at;
} Choice;

static Window *s_window;
static MenuLayer *s_menu;
static TextLayer *s_said;
static Layer *s_star;
static Table s_data;
static Choice s_choice[ROWS];
static int s_effort[MOST];  // Each model's.
static int s_model[2];      // Each kind's.
static bool s_kinds;        // Whether the bridge knows of chats and incognito.
static char s_words[110];
static Fx s_slide_fx;
static int s_slide = 1000;
static bool s_sliding[ROWS];
static const char *s_before[ROWS];

// A chat has no folder and nothing to ask about, and an older bridge can't offer everything.
static bool offered(int choice) {
  bool chat = s_choice[KIND].at == CHAT;
  return choice == KIND || choice == PRIVATE ? s_kinds : choice == MODE ? !chat && s_choice[MODE].count : choice == FOLDER ? !chat : true;
}
static uint16_t row_count(MenuLayer *menu, uint16_t section, void *context) {
  int n = 0;
  for (int i = 0; i < ROWS; i++) n += offered(i);
  return n;
}
// The choice in a row.
static int what(int row) {
  int i = 0;
  while (i < ROWS - 1 && (!offered(i) || row-- > 0)) i++;
  return i;
}
static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) { return index->row == SAY ? FIT(76, 60, 46) : FIT(76, 62, 46); }
static int16_t heading_height(MenuLayer *menu, uint16_t section, void *context) { return HEADING; }
static void draw_heading(GContext *ctx, const Layer *cell, uint16_t section, void *context) { menu_heading(ctx, cell, '+', "New session"); }

static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  GRect b = layer_get_bounds(cell);
  int row = what(index->row), aside = menu_aside(index->row);
  if (row == SAY) {
    menu_words(ctx, cell, 'm', "Say what to do", "", aside, 0);
    menu_line(ctx, cell);
    return;
  }
  bool lit = menu_cell_layer_is_highlighted(cell);
  Choice *c = &s_choice[row];
  GColor color = lit ? g_look.on_accent : g_look.fore, dim = lit ? g_look.on_accent : g_look.accent, back = lit ? g_look.accent : g_look.back;
  // What it is.
  static const char icons[] = {0, 0, 'M', 'g', 's', 'h', 'f'};
  static const char *const names[] = {"", "Session", "Model", "Effort", "Permissions", "Incognito", "Folder"};
  GFont small = fonts_get_system_font(FONT_SMALL_BOLD), big = fonts_get_system_font(FONT_BODY_BOLD);
  int side = FIT(36, 8, 6), r = FIT(7, 7, 5), y = FIT(4, 2, 0);
  GSize size = graphics_text_layout_get_content_size(names[row], small, GRect(0, 0, 100, 24), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
  int x = FIT((b.size.w - size.w - 2 * r - 6) / 2, side, side) + aside;
  icon_draw(ctx, row != KIND ? icons[row] : c->at == CHAT ? 'b' : '$', GPoint(x + r, y + FIT(13, 13, 10)), r, dim, back, 0);
  graphics_context_set_text_color(ctx, dim);
  graphics_draw_text(ctx, names[row], small, GRect(x + 2 * r + 6, y, size.w + 4, 24), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
  // What it is set to. The old one leaves to the left as the new one comes from the right.
  int from = s_sliding[row] ? s_slide : 1000;
  GRect value = GRect(side + aside, y + FIT(20, 21, 15), b.size.w - 2 * side - FIT(0, LEVELS_WIDTH + 10, LEVELS_WIDTH + 10), FIT(30, 30, 22));
  graphics_context_set_text_color(ctx, color);
  if (from < 1000) {
    GRect old = value;
    old.origin.x -= b.size.w * from / 1000;
    graphics_draw_text(ctx, s_before[row], big, old, GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
    value.origin.x += b.size.w * (1000 - from) / 1000;
  }
  graphics_draw_text(ctx, c->name[c->at], big, value, GTextOverflowModeTrailingEllipsis, TEXT_ALIGN, NULL);
  if (row == EFFORT) {
    icon_levels(ctx, GPoint(FIT(b.size.w / 2 + LEVELS_WIDTH / 2, b.size.w - side, b.size.w - side) + aside, FIT(y + 60, b.size.h / 2 + 4, b.size.h / 2 + 3)), c->at + 1, color, lit ? g_look.on_accent : g_look.dim);
  } else if (c->count > 1) {
    // Which of how many.
    int gap = FIT(10, 8, 7), left = FIT((b.size.w - (c->count - 1) * gap) / 2, b.size.w - side - (c->count - 1) * gap - 2, b.size.w - side - (c->count - 1) * gap - 2) + aside;
    for (int i = 0; i < c->count; i++) {
      GPoint dot = GPoint(left + i * gap, FIT(y + 60, y + 13, y + 10));
      graphics_context_set_fill_color(ctx, dim);
      if (i == c->at) graphics_fill_circle(ctx, dot, 3);
      else graphics_fill_circle(ctx, dot, 1);
    }
  }
  menu_line(ctx, cell);
}

static void on_slide(int p) {
  s_slide = p;
  if (s_menu) layer_mark_dirty(menu_layer_get_layer(s_menu));
}

static void change(int row, int to) {
  Choice *c = &s_choice[row];
  if (to == c->at) return;
  s_before[row] = c->name[c->at];
  s_sliding[row] = true;
  c->at = to;
}

static void start(const char *text) {
  static char all[700], with[48];
  bool chat = s_choice[KIND].at == CHAT, private = s_choice[PRIVATE].at;
  Choice *c = s_choice;
  snprintf(all, sizeof(all), "%d\x1f%d\x1f%d\x1f%d\x1f%d\x1f%d\x1f%s", c[MODEL].at, c[EFFORT].at, c[FOLDER].at, chat, private, c[MODE].at, text);
  if (private || chat) snprintf(with, sizeof(with), "%s · %s", private ? "Incognito" : "Chat", c[MODEL].name[c[MODEL].at]);
  else snprintf(with, sizeof(with), "%s · %s", c[MODEL].name[c[MODEL].at], c[EFFORT].name[c[EFFORT].at]);
  send_window_push("start", "", all, text, with, true, menu_chosen_y(s_menu, row_count, row_height, heading_height));
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  int row = what(index->row);
  if (!s_data.count) return;
  if (row == SAY) {
    dictate(start);
    return;
  }
  Choice *c = &s_choice[row];
  if (c->count < 2) return;
  memset(s_sliding, 0, sizeof(s_sliding));
  change(row, (c->at + 1) % c->count);
  // Each kind comes with its model, and each model with the effort that goes with it.
  if (row == MODEL) s_model[s_choice[KIND].at] = c->at;
  if (row == KIND) {
    change(MODEL, s_model[c->at]);
    menu_layer_reload_data(s_menu);
  }
  if (row == KIND || row == MODEL) change(EFFORT, s_effort[s_choice[MODEL].at]);
  if (row == EFFORT) s_effort[s_choice[MODEL].at] = c->at;
  fx_start(&s_slide_fx, 170, EaseOut, on_slide, NULL);
}

static void say(const char *text) {
  snprintf(s_words, sizeof(s_words), "%s", text);
  text_layer_set_text(s_said, s_words);
  text_layer_set_text_color(s_said, GColorWhite);
  window_set_background_color(s_window, ERROR_RED);
}

void start_window_data(const char *data, const char *error) {
  if (!s_window || s_data.count) return;
  star_show(s_star, false);
  table_parse(&s_data, data);
  memset(s_choice, 0, sizeof(s_choice));
  for (int i = 1; i < s_data.count; i++) {
    const char **c = s_data.cell[i];
    Choice *to = &s_choice[c[0][0] == 'm' ? MODEL : c[0][0] == 'e' ? EFFORT : c[0][0] == 'p' ? MODE : FOLDER];
    if (to->count == MOST) continue;
    if (c[0][0] == 'm') s_effort[to->count] = atoi(c[2]);
    to->name[to->count++] = c[1];
  }
  if (error || !s_choice[MODEL].count || !s_choice[EFFORT].count || !s_choice[FOLDER].count) {
    table_free(&s_data);
    say(error ? error : "Nothing to choose from");
    return;
  }
  for (int i = 0; i < s_choice[MODEL].count; i++) {
    if (s_effort[i] < 0 || s_effort[i] >= s_choice[EFFORT].count) s_effort[i] = 0;
  }
  s_choice[KIND] = (Choice){.name = {"Claude Code", "Claude chat"}, .count = 2};
  s_choice[PRIVATE] = (Choice){.name = {"Off", "On"}, .count = 2};
  s_kinds = s_data.cell[0][3][0] == '1';
  int folder = atoi(s_data.cell[0][1]), mode = atoi(s_data.cell[0][4]);
  if (mode > 0 && mode < s_choice[MODE].count) s_choice[MODE].at = mode;
  for (int i = 0; i < 2; i++) {
    int model = atoi(s_data.cell[0][i * 2]);
    s_model[i] = model > 0 && model < s_choice[MODEL].count ? model : 0;
  }
  s_choice[MODEL].at = s_model[CODE];
  if (folder > 0 && folder < s_choice[FOLDER].count) s_choice[FOLDER].at = folder;
  s_choice[EFFORT].at = s_effort[s_choice[MODEL].at];
  menu_layer_reload_data(s_menu);
  layer_set_hidden(menu_layer_get_layer(s_menu), false);
  menu_enter(s_menu);
}

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_bounds(root);
  s_menu = menu_layer_create(b);
  menu_layer_set_callbacks(s_menu, NULL, (MenuLayerCallbacks){
    .get_num_rows = row_count, .get_cell_height = row_height, .draw_row = draw_row, .select_click = on_select,
    .get_header_height = heading_height, .draw_header = draw_heading});
  menu_look(s_menu, g_look.accent, g_look.on_accent);
  menu_layer_set_click_config_onto_window(s_menu, window);
  layer_set_hidden(menu_layer_get_layer(s_menu), true);  // Until there's something to choose.
  layer_add_child(root, menu_layer_get_layer(s_menu));
  s_said = text_layer_create(GRect(EDGE, b.size.h / 4, b.size.w - 2 * EDGE, b.size.h * 3 / 4));
  text_layer_set_font(s_said, fonts_get_system_font(FONT_BODY_BOLD));
  text_layer_set_text_alignment(s_said, GTextAlignmentCenter);
  text_layer_set_background_color(s_said, GColorClear);
  layer_add_child(root, text_layer_get_layer(s_said));
  s_star = star_create(b);
  layer_add_child(root, s_star);
  star_show(s_star, true);
}

static void unload(Window *window) {
  dictate_stop();
  fx_stop(&s_slide_fx);
  s_slide = 1000;
  menu_leave(s_menu);
  star_destroy(s_star);
  text_layer_destroy(s_said);
  menu_layer_destroy(s_menu);
  s_menu = NULL;
  table_free(&s_data);
  window_destroy(window);
  s_window = NULL;
}

void start_window_push(void) {
  if (s_window) return;
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .unload = unload});
  window_set_background_color(s_window, g_look.back);
  window_stack_push(s_window, true);
  comm_request("new", "", NULL);
}

void start_window_remove(void) {
  if (s_window) window_stack_remove(s_window, false);
}
