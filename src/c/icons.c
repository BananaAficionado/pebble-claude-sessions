#include "icons.h"
#include "fx.h"

static GPoint at(GPoint c, int r, int x, int y) { return GPoint(c.x + x * r / 8, c.y + y * r / 8); }  // In eighths.

static void line(GContext *ctx, GPoint c, int r, int x1, int y1, int x2, int y2) { graphics_draw_line(ctx, at(c, r, x1, y1), at(c, r, x2, y2)); }

static void ring(GContext *ctx, GPoint c, int r, int width, GColor color, GColor back) {
  graphics_context_set_fill_color(ctx, color);
  graphics_fill_circle(ctx, c, r);
  graphics_context_set_fill_color(ctx, back);
  graphics_fill_circle(ctx, c, r - width);
  graphics_context_set_fill_color(ctx, color);
}

static void box(GContext *ctx, GPoint c, int r, int x, int y, int w, int h, int corner) {
  graphics_fill_rect(ctx, GRect(c.x + x * r / 8, c.y + y * r / 8, w * r / 8, h * r / 8), corner, corner ? GCornersAll : GCornerNone);
}

static GPoint around(GPoint c, int r, int angle) {
  return GPoint(c.x + sin_lookup(angle) * r / TRIG_MAX_RATIO, c.y - cos_lookup(angle) * r / TRIG_MAX_RATIO);
}

void icon_tick(GContext *ctx, GPoint c, int r, GColor color, int width, int p) {
  GPoint a = at(c, r, -5, 0), b = at(c, r, -2, 4), d = at(c, r, 5, -4);
  int first = p < 350 ? p * 1000 / 350 : 1000, second = p < 350 ? 0 : (p - 350) * 1000 / 650;
  graphics_context_set_stroke_color(ctx, color);
  graphics_context_set_stroke_width(ctx, width);
  graphics_draw_line(ctx, a, GPoint(fx_mix(a.x, b.x, first), fx_mix(a.y, b.y, first)));
  if (second) graphics_draw_line(ctx, b, GPoint(fx_mix(b.x, d.x, second), fx_mix(b.y, d.y, second)));
}

void icon_cross(GContext *ctx, GPoint c, int r, GColor color, int width, int p) {
  int first = p < 500 ? p * 2 : 1000, second = p < 500 ? 0 : (p - 500) * 2;
  GPoint a = at(c, r, -4, -4), b = at(c, r, 4, 4), d = at(c, r, 4, -4), e = at(c, r, -4, 4);
  graphics_context_set_stroke_color(ctx, color);
  graphics_context_set_stroke_width(ctx, width);
  graphics_draw_line(ctx, a, GPoint(fx_mix(a.x, b.x, first), fx_mix(a.y, b.y, first)));
  if (second) graphics_draw_line(ctx, d, GPoint(fx_mix(d.x, e.x, second), fx_mix(d.y, e.y, second)));
}

void icon_levels(GContext *ctx, GPoint right, int level, GColor color, GColor dim) {
  for (int i = 0; i < 5; i++) {
    int height = 6 + i * 3;
    graphics_context_set_fill_color(ctx, i < level ? color : dim);
    GRect bar = GRect(right.x - LEVELS_WIDTH + i * 7, right.y + 9 - height, 5, height);
    if (i < level) graphics_fill_rect(ctx, bar, 1, GCornersAll);
    else graphics_fill_rect(ctx, GRect(bar.origin.x, right.y + 7, 5, 2), 0, GCornerNone);
  }
}

void icon_draw(GContext *ctx, char kind, GPoint c, int r, GColor color, GColor back, int ms) {
  int thick = r >= 14 ? 5 : r >= 7 ? 3 : 1, thin = r >= 14 ? 3 : 2;
  graphics_context_set_fill_color(ctx, color);
  graphics_context_set_stroke_color(ctx, color);
  graphics_context_set_stroke_width(ctx, thick);
  switch (kind) {
    case 'v':
      graphics_fill_circle(ctx, c, r);
      icon_tick(ctx, c, r * 3 / 4, back, r >= 14 ? 5 : 3, 1000);
      break;
    case 'V': icon_tick(ctx, c, r, color, thick, 1000); break;
    case 'X': icon_cross(ctx, c, r, color, thick, 1000); break;
    case 'o':
      ring(ctx, c, r, thin, color, back);
      for (int i = 0; i < 3; i++) {
        // Each dot swells in its turn.
        int turn = (ms / 180 + 3 - i) % 4;
        graphics_fill_circle(ctx, GPoint(c.x + (i - 1) * (r + 1) / 2, c.y - (turn == 0)), 1);
      }
      break;
    case '-':
      for (int i = 0; i < 8; i++) {
        int from = TRIG_MAX_ANGLE * i / 8;
        graphics_fill_radial(ctx, GRect(c.x - r, c.y - r, 2 * r + 1, 2 * r + 1), GOvalScaleModeFitCircle, thin, from, from + TRIG_MAX_ANGLE / 14);
      }
      break;
    case '!':
      box(ctx, c, r, -1, -7, 3, 9, 1);
      box(ctx, c, r, -1, 4, 3, 3, 1);
      break;
    case '?':
      graphics_fill_radial(ctx, GRect(c.x - r / 2, c.y - r * 7 / 8, r + 1, r + 1), GOvalScaleModeFitCircle, thin, -TRIG_MAX_ANGLE / 4, TRIG_MAX_ANGLE * 3 / 8);
      box(ctx, c, r, -1, 0, 2, 3, 0);
      box(ctx, c, r, -1, 5, 3, 3, 1);
      break;
    case '*':
      graphics_context_set_stroke_width(ctx, r >= 14 ? 4 : r >= 9 ? 2 : 1);
      for (int i = 0; i < 8; i++) {
        int angle = TRIG_MAX_ANGLE * i / 8 + TRIG_MAX_ANGLE / 8 * (ms % 1600) / 1600;
        // The rays reach out and draw back, one after another.
        int reach = r * 7 / 8 + r * sin_lookup(TRIG_MAX_ANGLE * ((ms + i * 300) % 1200) / 1200) / TRIG_MAX_RATIO / 6;
        graphics_draw_line(ctx, around(c, r * 3 / 8, angle), around(c, reach, angle));
      }
      break;
    case 'p':
      box(ctx, c, r, -5, -6, 4, 12, 1);
      box(ctx, c, r, 2, -6, 4, 12, 1);
      break;
    case 't':
      ring(ctx, c, r, thin, color, back);
      graphics_context_set_stroke_width(ctx, r >= 14 ? 3 : 1);
      line(ctx, c, r, 0, 0, 0, -5);
      line(ctx, c, r, 0, 0, 3, 2);
      break;
    case 'd':  // Written out, line by line.
      line(ctx, c, r, 0, -7, 0, 4);
      line(ctx, c, r, -4, 1, 0, 5);
      line(ctx, c, r, 4, 1, 0, 5);
      break;
    case 'g':
      graphics_fill_radial(ctx, GRect(c.x - r, c.y - r + 2, 2 * r + 1, 2 * r + 1), GOvalScaleModeFitCircle, thin, -TRIG_MAX_ANGLE * 3 / 8, TRIG_MAX_ANGLE * 3 / 8);
      line(ctx, c, r, 0, 2, 3, -3);
      break;
    case 'c':
      box(ctx, c, r, -7, -6, 14, 14, 2);
      graphics_context_set_fill_color(ctx, back);
      box(ctx, c, r, -5, -1, 10, 7, 0);
      break;
    case '=':
      box(ctx, c, r, -7, -6, 14, 2, 0);
      box(ctx, c, r, -7, -1, 14, 2, 0);
      box(ctx, c, r, -7, 4, 9, 2, 0);
      break;
    case 'l':
      for (int y = -6; y <= 4; y += 5) {
        box(ctx, c, r, -7, y, 3, 2, 0);
        box(ctx, c, r, -2, y, 9, 2, 0);
      }
      break;
    case 'b':
      box(ctx, c, r, -8, -7, 16, 11, r / 3);
      for (int i = 0; i < 4; i++) line(ctx, c, r, -4 + i, 3, -5, 7);
      break;
    case 'm':
      box(ctx, c, r, -2, -8, 5, 9, r / 4);
      graphics_fill_radial(ctx, GRect(c.x - r * 5 / 8, c.y - r * 6 / 8, r * 10 / 8 + 1, r * 10 / 8 + 1), GOvalScaleModeFitCircle, thin, TRIG_MAX_ANGLE / 4, TRIG_MAX_ANGLE * 3 / 4);
      box(ctx, c, r, -1, 3, 2, 4, 0);
      box(ctx, c, r, -4, 6, 8, 2, 0);
      break;
    case 's': {
      GPoint points[] = {at(c, r, 0, -8), at(c, r, 7, -5), at(c, r, 6, 2), at(c, r, 0, 8), at(c, r, -6, 2), at(c, r, -7, -5)};
      GPathInfo info = {ARRAY_LENGTH(points), points};
      GPath *path = gpath_create(&info);
      if (!path) break;
      gpath_draw_filled(ctx, path);
      gpath_destroy(path);
      graphics_context_set_fill_color(ctx, back);
      box(ctx, c, r, -1, -4, 2, 6, 0);
      box(ctx, c, r, -1, 3, 2, 2, 0);
      break;
    }
    case '>': {
      GPoint points[] = {at(c, r, -7, -7), at(c, r, 8, 0), at(c, r, -7, 7), at(c, r, -4, 0)};
      GPathInfo info = {ARRAY_LENGTH(points), points};
      GPath *path = gpath_create(&info);
      if (!path) break;
      gpath_draw_filled(ctx, path);
      gpath_destroy(path);
      break;
    }
    case '$':
      line(ctx, c, r, -6, -5, -1, 0);
      line(ctx, c, r, -1, 0, -6, 5);
      box(ctx, c, r, 1, 4, 7, 2, 0);
      break;
    case '+':
      line(ctx, c, r, 0, -6, 0, 6);
      line(ctx, c, r, -6, 0, 6, 0);
      break;
    case 'M':  // A chip.
      box(ctx, c, r, -5, -5, 11, 11, 2);
      for (int i = -3; i <= 3; i += 3) {
        box(ctx, c, r, i, -8, 1 + (r < 8), 16, 0);
        box(ctx, c, r, -8, i, 16, 1 + (r < 8), 0);
      }
      graphics_context_set_fill_color(ctx, back);
      box(ctx, c, r, -2, -2, 5, 5, 0);
      break;
    case 'h':
      box(ctx, c, r, -4, -8, 9, 6, r / 4);
      box(ctx, c, r, -8, -3, 17, 2, 0);
      graphics_fill_circle(ctx, at(c, r, -4, 4), r * 3 / 8);
      graphics_fill_circle(ctx, at(c, r, 4, 4), r * 3 / 8);
      box(ctx, c, r, -2, 3, 4, 1 + (r < 8), 0);
      break;
    case 'f':
      box(ctx, c, r, -8, -6, 7, 4, 1);
      box(ctx, c, r, -8, -4, 16, 10, 2);
      break;
  }
}
