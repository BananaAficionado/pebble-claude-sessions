#include "ui.h"
#include "touch.h"

// Shows what is about to go, sends it once select is pressed, and says how that went. The chosen row grows into the
// screen, the words gather into a bubble that flies off, and a tick draws itself.

static Window *s_window;
static Layer *s_layer;
static char s_cmd[12], s_id[ID_SIZE], s_opened[ID_SIZE], s_title[72], s_shown[600], s_result[110];
static char *s_text;
static uint32_t s_seq;
static bool s_settled;  // The request on the screen underneath needs nothing more.
static AppTimer *s_timer, *s_wait_timer;
static enum { ASKING, SENDING, FLYING, SENT, FAILED } s_state;
static bool ending(void) { return !strcmp(s_cmd, "end"); }
static bool aside(void) { return !strcmp(s_cmd, "side"); }
static bool changing(void) { return !strcmp(s_cmd, "mode"); }
static bool s_bare;  // A decision: no words to send, so it only waits.
static GColor s_color, s_ink;

static Fx s_grow_fx, s_fx;
static int s_from_y, s_grow, s_bubble, s_fly, s_end;
static int s_since, s_waited, s_cost;
static GFont s_font;
static GRect s_box;

#define ROW FIT(68, 62, 46)
#define TITLE_Y FIT(24, 5, 3)
#define BUTTON_HEIGHT FIT(36, 34, 28)
#define BUTTON_WIDTH FIT(108, 108, 88)
static GRect button(GRect b) { return GRect((b.size.w - BUTTON_WIDTH) / 2, b.size.h - BUTTON_HEIGHT - FIT(20, 8, 5), BUTTON_WIDTH, BUTTON_HEIGHT); }

// Finds the words' font and box. Too slow to do for every frame.
static void fit_words(GRect b) {
  const char *const fonts[] = {FONT_NAME, FONT_BODY, FONT_SMALL};
  int top = TITLE_Y + FIT(30, 28, 20), most = button(b).origin.y - top - 14, width = b.size.w - FIT(68, 40, 28);
  GSize size = GSizeZero;
  for (int i = 0; i < 3; i++) {
    s_font = fonts_get_system_font(fonts[i]);
    size = graphics_text_layout_get_content_size(s_shown, s_font, GRect(0, 0, width, 2000), GTextOverflowModeWordWrap, GTextAlignmentCenter);
    if (size.h <= most) break;
  }
  if (size.h > most) size.h = most;
  s_box = GRect((b.size.w - width) / 2, top + (most - size.h) / 2, width, size.h + 4);
}

static void next_frame(void *unused) {
  s_wait_timer = NULL;
  int now = fx_clock();
  s_waited += now - s_since;
  s_since = now;
  layer_mark_dirty(s_layer);
  if (s_state == SENDING) s_wait_timer = app_timer_register(FX_FRAME_MS(s_cost), next_frame, NULL);
}

static void draw_end(GContext *ctx, GRect b) {
  bool sent = s_state == SENT;
  GPoint middle = grect_center_point(&b);
  graphics_context_set_fill_color(ctx, sent ? YES_GREEN : ERROR_RED);
  graphics_fill_circle(ctx, middle, fx_mix(0, FIT(b.size.w * 6 / 10, 154, 113), s_end));
  if (s_end < 350) return;
  int p = (s_end - 350) * 1000 / 650, r = FIT(28, 26, 20);
  GFont font = fonts_get_system_font(sent ? FONT_NAME : FONT_BODY_BOLD);
  GRect box = GRect(EDGE, 0, b.size.w - 2 * EDGE, b.size.h - 2 * r - 50);
  GSize size = graphics_text_layout_get_content_size(s_result, font, box, GTextOverflowModeWordWrap, GTextAlignmentCenter);
  int top = (b.size.h - size.h - 2 * r - 6) / 2;
  if (sent) icon_tick(ctx, GPoint(middle.x, top + r), r, GColorWhite, FIT(7, 7, 5), p);
  else icon_cross(ctx, GPoint(middle.x, top + r), r, GColorWhite, FIT(7, 7, 5), p);
  graphics_context_set_text_color(ctx, GColorWhite);
  box.origin.y = top + 2 * r + 2 + fx_mix(26, 0, p);
  box.size.h = size.h + 6;
  graphics_draw_text(ctx, s_result, font, box, GTextOverflowModeWordWrap, GTextAlignmentCenter, NULL);
}

static void draw_title(GContext *ctx, GRect b, int rise) {
  GFont font = fonts_get_system_font(FONT_SMALL_BOLD);
  int r = FIT(7, 7, 5), side = FIT(56, 6, 4), y = TITLE_Y - rise;
  GSize size = graphics_text_layout_get_content_size(s_title, font, GRect(0, 0, b.size.w - 2 * side - 2 * r - 6, 22), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft);
  int x = (b.size.w - size.w - 2 * r - 6) / 2;
  icon_draw(ctx, !strcmp(s_cmd, "start") ? '+' : s_bare || changing() ? 's' : ending() ? 'h' : 'b', GPoint(x + r, y + FIT(13, 13, 10)), r, s_ink, s_color, 0);
  graphics_context_set_text_color(ctx, s_ink);
  graphics_draw_text(ctx, s_title, font, GRect(x + 2 * r + 6, y, size.w + 4, 22), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
  graphics_context_set_fill_color(ctx, s_ink);
  graphics_fill_rect(ctx, GRect((b.size.w - s_grow * FIT(120, 180, 130) / 1000) / 2, y + FIT(25, 25, 18), s_grow * FIT(120, 180, 130) / 1000, 1), 0, GCornerNone);
}

static void draw_frame(GContext *ctx, GRect b) {
  graphics_context_set_fill_color(ctx, g_look.back);
  graphics_fill_rect(ctx, b, 0, GCornerNone);
  int band = fx_mix(ROW, b.size.h, s_grow), centre = fx_mix(s_from_y, b.size.h / 2, s_grow), asides = fx_mix(70, 0, s_grow);
  graphics_context_set_fill_color(ctx, s_color);
  graphics_fill_rect(ctx, GRect(0, centre - band / 2, b.size.w, band), 0, GCornerNone);
  if (s_state == SENT || s_state == FAILED) {
    draw_end(ctx, b);
    return;
  }
  if (s_state != FLYING) draw_title(ctx, b, asides);
  if (s_state != FLYING && !s_bare) {
    GRect send = button(b);
    send.origin.y += asides + s_bubble * 70 / 1000;
    graphics_context_set_fill_color(ctx, s_ink);
    graphics_fill_rect(ctx, send, BUTTON_HEIGHT / 2, GCornersAll);
    const char *does = !strcmp(s_cmd, "start") ? "Start" : ending() ? "End" : aside() ? "Ask" : "Send";
    GFont font = fonts_get_system_font(FONT_BODY_BOLD);
    int r = FIT(8, 8, 6), wide = graphics_text_layout_get_content_size(does, font, send, GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft).w;
    int x = send.origin.x + (BUTTON_WIDTH - wide - 2 * r - 7) / 2;
    icon_draw(ctx, ending() ? 'X' : '>', GPoint(x + r, send.origin.y + BUTTON_HEIGHT / 2), r, s_color, s_ink, 0);
    graphics_context_set_text_color(ctx, s_color);
    graphics_draw_text(ctx, does, font, GRect(x + 2 * r + 7, send.origin.y + FIT(1, 0, 1), wide + 4, BUTTON_HEIGHT), GTextOverflowModeTrailingEllipsis, GTextAlignmentLeft, NULL);
  }
  GRect box = s_box;
  box.origin.y += centre - b.size.h / 2;
  // Winds up by sinking a little, then shoots off the top, stretching as it speeds up.
  int up = 0, stretch = 0;
  if (s_fly > 0 && s_fly < 280) {
    up = -16 * s_fly / 280;
  } else if (s_fly >= 280) {
    int p = (s_fly - 280) * 1000 / 720;
    p = p * p / 1000;
    up = fx_mix(-16, b.size.h, p);
    stretch = fx_mix(0, 90, p);
  }
  if (s_bubble >= 1000 && s_fly < 280) up += sin_lookup(TRIG_MAX_ANGLE * (s_waited % 1400) / 1400) * 4 / TRIG_MAX_RATIO * (280 - s_fly) / 280;
  box.origin.y -= up;
  if (s_bubble > 0) {
    int grow = fx_mix(-20, 0, s_bubble);
    GRect bubble = GRect(box.origin.x - 10 - grow, box.origin.y - 4 - grow, box.size.w + 20 + 2 * grow, box.size.h + 14 + 2 * grow + stretch);
    graphics_context_set_fill_color(ctx, s_ink);
    graphics_fill_rect(ctx, bubble, 14, GCornersAll);
    if (stretch) {
      graphics_context_set_stroke_color(ctx, s_ink);
      graphics_context_set_stroke_width(ctx, 3);
      for (int i = -2; i <= 2; i++) {
        int x = b.size.w / 2 + i * b.size.w / 8, top = bubble.origin.y + bubble.size.h + 14 + (i & 1) * 16;
        graphics_draw_line(ctx, GPoint(x, top), GPoint(x, top + stretch - (i & 1) * 12));
      }
    }
  }
  graphics_context_set_text_color(ctx, s_bubble > 400 ? s_color : s_ink);
  graphics_draw_text(ctx, s_shown, s_font, box, GTextOverflowModeTrailingEllipsis, GTextAlignmentCenter, NULL);
  if (s_state == SENDING && s_grow >= 1000 && (s_bare || s_bubble >= 1000)) {
    GRect send = button(b);
    icon_draw(ctx, '*', grect_center_point(&send), FIT(16, 15, 12), s_ink, s_color, s_waited);
  }
}

static void draw(Layer *layer, GContext *ctx) {
  int now = fx_clock();
  draw_frame(ctx, layer_get_bounds(layer));
  s_cost = (fx_clock() - now) * FX_SLOW;
}

static void step(int *value, int p) {
  *value = p;
  layer_mark_dirty(s_layer);
}
static void on_grow(int p) { step(&s_grow, p); }
static void on_bubble(int p) { step(&s_bubble, p); }
static void on_fly(int p) { step(&s_fly, p); }
static void on_end(int p) { step(&s_end, p); }

static void finish(void *unused) {
  s_timer = NULL;
  mode_menu_remove();
  reply_menu_remove();
  if (aside()) {
    // On to the answer, in place of the session it's about.
    session_window_remove();
    window_stack_remove(s_window, false);
    session_window_push(s_opened, s_shown, "working");
    return;
  }
  if (!strcmp(s_cmd, "start")) start_window_remove();
  if (ending()) session_window_remove();
  if (s_settled) ask_window_remove();
  window_stack_pop(true);
}

static void end(void) {
  bool sent = s_state != FAILED;
  if (sent) {
    s_state = SENT;
    vibes_short_pulse();
    s_timer = app_timer_register(900 * FX_SLOW, finish, NULL);
  } else {
    vibes_long_pulse();
  }
  fx_start(&s_fx, 280, EaseOut, on_end, NULL);
}

static void fail(const char *why) {
  s_state = FAILED;
  snprintf(s_result, sizeof(s_result), "%s", why);
  end();
}

static void send(void) {
  if (s_state != ASKING) return;
  s_state = SENDING;
  s_seq = comm_request(s_cmd, s_id, s_text);
  if (!s_seq) {
    fail("Not sent. Try again.");
    return;
  }
  if (!s_bare) {
    fx_stop(&s_grow_fx);
    s_grow = 1000;
    fx_start(&s_fx, 180, EaseOutBack, on_bubble, NULL);
  }
  s_since = fx_clock();
  s_waited = 0;
  next_frame(NULL);
}

void send_window_result(uint32_t seq, const char *id, const char *data, const char *error) {
  if (!s_window || s_state != SENDING || seq != s_seq) return;
  snprintf(s_opened, sizeof(s_opened), "%s", id);
  s_settled = !error && !strcmp(data, "done");
  fx_stop(&s_grow_fx);
  s_grow = 1000;
  if (error) {
    fail(error);
    return;
  }
  snprintf(s_result, sizeof(s_result), "%s", s_bare ? (!strcmp(s_text, "deny") ? "Denied" : !strcmp(s_text, "auto") ? "Allowed, now auto" : "Allowed")
           : !strcmp(data, "queued") ? "Goes when this turn ends" : !strcmp(data, "next") ? "Changes when you next allow something" : changing() ? "Changed" : aside() ? "Asked"
           : !strcmp(s_cmd, "start") ? "Started" : ending() ? "Ended" : "Sent");
  if (s_bare) {
    end();
    return;
  }
  s_state = FLYING;
  s_bubble = 1000;
  fx_start(&s_fx, 320, Linear, on_fly, end);
}

static void on_select(ClickRecognizerRef recognizer, void *context) {
  if (s_state == FAILED) window_stack_pop(true);
  else send();
}
static void clicks(void *context) { window_single_click_subscribe(BUTTON_ID_SELECT, on_select); }

// Only the button sends, so a second tap on a row can't.
static void on_tap(GPoint at) {
  GRect target = grect_inset(button(layer_get_bounds(s_layer)), GEdgeInsets(-10, -30, -24, -30));
  if (s_state == FAILED) window_stack_pop(true);
  else if (s_grow >= 1000 && grect_contains_point(&target, &at)) send();
}

static void appear(Window *window) { taps_start(on_tap); }
static void disappear(Window *window) { taps_stop(); }

static void load(Window *window) {
  Layer *root = window_get_root_layer(window);
  s_layer = layer_create(layer_get_bounds(root));
  layer_set_update_proc(s_layer, draw);
  layer_add_child(root, s_layer);
  fit_words(layer_get_bounds(root));
}

static void unload(Window *window) {
  if (s_timer) app_timer_cancel(s_timer);
  if (s_wait_timer) app_timer_cancel(s_wait_timer);
  s_timer = s_wait_timer = NULL;
  fx_stop(&s_grow_fx);
  fx_stop(&s_fx);
  layer_destroy(s_layer);
  free(s_text);
  s_text = NULL;
  window_destroy(window);
  s_window = NULL;
  // Whatever came meanwhile was put off: see ask_window_data.
  comm_request("state", "", NULL);
}

bool send_window_open(void) { return s_window; }

void send_window_push(const char *cmd, const char *id, const char *text, const char *shown, const char *to, bool confirm, int from_y) {
  if (s_window) return;
  s_text = malloc(strlen(text) + 1);
  if (!s_text) return;
  strcpy(s_text, text);
  snprintf(s_cmd, sizeof(s_cmd), "%s", cmd);
  snprintf(s_id, sizeof(s_id), "%s", id);
  snprintf(s_shown, sizeof(s_shown), "%s", shown);
  s_bare = !strcmp(cmd, "decide");
  snprintf(s_title, sizeof(s_title), s_bare || ending() || aside() || changing() || !strcmp(cmd, "start") ? "%s" : "To %s", to);
  s_color = s_bare ? (strcmp(text, "deny") ? YES_GREEN : ERROR_RED) : ending() ? ERROR_RED : g_look.accent;
  s_ink = s_bare || ending() ? GColorWhite : g_look.on_accent;
  s_from_y = from_y;
  s_grow = s_bubble = s_fly = s_end = 0;
  s_state = ASKING;
  s_settled = false;
  s_window = window_create();
  window_set_click_config_provider(s_window, clicks);
  window_set_window_handlers(s_window, (WindowHandlers){.load = load, .appear = appear, .disappear = disappear, .unload = unload});
  // Not slid in, as it grows out of the row.
  window_stack_push(s_window, false);
  fx_start(&s_grow_fx, 200, EaseOut, on_grow, NULL);
  if (!confirm) send();
}
