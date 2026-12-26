// Asks the bridge on the computer, and packs each answer into one message for the watch.
// Rows are separated by \x1e and fields by \x1f; src/c/comm.h lists the fields.
var secure = require('./secure');

var UNREACHABLE = "Can't reach your computer. Is it awake, and Tailscale on?";
var ROW = '\x1e', FIELD = '\x1f', OPTION = '\x1d';
var MAX_BYTES = 6000;
var WAIT = 20;  // Seconds the bridge holds on for something new.

function stored(name, otherwise) {
  try { return JSON.parse(localStorage.getItem(name)) || otherwise; } catch (e) { return otherwise; }
}
function settings() { return stored('settings', {}); }
function save(changes) {
  var all = settings();
  for (var k in changes) all[k] = changes[k];
  localStorage.setItem('settings', JSON.stringify(all));
}
function isPaired() { return !!settings().url && secure.validKey(settings().key); }

// Every request goes through here, so nothing leaves the phone unencrypted.
function request(body, timeout, done) {
  var s = settings();
  if (!isPaired()) return done('Not paired yet. Follow the steps in its settings.');
  var sealed = secure.seal(s.key, body);
  var xhr = new XMLHttpRequest();
  var finished = false;
  function finish(error, data) {
    if (finished) return;
    finished = true;
    clearTimeout(limit);
    done(error, data);
  }
  // The Pebble app on an iPhone ignores xhr.timeout.
  var limit = setTimeout(function () {
    finish(UNREACHABLE);
    try { xhr.abort(); } catch (e) {}
  }, timeout);
  xhr.open('POST', s.url + '/v1');
  xhr.setRequestHeader('Content-Type', 'text/plain');
  xhr.onload = function () {
    if (xhr.status === 403) return finish("Your computer refused the key. Pair again, and check this phone's clock.");
    if (xhr.status !== 200) return finish('Bridge error ' + xhr.status);
    var answer;
    try {
      answer = secure.open(s.key, xhr.responseText, sealed.nonce);
    } catch (e) {
      return finish("That answer isn't from your computer");
    }
    if (answer.status === 200) finish(null, answer.body);
    else finish(answer.body.error);
  };
  xhr.onerror = function () { finish(UNREACHABLE); };
  try { xhr.send(sealed.wire); } catch (e) { xhr.onerror(); }
}

// iOS pauses the Pebble app when nothing is happening, and drops its connections. The next request may find that out, so
// one that fails at once is tried again. Only for asking: act() has its own way, as those must count once.
function ask(body, timeout, done) {
  var tries = 0;
  (function attempt() {
    var began = Date.now();
    request(JSON.parse(JSON.stringify(body)), timeout, function (error, data) {
      if (error === UNREACHABLE && Date.now() - began < 5000 && ++tries < 3) return setTimeout(attempt, 400);
      done(error, data);
    });
  })();
}

function clean(text, max) {
  text = String(text === undefined || text === null ? '' : text).replace(/[\x00-\x09\x0b-\x1f]/g, ' ').trim();
  var chars = Array.from(text);
  return chars.length > max ? chars.slice(0, max - 1).join('') + '…' : text;
}
function bytes(text) { return unescape(encodeURIComponent(text)).length; }
function pack(rows) {
  rows = rows.map(function (r) { return r.join(FIELD); });
  while (rows.length && bytes(rows.join(ROW)) > MAX_BYTES) rows.pop();
  return rows.join(ROW);
}
function ago(ts) {
  var s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return 'now';
  if (s < 3600) return Math.floor(s / 60) + 'm';
  if (s < 86400) return Math.floor(s / 3600) + 'h';
  return Math.floor(s / 86400) + 'd';
}
function count(n) {
  if (n < 1000) return String(n);
  if (n < 1e6) return Math.round(n / 1000) + 'k';
  return (n / 1e6).toFixed(1) + 'M';
}

var queue = [];
function send(message) {
  queue.push({ message: message, tries: 0 });
  if (queue.length === 1) next();
}
function next() {
  if (!queue.length) return;
  var item = queue[0];
  function advance() { queue.shift(); next(); }
  Pebble.sendAppMessage(item.message, advance, function () {
    if (++item.tries < 3) setTimeout(next, 300 * item.tries);
    else advance();
  });
}
function tell(cmd, seq, id, error, data) {
  var message = { CMD: cmd, SEQ: seq, ID: id };
  if (error) message.ERROR = clean(error, 100);
  else message.DATA = data;
  send(message);
}

// The first screen, and whatever is waiting for an answer.
var last = null;       // What the bridge last said.
var open = null;       // The session being read on the watch.
var openShown = '', repliesShown = '';
var askShown = '';
var following = false;

function askRow(a) {
  return pack([[a.id, a.session, a.kind, clean(a.name, 40), clean(a.title, 400), clean(a.detail, 1500), String(a.hidden || 0),
                String(a.number || 0), String(a.total || 0), a.many || a.easier ? '1' : '0', a.helper ? '1' : '0',
                (a.options || []).map(function (o) { return clean(o.label, 80) + '\n' + clean(o.about, 80).replace(/\n/g, ' '); }).join(OPTION)]]);
}

function showAsk(a, wanted) {
  var row = a ? askRow(a) : '';
  if (row === askShown && !wanted) return;
  askShown = row;
  tell('ask', wanted ? 1 : 0, a ? a.session : '', null, row);
}

function showSessions(now) {
  tell('sessions', 0, '', null, pack(now.sessions.slice(0, 14).map(function (s) {
    return [s.id, s.state, clean(s.title, 90), clean((s.side ? 'Side chat · ' : s.private ? 'Incognito · ' : s.chat ? 'Chat · ' : '') + s.line, 90).replace(/\n/g, ' '), ago(s.at), s.canReply ? '1' : '0',
            s.step[1] && s.running ? s.step[0] + '/' + s.step[1] : '', String(s.seconds || 0), s.running ? '1' : '0'];
  })));
}

function finishedOne(before, now) {
  return before && now.sessions.some(function (s) {
    return (s.state === 'done' || s.state === 'asks') && before.sessions.some(function (b) { return b.id === s.id && b.state === 'working'; });
  });
}

function follow() {
  if (following) return;
  following = true;
  var lost = 0;
  (function again() {
    var wait = last && !lost ? WAIT : 0;
    request({ op: 'state', seen: last ? last.mark : '', wait: wait }, (wait + 10) * 1000, function (error, now) {
      // The one left waiting is what a pause breaks, so the watch only hears of it if asking again fails too.
      if (error === UNREACHABLE && ++lost < 3) return setTimeout(again, 400);
      lost = 0;
      if (error) {
        last = null;
        askShown = '';
        tell('sessions', 0, '', error);
        return setTimeout(again, 5000);
      }
      var fresh = !last || last.mark !== now.mark;
      if (finishedOne(last, now)) send({ CMD: 'buzz', SEQ: 0, ID: '' });
      last = now;
      showSessions(now);  // Also when nothing is new, for the times.
      showAsk(now.asks[0]);
      if (fresh && open) showSession(open, true);
      setTimeout(again, 200);
    });
  })();
}

// Long text as several rows, so the watch only has to draw those on the screen.
function pieces(text, most) {
  var out = [], now = '';
  text.split('\n').forEach(function (line) {
    while (line.length > most) {
      var at = line.lastIndexOf(' ', most);
      if (at < most / 2) at = most;
      if (now) { out.push(now); now = ''; }
      out.push(line.slice(0, at));
      line = line.slice(at).trim();
    }
    if (now && now.length + line.length > most) { out.push(now); now = ''; }
    now = now ? now + '\n' + line : line;
  });
  if (now.trim()) out.push(now);
  return out;
}

// The steps around the one being worked on, when there are too many for the watch.
var MOST_STEPS = 12;
function stepRows(steps) {
  var at = 0;
  steps.forEach(function (s, i) { if (s[1] === 'in_progress') at = i; else if (!at && s[1] === 'completed' && i === steps.length - 1) at = i; });
  var from = Math.max(0, Math.min(at - 4, steps.length - MOST_STEPS));
  var done = steps.filter(function (s) { return s[1] === 'completed'; }).length;
  return steps.slice(from, from + MOST_STEPS).map(function (s, i) {
    return ['s', 'l', i ? '' : 'Steps · ' + done + ' of ' + steps.length + ' done', clean(s[0], 90).replace(/\n/g, ' '), s[1] === 'completed' ? '2' : s[1] === 'in_progress' ? '1' : '0'];
  });
}

// How much a session does before it asks. These are Claude Code's modes, by its names: what the watch calls each, and what it means.
var MODES = { auto: ['Auto', 'A safety check decides'], acceptEdits: ['Accept edits', 'Asks before commands'], manual: ['Ask me', 'Before each step'],
              own: ["Computer's choice", ''], plan: ['Plan'], dontAsk: ["Doesn't ask"], bypassPermissions: ['No checks'] };
function modeName(mode) { return (MODES[mode] || [mode])[0]; }

var againTimer = null;
function showSession(id, quietly) {
  clearTimeout(againTimer);
  ask({ op: 'session', id: id }, 20000, function (error, s) {
    if (open !== id) return;
    if (error) return quietly ? null : tell('session', 0, id, error);
    // Sooner when a summary is on its way, and now and then while tokens are being spent.
    clearTimeout(againTimer);
    if (s.coming || s.running) againTimer = setTimeout(function () { if (open === id) showSession(id, true); }, s.coming ? 2500 : 12000);
    var full = s.tokens && s.window ? Math.min(100, Math.round(100 * s.tokens / s.window)) + '%' : s.tokens ? count(s.tokens) : '';
    var rows = [[s.state, clean(s.title, 60), ago(s.at), s.canReply ? '1' : '0', String(s.seconds || 0), s.running ? '1' : '0', s.wrote ? count(s.wrote) : '', full]];
    // What it is, its symbol, a heading, the text, and a step's state.
    function add(icon, label, text) { if (text) rows.push(['t', icon, label, text, '']); }
    add('?', 'Claude asks', clean(s.ask, 300));
    var steps = stepRows(s.steps || []), working = s.state === 'working';
    if (working) add('*', 'Right now', clean(s.activity || (steps.length ? '' : 'Thinking'), 200));
    var by = s.by === 'start' ? (s.coming ? 'Summary on its way' : s.message ? 'How it starts' : 'Claude said') : (working ? 'In short' : 'Summary') + (s.by === 'Claude' ? '' : ' · ' + clean(s.by, 20));
    if (!working) add('=', by, clean(s.summary, 700));
    rows = rows.concat(steps);
    if (working) add('=', by, clean(s.summary, 700));
    add('b', 'You said', clean(s.prompt, 200));
    if (s.queued) add('>', 'On its way', s.queued + (s.queued === 1 ? ' reply goes' : ' replies go') + ' when this turn ends');
    if (!s.canReply) add('!', "Can't reply yet", 'Send this session one message on your computer first.');
    if (s.message) {
      pieces(clean(s.message, 3000), 450).slice(0, 7).forEach(function (p, i) { rows.push(['t', 'b', i ? '' : 'Full message', p, '']); });
      if (s.cut) rows.push(['t', '', '', '(' + count(s.cut) + ' more letters are on your computer.)', '']);
    }
    if (s.mode) add('s', 'Permissions', modeName(s.mode) + (s.then ? '. ' + modeName(s.then) + ' once you next allow something.' : s.desktop ? '. Started in the Claude app, so change it there.' : ''));
    if (s.side) add('b', 'Side chat', 'A copy of ' + clean(s.side, 60) + '. It can look things up but change nothing, and nothing here reaches that session. It goes when you end it, or after an hour without a message.');
    else if (s.private) add('h', 'Incognito', 'Kept only in memory, and gone when you end it or after an hour without a message.');
    var data = pack(rows), replies = pack((s.canReply ? s.offers.slice(0, 4) : []).map(function (o) { return ['1', clean(o, 100)]; })
      .concat((s.canReply ? s.general : []).map(function (g) { return ['0', clean(g, 100)]; }))
      .concat(s.canSide ? [['3']] : [])
      .concat((s.modes || []).map(function (m) { return ['4', modeName(m), MODES[m][1], m, m === s.mode ? '1' : '0']; }))
      .concat(s.private ? [['2', 'End and forget']] : []));
    // The watch counts the seconds itself.
    var shown = JSON.stringify([rows[0].slice(0, 2), rows[0].slice(3, 4), rows[0].slice(5), rows.slice(1), replies]);
    if (quietly && shown === openShown) return;
    openShown = shown;
    // Only when they differ, as the watch may be showing them.
    if (replies !== repliesShown) tell('replies', 0, id, null, replies);
    repliesShown = replies;
    tell('session', 0, id, null, data);
  });
}

// Starting a session. The choices begin at what the settings say, and the bridge knows what's usual.
var MODEL_NAMES = { fable: 'Fable', opus: 'Opus', sonnet: 'Sonnet', haiku: 'Haiku' };
var EFFORT_NAMES = { low: 'Low', medium: 'Medium', high: 'High', xhigh: 'Extra high', max: 'Max' };
var choices = null, modes = [];

// The setting for what a session may do. It used to be "ask" or "own".
function modeSetting() { return settings().asks === 'ask' ? 'manual' : settings().asks || 'auto'; }

// What each kind of session starts with, until the settings say otherwise.
var FIRST_MODEL = { model: 'opus', chatModel: 'sonnet' };

function startingPoint(o, s, before) {
  function pick(how, last, computer, usual, all, first) {
    var wanted = how === 'last' ? last : how === 'computer' ? computer : how === 'usual' ? usual : how;
    return [wanted, first, usual].filter(function (w) { return all.indexOf(w) >= 0; })[0];
  }
  function model(kind) {
    return o.models.indexOf(pick(s[kind] || FIRST_MODEL[kind], before[kind], o.computer.model, o.usual.model, o.models, FIRST_MODEL[kind]));
  }
  var efforts = {};
  o.models.forEach(function (m) { efforts[m] = pick(s.effort || 'usual', (before.efforts || {})[m], o.computer.effort, o.usual.effort[m], o.efforts); });
  var paths = o.folders.map(function (f) { return f.path; });
  return { model: model('model'), chatModel: model('chatModel'), folder: Math.max(0, paths.indexOf(before.folder)), efforts: efforts };
}

function showChoices(seq) {
  ask({ op: 'options' }, 30000, function (error, o) {
    if (error) return tell('new', seq, '', error);
    // A bridge from before these could be chosen would start an ordinary session instead, and keep it.
    var kinds = !!(o.kinds && o.private);
    if (!o.folders.length) return tell('new', seq, '', 'No trusted folders. Open Claude Code in one on your computer first.');
    choices = o;
    var at = startingPoint(o, settings(), stored('started', {}));
    var how = modeSetting(), before = stored('started', {}).mode;
    modes = (how === 'own' ? ['own'] : []).concat(o.modes || []);
    var mode = Math.max(0, modes.indexOf(how === 'last' ? before || 'auto' : how));
    var rows = [[String(at.model), String(at.folder), String(at.chatModel), kinds ? '1' : '0', String(mode)]];
    o.models.forEach(function (m) { rows.push(['m', MODEL_NAMES[m] || m, String(o.efforts.indexOf(at.efforts[m]))]); });
    o.efforts.forEach(function (e) { rows.push(['e', EFFORT_NAMES[e] || e, '']); });
    if (o.modes) modes.forEach(function (m) { rows.push(['p', modeName(m), '']); });
    o.folders.forEach(function (f) { rows.push(['f', clean(f.name, 40), '']); });
    tell('new', seq, '', null, pack(rows));
  });
}

function startSession(seq, text) {
  var parts = text.split(FIELD), o = choices;
  var model = o && o.models[parts[0]], effort = o && o.efforts[parts[1]], folder = o && o.folders[parts[2]];
  var chat = parts[3] === '1', incognito = parts[4] === '1', mode = modes[parts[5]] || modeSetting();
  if (!model || !effort || !folder) return tell('result', seq, '', 'Go back and choose again');
  act(seq, '', { op: 'start', chat: chat, private: incognito, model: model, effort: effort, folder: chat ? '' : folder.path, text: parts.slice(6).join(' '),
                 mode: mode, ownMode: mode === 'own' }, 60000, function () {
    if (incognito) return;  // Not even its choices are remembered.
    var before = stored('started', {});
    before.efforts = before.efforts || {};
    before.efforts[model] = effort;
    before[chat ? 'chatModel' : 'model'] = model;
    if (!chat) { before.folder = folder.path; before.mode = mode; }
    localStorage.setItem('started', JSON.stringify(before));
  });
}

function when(ts) {
  var age = ago(ts);
  return age === 'now' ? 'just now' : age + ' ago';
}

// Something chosen on the watch. Its number goes too, as the request may be delivered twice and must count once.
function act(seq, id, body, timeout, done) {
  body.nonce = 'watch-' + seq;
  var tries = 0;
  (function attempt() {
    var copy = JSON.parse(JSON.stringify(body));
    request(copy, timeout || 20000, function (error, r) {
      if (error === UNREACHABLE && ++tries < 3) return setTimeout(attempt, 1000);
      if (!error && done) done();
      tell('result', seq, error ? id : r.id || id, error, error ? '' : r.status);
    });
  })();
}

var commands = {
  state: function () {
    if (!isPaired()) return send({ CMD: 'setup', SEQ: 0, ID: '' });
    if (last) { showSessions(last); askShown = ''; showAsk(last.asks[0]); }
    follow();
  },
  session: function (seq, id) { open = id; openShown = repliesShown = ''; showSession(id); },
  close: function () { open = null; clearTimeout(againTimer); },
  'new': showChoices,
  start: function (seq, id, text) { startSession(seq, text); },
  ask: function (seq, id) {
    var a = last && last.asks.filter(function (a) { return a.session === id; })[0];
    if (a) showAsk(a, true);
  },
  usage: function (seq) {
    ask({ op: 'usage' }, 30000, function (error, u) {
      if (error) return tell('usage', seq, '', error);
      var rows = [], p = u.plan;
      // What it is, its symbol, a heading, the text, and how full a bar is.
      function add(icon, name, text) { rows.push(['t', icon, name, text, '']); }
      function limit(icon, name, value) {
        if (value === null || value === undefined) add(icon, name, 'Not known');
        else rows.push(['p', icon, name, value + '% used', String(value)]);
      }
      if (p) {
        limit('t', '5-hour limit', p.five);
        limit('c', 'Weekly limit', p.week);
        add('', '', 'As of ' + when(p.at) + ', when the Claude app last noted it.');
      }
      add('d', 'Last 5 hours', count(u.tokens.five[1]) + ' tokens written\n' + count(u.tokens.five[0]) + ' read');
      add('d', 'Last 7 days', count(u.tokens.week[1]) + ' tokens written\n' + count(u.tokens.week[0]) + ' read');
      add('', '', 'Counted just now, for this computer only.');
      if (u.summaries) add('=', 'Summaries', clean(!u.summaries.on ? 'Off' : u.summaries.problem ? u.summaries.problem + '.' : 'Written by ' + u.summaries.by, 120));
      tell('usage', seq, '', null, pack(rows));
    });
  },
  end: function (seq, id) { act(seq, id, { op: 'end', id: id }); },
  reply: function (seq, id, text) { act(seq, id, { op: 'reply', id: id, text: text }); },
  decide: function (seq, id, text) {
    if (text === 'allow' || text === 'deny') act(seq, id, { op: 'decide', id: id, allow: text === 'allow' });
    else if (text === 'auto') act(seq, id, { op: 'decide', id: id, allow: true, mode: 'auto' });
  },
  mode: function (seq, id, text) { act(seq, id, { op: 'mode', id: id, mode: text }, 0, function () { if (open === id) showSession(id, true); }); },
  side: function (seq, id, text) { act(seq, id, { op: 'side', id: id, text: text }, 60000); },
  answer: function (seq, id, text) {
    var at = text.indexOf(FIELD);
    act(seq, id, { op: 'answer', id: id, number: parseInt(text.slice(0, at), 10), text: text.slice(at + 1) });
  }
};

function sendLook() { send({ CMD: 'look', SEQ: 0, ID: '', DATA: settings().dark ? '1' : '0' }); }

Pebble.addEventListener('appmessage', function (e) {
  var p = e.payload;
  if (commands.hasOwnProperty(p.CMD)) commands[p.CMD](p.SEQ, p.ID, p.TEXT || '');
});
Pebble.addEventListener('ready', function () {
  sendLook();
  send({ CMD: 'ready', SEQ: 0, ID: '' });
});

Pebble.addEventListener('configmessage', function (e) {
  var m = e.data || {};
  if (m.type === 'load') return e.respond({ url: settings().url, paired: isPaired(), dark: !!settings().dark, model: settings().model || FIRST_MODEL.model, chatModel: settings().chatModel || FIRST_MODEL.chatModel, effort: settings().effort || 'usual', asks: modeSetting() });
  if (m.type === 'dark') {
    save({ dark: !!m.on });
    sendLook();
    return e.respond({});
  }
  if (m.type === 'start') {
    var given = {};
    ['model', 'chatModel'].forEach(function (k) {
      if (/^(usual|last|computer|fable|opus|sonnet|haiku)$/.test(m[k])) given[k] = m[k];
    });
    if (/^(usual|last|computer|low|medium|high|xhigh|max)$/.test(m.effort)) given.effort = m.effort;
    if (/^(auto|acceptEdits|manual|last|own)$/.test(m.asks)) given.asks = m.asks;
    save(given);
    return e.respond({});
  }
  if (m.type !== 'save') return;
  var code = String(m.code).replace(/\s+/g, '').match(/^(?:http:\/\/)?([^\/#]+)\/?#([0-9a-fA-F]{64})$/i);
  if (!code) return e.respond({ message: "That isn't a whole pairing code. Copy all of it, from the address to the end." });
  save({ url: 'http://' + code[1], key: code[2].toLowerCase() });
  request({ op: 'state' }, 20000, function (error, r) {
    if (!error) send({ CMD: 'ready', SEQ: 0, ID: '' });  // The watch starts afresh.
    e.respond({ ok: !error, message: error || 'Paired and encrypted. Sessions running now: ' + r.sessions.length + '.' });
  });
});

exports.pieces = pieces;
exports.stepRows = stepRows;
