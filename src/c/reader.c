#include "ui.h"
#include "touch.h"

#define BAR FIT(68, 54, 42)
#define SIDE FIT(30, 8, 6)
#define GAP FIT(14, 12, 10)
#define LABEL FIT(26, 26, 21)
#define METER FIT(52, 48, 38)
#define STEP_ICON FIT(8, 8, 6)
#define STEP_INDENT FIT(26, 26, 20)
#define STEP_SIDE FIT(40, 8, 6)  // Round screens would cut off the symbols.
#define HINT_ROOM FIT(0, 12, 11)  // So that text never runs under the arrow.

struct Reader {
  ScrollLayer *scroll;
  Layer *content, *bar, *hint, *star;
  TextLayer *said;
  void (*on_select)(void);
  char title[128], subtitle[40], words[128];
  char icon;
  GColor color, old_color;
  Section sections[MAX_SECTIONS];
  GRect box[MAX_SECTIONS];
  int count;
  bool failed;
  // The meter.
  bool metered, running;
  time_t began;
  int seconds;
  char tokens[12], full[12];
  Window *window;
};

static Reader *s_now;    // The one on the screen, for taps and drawing.
static Reader *s_moving;  // The one the animations belong to, which is made before the last one goes.
static Fx s_enter_fx, s_bar_fx, s_done_fx;
static int s_enter = 1000, s_bar = 1000, s_done = 1000;
static uint32_t s_just_done;  // Which steps have been ticked since they were last drawn, a bit each.

static GFont text_font(void) { return fonts_get_system_font(FONT_BODY); }
static GFont step_font(bool now) { return fonts_get_system_font(now ? FONT_SMALL_BOLD : FONT_SMALL); }

static void redraw(void) {
  if (!s_now) return;
  layer_mark_dirty(s_now->content);
  layer_mark_dirty(s_now->bar);
}
static void on_enter(int p) { s_enter = p; redraw(); }
static void on_bar(int p) { s_bar = p; redraw(); }
static void on_done(int p) { s_done = p; redraw(); }
static void done_done(void) { s_just_done = 0; }

// How far one thing on the page has come in, as they follow each other.
static int entered(int place) {
  if (s_enter >= 1000) return 1000;
  int p = (s_enter - (place > 5 ? 5 : place) * 90) * 1000 / 550;
  if (p <= 0) return 0;
  if (p >= 1000) return 1000;
  int left = 1000 - p;
  return 1000 - left * left / 1000 * left / 1000;
}

static int seconds_now(const Reader *r) { return r->running ? (int)(time(NULL) - r->began) : r->seconds; }

static void draw_line(GContext *ctx, int width, int y, int p) {
  int whole = width - 2 * FIT(44, 8, 6), now = whole * p / 1000;
  graphics_context_set_fill_color(ctx, g_look.line);
  graphics_fill_rect(ctx, GRect((width - now) / 2, y, now, FIT(2, 2, 1)), 0, GCornerNone);
}

static void draw_meter(GContext *ctx, const Reader *r, int width) {
  char time_now[16];
  time_text(time_now, sizeof(time_now), seconds_now(r));
  const char *value[] = {time_now, r->tokens, r->full}, *name[] = {"Time", "Tokens", "Context"};
  const char icon[] = {'t', 'd', 'g'};
  int count = r->tokens[0] ? r->full[0] ? 3 : 2 : 1, p = entered(0);
  int side = FIT(28, 4, 2), each = (width - 2 * side) / count, top = BAR + (1000 - p) * 30 / 1000;
  if (!p) return;
  GFont big = fonts_get_system_font(FONT_SMALL_BOLD), small = fonts_get_system_font(FONT_KEY_GOTHIC_14);
  for (int i = 0; i < count; i++) {
    int x = side + i * each, radius = FIT(7, 7, 5);
    GSize size = graphics_text_layout_get_content_size(value[i], big, GRect(0, 0, each, 24), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
    int whole = size.w + 2 * radius + 4, from = x + (each - whole) / 2;
    icon_draw(ctx, icon[i], GPoint(from + radius, top + FIT(18, 16, 13)), radius, g_look.accent, g_look.back, 0);
    graphics_context_set_text_color(ctx, g_look.fore);
    graphics_draw_text(ctx, value[i], big, GRect(from + 2 * radius + 4, top + FIT(6, 4, 4), size.w + 4, 24), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
    graphics_context_set_text_color(ctx, g_look.dim);
    graphics_draw_text(ctx, name[i], small, GRect(x, top + FIT(25, 23, 17), each, 18), GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
    if (i) {
      graphics_context_set_fill_color(ctx, g_look.line);
      graphics_fill_rect(ctx, GRect(x, top + 10, 1, METER - 18), 0, GCornerNone);
    }
  }
}

static void draw_step(GContext *ctx, const Reader *r, int i, GRect b) {
  const Section *s = &r->sections[i];
  GPoint c = GPoint(b.origin.x - STEP_INDENT + STEP_ICON + 1, b.origin.y + FIT(13, 13, 10));
  bool fresh = (s_just_done >> i & 1) && s_done < 1000;
  if (s->value == 2 && fresh) {
    // The disc springs up, then the tick draws itself.
    int grown = s_done > 500 ? 1000 : s_done * 2;
    graphics_context_set_fill_color(ctx, YES_GREEN);
    graphics_fill_circle(ctx, c, STEP_ICON * grown / 1000 + (grown > 600 && grown < 1000 ? 2 : 0));
    if (s_done > 500) icon_tick(ctx, c, STEP_ICON * 3 / 4, GColorWhite, 3, (s_done - 500) * 2);
  } else {
    icon_draw(ctx, s->value == 2 ? 'v' : s->value == 1 ? 'o' : '-', c, STEP_ICON, s->value == 1 ? g_look.accent : g_look.dim, g_look.back, g_beat);
  }
  graphics_context_set_text_color(ctx, s->value == 1 ? g_look.fore : g_look.dim);
  graphics_draw_text(ctx, s->text, step_font(s->value == 1), b, GTextOverflowModeWordWrap, GTextAlignmentLeft, NULL);
}

static void draw_content(Layer *layer, GContext *ctx) {
  Reader *r = *(Reader **)layer_get_data(layer);
  int width = layer_get_bounds(layer).size.w, place = 0;
  int top = -scroll_layer_get_content_offset(r->scroll).y, bottom = top + layer_get_bounds(scroll_layer_get_layer(r->scroll)).size.h;
  if (r->metered && r->count) {
    if (top < BAR + METER) draw_meter(ctx, r, width);
    place++;
  }
  for (int i = 0; i < r->count; i++) {
    const Section *s = &r->sections[i];
    GRect b = r->box[i];
    if (b.origin.y + b.size.h + 14 < top || b.origin.y - LABEL - GAP > bottom) continue;
    int p = entered(place++);
    if (!p) return;
    b.origin.y += (1000 - p) * 40 / 1000;
    if (s->label[0]) {
      if (i || r->metered) draw_line(ctx, width, b.origin.y - LABEL - GAP / 2, p);
      GFont font = fonts_get_system_font(FONT_SMALL_BOLD);
      int radius = FIT(7, 7, 5), indent = s->icon ? 2 * radius + 6 : 0, most = width - 2 * SIDE - indent;
      GSize size = graphics_text_layout_get_content_size(s->label, font, GRect(0, 0, most, 24), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
      int x = FIT((width - size.w - indent) / 2, SIDE, SIDE), y = b.origin.y - LABEL;
      if (s->icon) icon_draw(ctx, s->icon, GPoint(x + radius, y + FIT(13, 13, 10)), radius, g_look.accent, g_look.back, g_beat);
      graphics_context_set_text_color(ctx, g_look.accent);
      graphics_draw_text(ctx, s->label, font, GRect(x + indent, y, size.w + 4, 24), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
    }
    if (s->kind == 's') {
      draw_step(ctx, r, i, b);
      continue;
    }
    graphics_context_set_text_color(ctx, s->label[0] || s->icon ? g_look.fore : g_look.dim);
    graphics_draw_text(ctx, s->text, text_font(), b, GTextOverflowModeWordWrap, TEXT_ALIGN, NULL);
    if (s->kind == 'p') {
      int inset = FIT(24, 0, 0), percent = s->value > 100 ? 100 : s->value;
      GRect bar = GRect(b.origin.x + inset, b.origin.y + b.size.h + 2, b.size.w - 2 * inset, 10);
      graphics_context_set_fill_color(ctx, g_look.line);
      graphics_fill_rect(ctx, bar, 5, GCornersAll);
      bar.size.w = bar.size.w * percent / 100 * p / 1000;
      graphics_context_set_fill_color(ctx, percent >= 90 ? ERROR_RED : g_look.accent);
      if (bar.size.w > 0) graphics_fill_rect(ctx, bar, bar.size.w > 10 ? 5 : 0, GCornersAll);
    }
  }
}

static void draw_bar(Layer *layer, GContext *ctx) {
  Reader *r = *(Reader **)layer_get_data(layer);
  GRect b = layer_get_bounds(layer);
  graphics_context_set_fill_color(ctx, r->old_color);
  graphics_fill_rect(ctx, b, 0, GCornerNone);
  // A new colour spreads from the middle.
  int wide = b.size.w * s_bar / 1000;
  graphics_context_set_fill_color(ctx, r->color);
  graphics_fill_rect(ctx, GRect((b.size.w - wide) / 2, 0, wide, b.size.h), 0, GCornerNone);
  graphics_context_set_text_color(ctx, GColorWhite);
  graphics_draw_text(ctx, r->title, fonts_get_system_font(FONT_BODY_BOLD), GRect(FIT(38, 6, 4), FIT(30, 0, 1), b.size.w - 2 * FIT(38, 6, 4), 30),
                     GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
  char under[60], time_now[16];
  if (r->metered && r->running) {
    time_text(time_now, sizeof(time_now), seconds_now(r));
    snprintf(under, sizeof(under), "%s · %s", r->subtitle, time_now);
  } else {
    snprintf(under, sizeof(under), "%s", r->subtitle);
  }
  GFont font = fonts_get_system_font(FONT_SMALL_BOLD);
  int radius = FIT(7, 7, 6), indent = r->icon ? 2 * radius + 6 : 0, most = b.size.w - 2 * FIT(60, 4, 4) - indent, y = FIT(10, 27, 21);
  GSize size = graphics_text_layout_get_content_size(under, font, GRect(0, 0, most, 22), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
  int x = (b.size.w - size.w - indent) / 2;
  if (r->icon) icon_draw(ctx, r->icon, GPoint(x + radius, y + FIT(13, 13, 10)), radius * (s_bar < 1000 ? fx_mix(300, 1000, s_bar) : 1000) / 1000, GColorWhite, r->color, g_beat);
  graphics_draw_text(ctx, under, font, GRect(x + indent, y, size.w + 4, 22), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
}

static void draw_hint(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  int x = b.size.w + fx_mix(12, 0, s_enter), y = b.size.h / 2;
  graphics_context_set_fill_color(ctx, g_look.accent);
  graphics_fill_circle(ctx, GPoint(x + FIT(8, 4, 3), y), FIT(20, 16, 14));
  graphics_context_set_stroke_color(ctx, g_look.on_accent);
  graphics_context_set_stroke_width(ctx, 3);
  graphics_draw_line(ctx, GPoint(x - 7, y - 5), GPoint(x - 2, y));
  graphics_draw_line(ctx, GPoint(x - 7, y + 5), GPoint(x - 2, y));
}

static void chosen(void) {
  if (s_now && s_now->on_select && !layer_get_hidden(s_now->hint)) s_now->on_select();
}
static void on_select(ClickRecognizerRef recognizer, void *context) { chosen(); }
static void on_tap(GPoint at) { chosen(); }
static void clicks(void *context) { window_single_click_subscribe(BUTTON_ID_SELECT, on_select); }

static Layer *own_layer(Reader *r, GRect frame, LayerUpdateProc draw) {
  Layer *layer = layer_create_with_data(frame, sizeof(Reader *));
  *(Reader **)layer_get_data(layer) = r;
  layer_set_update_proc(layer, draw);
  return layer;
}

static void stop_moving(void) {
  fx_stop(&s_enter_fx);
  fx_stop(&s_bar_fx);
  fx_stop(&s_done_fx);
  s_enter = s_bar = s_done = 1000;
  s_just_done = 0;
}

Reader *reader_create(Window *window, void (*select)(void)) {
  Reader *r = calloc(1, sizeof(Reader));
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_bounds(root);
  r->window = window;
  r->on_select = select;
  r->color = r->old_color = g_look.accent;
  r->scroll = scroll_layer_create(b);
  scroll_layer_set_shadow_hidden(r->scroll, true);
  scroll_layer_set_callbacks(r->scroll, (ScrollLayerCallbacks){.click_config_provider = clicks, .content_offset_changed_handler = taps_scrolled});
  scroll_layer_set_click_config_onto_window(r->scroll, window);
  r->content = own_layer(r, b, draw_content);
  scroll_layer_add_child(r->scroll, r->content);
  layer_add_child(root, scroll_layer_get_layer(r->scroll));
  r->bar = own_layer(r, GRect(0, 0, b.size.w, BAR), draw_bar);
  layer_add_child(root, r->bar);
  r->hint = layer_create(GRect(b.size.w - 24, b.size.h / 2 - 24, 24, 48));
  layer_set_update_proc(r->hint, draw_hint);
  layer_set_hidden(r->hint, true);
  layer_add_child(root, r->hint);
  r->said = text_layer_create(GRect(EDGE, BAR + FIT(24, 20, 14), b.size.w - 2 * EDGE, b.size.h - BAR - 30));
  text_layer_set_font(r->said, text_font());
  text_layer_set_text_alignment(r->said, GTextAlignmentCenter);
  text_layer_set_background_color(r->said, GColorClear);
  layer_add_child(root, text_layer_get_layer(r->said));
  r->star = star_create(GRect(0, BAR, b.size.w, b.size.h - BAR - FIT(30, 0, 0)));
  layer_add_child(root, r->star);
  window_set_background_color(window, g_look.back);
  stop_moving();
  s_moving = r;
  return r;
}

void reader_destroy(Reader *r) {
  reader_disappear(r);
  star_destroy(r->star);
  text_layer_destroy(r->said);
  layer_destroy(r->hint);
  layer_destroy(r->bar);
  layer_destroy(r->content);
  scroll_layer_destroy(r->scroll);
  free(r);
}

void reader_meter(Reader *r, int seconds, bool running, const char *tokens, const char *full) {
  r->metered = seconds > 0 || running;
  r->running = running;
  r->seconds = seconds;
  r->began = time(NULL) - seconds;
  snprintf(r->tokens, sizeof(r->tokens), "%s", tokens);
  snprintf(r->full, sizeof(r->full), "%s", full);
}

int reader_sections(const Table *t, int from, Section *out) {
  int count = 0;
  for (int i = from; i < t->count && count < MAX_SECTIONS; i++) {
    const char **c = t->cell[i];
    out[count++] = (Section){c[0][0], c[1][0], c[2], c[3], atoi(c[4])};
  }
  return count;
}

static void keep_moving(Reader *r) {
  if (s_now != r) return;
  bool moves = r->metered && r->running && r->count;
  if (moves) beat_on(r->content);  // The whole window is drawn with it.
  else beat_off(r->content);
}

void reader_show(Reader *r, const char *title, const char *subtitle, char icon, GColor bar, const Section *sections, int count, bool hint, bool to_top) {
  star_show(r->star, false);
  layer_set_hidden(text_layer_get_layer(r->said), true);
  window_set_background_color(r->window, g_look.back);
  snprintf(r->title, sizeof(r->title), "%s", title);
  snprintf(r->subtitle, sizeof(r->subtitle), "%s", subtitle);
  bool first = !r->count && count;
  if (count > MAX_SECTIONS) count = MAX_SECTIONS;
  // Steps that were being worked on and now are done, if it's still the same list.
  uint32_t done = 0;
  static uint32_t s_open;  // Which steps weren't done last time.
  uint32_t open = 0;
  bool same = !first && count == r->count;
  for (int i = 0; i < count; i++) {
    if (sections[i].kind != 's') continue;
    if (sections[i].value != 2) open |= 1u << i;
    else if (same && (s_open >> i & 1)) done |= 1u << i;
  }
  s_open = open;
  if (!gcolor_equal(bar, r->color) || icon != r->icon) {
    r->old_color = r->icon ? r->color : bar;  // The first time, only its symbol moves.
    r->color = bar;
    r->icon = icon;
    if (s_moving == r) fx_start(&s_bar_fx, 260, EaseOut, on_bar, NULL);
  }
  r->count = count;
  int width = layer_get_bounds(window_get_root_layer(r->window)).size.w, y = BAR + (r->metered ? METER : FIT(6, 4, 2));
  for (int i = 0; i < count; i++) {
    const Section *s = &sections[i];
    r->sections[i] = *s;
    bool step = s->kind == 's';
    int left = step ? STEP_SIDE + STEP_INDENT : SIDE, wide = width - left - SIDE - (hint ? HINT_ROOM : 0);
    if (s->label[0]) y += (i || r->metered ? GAP : 0) + LABEL;
    GSize size = graphics_text_layout_get_content_size(s->text, step ? step_font(s->value == 1) : text_font(), GRect(0, 0, wide, 4000), GTextOverflowModeWordWrap, step ? GTextAlignmentLeft : TEXT_ALIGN);
    r->box[i] = GRect(left, y, wide, size.h + 6);
    y += size.h + (step ? FIT(8, 7, 5) : 4) + (s->kind == 'p' ? 12 : 0);
  }
  y += FIT(70, 14, 12);
  layer_set_frame(r->content, GRect(0, 0, width, y));
  scroll_layer_set_content_size(r->scroll, GSize(width, y));
  if (to_top) scroll_layer_set_content_offset(r->scroll, GPointZero, false);
  layer_set_hidden(r->hint, !hint);
  if (first && s_moving == r) fx_start(&s_enter_fx, 420, Linear, on_enter, NULL);
  if (done) {
    s_just_done = done;
    fx_start(&s_done_fx, 420, Linear, on_done, done_done);
  }
  beat_wake();
  keep_moving(r);
  layer_mark_dirty(r->content);
  layer_mark_dirty(r->bar);
}

void reader_say(Reader *r, const char *text, bool failed) {
  r->count = 0;
  keep_moving(r);
  layer_mark_dirty(r->content);
  layer_set_hidden(r->hint, true);
  snprintf(r->words, sizeof(r->words), "%s", text ? text : "");
  text_layer_set_text(r->said, r->words);
  text_layer_set_text_color(r->said, failed ? GColorWhite : g_look.fore);
  window_set_background_color(r->window, failed ? ERROR_RED : g_look.back);
  if (failed) {
    r->color = r->old_color = ERROR_RED;
    r->icon = '!';
    layer_mark_dirty(r->bar);
  }
  layer_set_hidden(text_layer_get_layer(r->said), false);
  star_show(r->star, !text);
}

void reader_appear(Reader *r) {
  s_now = s_moving = r;
  taps_start(on_tap);
  keep_moving(r);
}

void reader_disappear(Reader *r) {
  if (s_moving == r) {
    stop_moving();
    s_moving = NULL;
  }
  if (s_now != r) return;
  s_now = NULL;
  beat_off(r->content);
  taps_stop();
}

// The star.

typedef struct {
  AppTimer *timer;
  int ms;
} Star;

static void draw_star(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  int ms = ((Star *)layer_get_data(layer))->ms, big = b.size.h > 60 ? FIT(24, 20, 16) : 12;
  icon_draw(ctx, '*', grect_center_point(&b), ms < 200 ? big * ms / 200 : big, g_look.accent, g_look.back, ms);
}

static void star_turn(void *context) {
  Star *s = layer_get_data(context);
  s->ms += 50;
  layer_mark_dirty(context);
  s->timer = app_timer_register(50, star_turn, context);
}

Layer *star_create(GRect frame) {
  Layer *layer = layer_create_with_data(frame, sizeof(Star));
  memset(layer_get_data(layer), 0, sizeof(Star));
  layer_set_update_proc(layer, draw_star);
  layer_set_hidden(layer, true);
  return layer;
}

void star_show(Layer *layer, bool shown) {
  Star *s = layer_get_data(layer);
  layer_set_hidden(layer, !shown);
  if (shown == !!s->timer) return;
  if (shown) {
    s->ms = 0;
    star_turn(layer);
  } else {
    app_timer_cancel(s->timer);
    s->timer = NULL;
  }
}

void star_destroy(Layer *layer) {
  star_show(layer, false);
  layer_destroy(layer);
}
