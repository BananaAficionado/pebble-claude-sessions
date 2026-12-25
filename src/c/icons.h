#pragma once
#include <pebble.h>

// Symbols, drawn rather than stored, so they fit any size and colour. By letter:
//   v tick in a disc      o working on it (a ring with dots)   - still to do (a dashed ring)
//   V tick   X cross      ! needs you      ? asks              * working (a turning star)    p waiting
//   t time   d tokens     g usage          c calendar          = a summary                   b said
//   m microphone          s permission     > sending           $ a command                   l a list
//   + new    M model      f folder     h incognito (a hat and glasses)
// `r` is half its width and height. `back` is what it's drawn on. `ms` moves those that move.
void icon_draw(GContext *ctx, char kind, GPoint c, int r, GColor color, GColor back, int ms);

// A tick or cross that draws itself as p goes from 0 to 1000.
void icon_tick(GContext *ctx, GPoint c, int r, GColor color, int width, int p);
void icon_cross(GContext *ctx, GPoint c, int r, GColor color, int width, int p);

// Five bars, the first `level` of them filled.
#define LEVELS_WIDTH 33
void icon_levels(GContext *ctx, GPoint right_middle, int level, GColor color, GColor dim);
