#pragma once
#include <pebble.h>

// An answer from the phone: rows of text fields.
//   sessions: id, state, title, line, age, can reply, step, seconds, running
//   session:  first state, title, age, can reply, seconds, running, tokens written, how full; then sections
//   usage:    sections
//             A section is its kind (t text, s step, p percent), symbol (icons.h), label, text, and value: a step's 2 done, 1 now
//             or 0 to do, or a percentage
//   replies:  1 for Claude's own suggestion, 0 for one that suits anything or 2 to end it, text
//   ask:      id, session, "permission" or "question", session's name, title, detail, letters not shown, number, how many,
//             several may be chosen, from a subagent, options split by \x1d, each a label, \n and what it means
//   new:      first the model and folder to begin with, a chat's model, and 1 if there are chats and incognito; then m or e or f, a model, effort or folder, and a model's effort
//   result:   how it went, for the request with that number
//   look:     1 for dark
#define MAX_ROWS 30
#define MAX_FIELDS 12
#define ID_SIZE 40

typedef struct {
  char *buffer;
  int count;
  const char *(*cell)[MAX_FIELDS];  // As many rows as there are. Missing fields are "".
} Table;

void table_parse(Table *table, const char *data);
void table_free(Table *table);

typedef void (*CommHandler)(const char *cmd, uint32_t seq, const char *id, const char *data, const char *error);

void comm_init(CommHandler handler);
// Queues a request and returns its number, or 0 if it can't be sent.
uint32_t comm_request(const char *cmd, const char *id, const char *text);
