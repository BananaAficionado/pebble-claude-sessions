#pragma once
#include "beat.h"
#include "comm.h"
#include "fx.h"
#include "icons.h"
#include "sizes.h"

typedef struct {
  GColor back, fore, dim, line, accent, on_accent;
} Look;
extern Look g_look;
void look_init(void);
void look_set(bool dark);
#define ERROR_RED GColorDarkCandyAppleRed
#define YES_GREEN GColorDarkGreen

// What a session is doing: "needs", "asks", "working", "waiting" or "done".
GColor state_color(const char *state);
const char *state_name(const char *state);
char state_icon(const char *state);
// "4:05", or "1h 20m" once the seconds stop mattering.
void time_text(char *out, size_t size, int seconds);

// Menus share these. A row's line is left out under the highlight, where the colour already divides.
void menu_look(MenuLayer *menu, GColor highlight, GColor on_highlight);
void menu_line(GContext *ctx, const Layer *cell);
void menu_heading(GContext *ctx, const Layer *cell, char icon, const char *text);
#define HEADING FIT(34, 26, 20)
// A symbol (or 0) and a name in the middle of a row, with small print under it (or "").
void menu_words(GContext *ctx, const Layer *cell, char icon, const char *text, const char *under, int aside, int ms);
// Where the middle of the chosen row is on the screen, for what grows out of it. Takes the menu's own callbacks.
int menu_chosen_y(MenuLayer *menu, uint16_t (*rows)(MenuLayer *, uint16_t, void *), int16_t (*height)(MenuLayer *, MenuIndex *, void *),
                  int16_t (*heading)(MenuLayer *, uint16_t, void *));
// Slides rows in one after another. Give it the row's place and it says how far aside to draw it.
void menu_enter(MenuLayer *menu);
int menu_aside(int row);
void menu_leave(MenuLayer *menu);  // Before it's destroyed.

// A page of sections to scroll through, under a bar with a title. One at a time, so each window makes its own when it
// appears and drops it when it goes.
typedef struct {
  char kind, icon;  // As in comm.h.
  const char *label, *text;
  int value;
} Section;
#define MAX_SECTIONS MAX_ROWS

typedef struct Reader Reader;
Reader *reader_create(Window *window, void (*on_select)(void));
void reader_destroy(Reader *reader);
// The text must stay where it is for as long as it's shown. `hint` draws an arrow beside the select button.
void reader_show(Reader *reader, const char *title, const char *subtitle, char icon, GColor bar, const Section *sections, int count, bool hint, bool to_top);
// The time, tokens and how full it is, above the sections. The time goes on by itself while it's running.
void reader_meter(Reader *reader, int seconds, bool running, const char *tokens, const char *full);
// Fills in sections from a table's rows.
int reader_sections(const Table *table, int from, Section *out);
// Says one thing in the middle instead. NULL text shows that it's on its way.
void reader_say(Reader *reader, const char *text, bool failed);
void reader_appear(Reader *reader);
void reader_disappear(Reader *reader);

// A turning star on a layer of its own, while something is on its way.
Layer *star_create(GRect frame);
void star_show(Layer *layer, bool shown);
void star_destroy(Layer *layer);

void session_window_push(const char *id, const char *title, const char *state);
void session_window_data(const char *id, const char *data, const char *error);
void session_window_replies(const char *id, const char *data);
bool session_window_open(void);
void session_window_remove(void);

// Something waiting for an answer. Empty data means nothing is.
void ask_window_data(const char *data, bool wanted);
void ask_window_remove(void);

void start_window_push(void);
void start_window_data(const char *data, const char *error);
void start_window_remove(void);

void usage_window_push(void);
void usage_window_data(const char *data, const char *error);

// Ways to answer, and what else can be done with a session: `rows` are the phone's "replies". `can` says if it can be replied to.
void reply_menu_push(const char *id, const char *to, Table *rows, bool can);
void reply_menu_reload(void);
void reply_menu_remove(void);
// How much it asks: `count` of those rows, from the first.
void mode_menu_push(const char *id, const Table *rows, int first, int count);
void mode_menu_remove(void);
// Starts listening. The words go to `done` unless there were none.
void dictate(void (*done)(const char *text));
void dictate_stop(void);

// Sends something, and shows how that went. With `confirm`, shows the words and waits for select first.
// `cmd` picks its colour and what it says. It grows out of `from_y`, the middle of the row that was chosen.
void send_window_push(const char *cmd, const char *id, const char *text, const char *shown, const char *to, bool confirm, int from_y);
void send_window_result(uint32_t seq, const char *id, const char *data, const char *error);
bool send_window_open(void);
