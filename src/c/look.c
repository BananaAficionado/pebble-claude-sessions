#include "ui.h"

#define KEY_DARK 1

Look g_look;

void look_init(void) { look_set(persist_read_bool(KEY_DARK)); }

void look_set(bool dark) {
  if (persist_read_bool(KEY_DARK) != dark) persist_write_bool(KEY_DARK, dark);
  g_look = (Look){
    .back = dark ? GColorBlack : GColorWhite,
    .fore = dark ? GColorWhite : GColorBlack,
    .dim = dark ? GColorLightGray : GColorDarkGray,
    .line = dark ? GColorDarkGray : GColorLightGray,
    .accent = dark ? GColorRajah : GColorWindsorTan,
    .on_accent = dark ? GColorBlack : GColorWhite,
  };
}

GColor state_color(const char *state) {
  if (!strcmp(state, "needs")) return GColorDarkCandyAppleRed;
  if (!strcmp(state, "asks") || !strcmp(state, "waiting")) return GColorWindsorTan;
  if (!strcmp(state, "working")) return GColorCobaltBlue;
  return GColorDarkGreen;
}

const char *state_name(const char *state) {
  if (!strcmp(state, "needs")) return "Needs you";
  if (!strcmp(state, "asks")) return "Asks you";
  if (!strcmp(state, "waiting")) return "Waiting";
  if (!strcmp(state, "working")) return "Working";
  return "Finished";
}

char state_icon(const char *state) {
  if (!strcmp(state, "needs")) return '!';
  if (!strcmp(state, "asks")) return '?';
  if (!strcmp(state, "waiting")) return 'p';
  if (!strcmp(state, "working")) return '*';
  return 'V';
}

void time_text(char *out, size_t size, int seconds) {
  if (seconds < 0) seconds = 0;
  if (seconds < 3600) snprintf(out, size, "%d:%02d", seconds / 60, seconds % 60);
  else if (seconds < 86400) snprintf(out, size, "%dh %dm", seconds / 3600, seconds / 60 % 60);
  else snprintf(out, size, "%dd %dh", seconds / 86400, seconds / 3600 % 24);
}

// What the menus share.

static GColor s_under, s_over;  // The highlight, and what is written on it, of the menu on the screen.

void menu_look(MenuLayer *menu, GColor highlight, GColor on_highlight) {
  s_under = highlight;
  s_over = on_highlight;
  menu_layer_set_normal_colors(menu, g_look.back, g_look.fore);
  menu_layer_set_highlight_colors(menu, highlight, on_highlight);
}

void menu_line(GContext *ctx, const Layer *cell) {
  if (menu_cell_layer_is_highlighted(cell)) return;
  GRect b = layer_get_bounds(cell);
  graphics_context_set_fill_color(ctx, g_look.line);
  graphics_fill_rect(ctx, GRect(FIT(44, 8, 6), b.size.h - 1, b.size.w - 2 * FIT(44, 8, 6), 1), 0, GCornerNone);
}

void menu_heading(GContext *ctx, const Layer *cell, char icon, const char *text) {
  GRect b = layer_get_bounds(cell);
  graphics_context_set_fill_color(ctx, g_look.back);
  graphics_fill_rect(ctx, b, 0, GCornerNone);
  GFont font = fonts_get_system_font(FONT_SMALL_BOLD);
  int r = FIT(7, 7, 5), height = FIT(20, 20, 16);
  GSize size = graphics_text_layout_get_content_size(text, font, GRect(0, 0, b.size.w, height + 4), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
  int x = FIT((b.size.w - size.w - 20) / 2, 8, 6), middle = b.size.h / 2 + FIT(2, 1, 1);
  icon_draw(ctx, icon, GPoint(x + r, middle), r, g_look.accent, g_look.back, 400);
  graphics_context_set_text_color(ctx, g_look.accent);
  graphics_draw_text(ctx, text, font, GRect(x + 2 * r + 6, middle - height / 2 - FIT(3, 3, 2), size.w + 4, height + 4), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
}

void menu_words(GContext *ctx, const Layer *cell, char icon, const char *text, const char *under, int aside, int ms) {
  GRect b = layer_get_bounds(cell);
  bool lit = menu_cell_layer_is_highlighted(cell);
  GColor color = lit ? s_over : g_look.fore;
  GFont font = fonts_get_system_font(FONT_BODY_BOLD), small = fonts_get_system_font(FONT_SMALL);
  int r = FIT(10, 9, 7), indent = icon ? 2 * r + 8 : 0, side = FIT(28, 8, 6), width = b.size.w - 2 * side;
  int most = b.size.h - (under[0] ? FIT(24, 22, 17) : 0) - 4;
  GSize size = graphics_text_layout_get_content_size(text, font, GRect(0, 0, width - indent, most), GTextOverflowModeTrailingEllipsis, icon ? GTextAlignmentLeft : GTextAlignmentCenter);
  int extra = under[0] ? FIT(20, 19, 15) : 0, y = (b.size.h - size.h - extra) / 2 - 4, x = (b.size.w - size.w - indent) / 2 + aside;
  if (icon) icon_draw(ctx, icon, GPoint(x + r, y + size.h / 2 + FIT(4, 4, 3)), r, lit ? color : g_look.accent, lit ? s_under : g_look.back, ms);
  graphics_context_set_text_color(ctx, color);
  graphics_draw_text(ctx, text, font, GRect(x + indent, y, size.w + 2, size.h + 4), GTextOverflowModeTrailingEllipsis, icon ? GTextAlignmentLeft : GTextAlignmentCenter, NULL);
  if (!extra) return;
  graphics_context_set_text_color(ctx, lit ? color : g_look.dim);
  graphics_draw_text(ctx, under, small, GRect(side + aside, y + size.h + 1, width, extra + 4), GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
}

int menu_chosen_y(MenuLayer *menu, uint16_t (*rows)(MenuLayer *, uint16_t, void *), int16_t (*height)(MenuLayer *, MenuIndex *, void *),
                  int16_t (*heading)(MenuLayer *, uint16_t, void *)) {
#ifdef PBL_ROUND
  return layer_get_bounds(menu_layer_get_layer(menu)).size.h / 2;  // Where round watches keep it.
#endif
  MenuIndex chosen = menu_layer_get_selected_index(menu);
  int y = scroll_layer_get_content_offset(menu_layer_get_scroll_layer(menu)).y;
  for (int s = 0; s <= chosen.section; s++) {
    if (heading) y += heading(menu, s, NULL);
    int count = s == chosen.section ? chosen.row : rows(menu, s, NULL);
    for (int r = 0; r < count; r++) y += height(menu, &MenuIndex(s, r), NULL);
  }
  return y + height(menu, &chosen, NULL) / 2;
}

static Fx s_enter;
static MenuLayer *s_entering;
static int s_entered = 1000;

static void on_enter(int p) {
  s_entered = p;
  if (s_entering) layer_mark_dirty(menu_layer_get_layer(s_entering));
}

void menu_enter(MenuLayer *menu) {
  s_entering = menu;
  fx_start(&s_enter, 300, Linear, on_enter, NULL);
}

int menu_aside(int row) {
  if (s_entered >= 1000) return 0;
  int p = (s_entered - (row > 4 ? 4 : row) * 110) * 1000 / 560;
  if (p <= 0) return 400;  // Off the screen.
  if (p >= 1000) return 0;
  int left = 1000 - p;
  return 200 * (left * left / 1000 * left / 1000) / 1000;
}

void menu_leave(MenuLayer *menu) {
  if (s_entering != menu) return;
  fx_stop(&s_enter);
  s_entering = NULL;
  s_entered = 1000;
}
