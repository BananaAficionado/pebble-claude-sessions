#include "ui.h"

// How much a session asks. The phone sends only those it can be changed to from here.

static Window *s_window;
static MenuLayer *s_menu;
static char s_id[ID_SIZE];
static const Table *s_rows;
static int s_first, s_count;

static const char **at(int row) { return s_rows->cell[s_first + row]; }
static bool current(int row) { return at(row)[4][0] == '1'; }

static uint16_t row_count(MenuLayer *menu, uint16_t section, void *context) { return s_count; }
static int16_t row_height(MenuLayer *menu, MenuIndex *index, void *context) { return FIT(72, 68, 54); }
static int16_t heading_height(MenuLayer *menu, uint16_t section, void *context) { return HEADING; }
static void draw_heading(GContext *ctx, const Layer *cell, uint16_t section, void *context) { menu_heading(ctx, cell, 's', "Permissions"); }
static void draw_row(GContext *ctx, const Layer *cell, MenuIndex *index, void *context) {
  menu_words(ctx, cell, current(index->row) ? 'V' : 0, at(index->row)[1], at(index->row)[2], menu_aside(index->row), 0);
  menu_line(ctx, cell);
}

static void on_select(MenuLayer *menu, MenuIndex *index, void *context) {
  if (current(index->row)) window_stack_pop(true);
  else send_window_push("mode", s_id, at(index->row)[3], at(index->row)[1], "Permissions", false, menu_chosen_y(menu, row_count, row_height, heading_height));
}

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  s_menu = menu_layer_create(layer_get_bounds(root));
  menu_layer_set_callbacks(s_menu, NULL, (MenuLayerCallbacks){
    .get_num_rows = row_count, .get_cell_height = row_height, .draw_row = draw_row, .select_click = on_select,
    .get_header_height = heading_height, .draw_header = draw_heading});
  menu_look(s_menu, g_look.accent, g_look.on_accent);
  menu_layer_set_click_config_onto_window(s_menu, window);
  layer_add_child(root, menu_layer_get_layer(s_menu));
  for (int i = 0; i < s_count; i++) {
    if (current(i)) menu_layer_set_selected_index(s_menu, MenuIndex(0, i), MenuRowAlignCenter, false);
  }
  menu_enter(s_menu);
}

static void unload(Window *window) {
  menu_leave(s_menu);
  menu_layer_destroy(s_menu);
  window_destroy(window);
  s_window = NULL;
}

void mode_menu_push(const char *id, const Table *rows, int first, int count) {
  if (s_window || !count) return;
  s_rows = rows;
  s_first = first;
  s_count = count;
  snprintf(s_id, sizeof(s_id), "%s", id);
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .unload = unload});
  window_set_background_color(s_window, g_look.back);
  window_stack_push(s_window, true);
}

void mode_menu_remove(void) {
  if (s_window) window_stack_remove(s_window, false);
}
