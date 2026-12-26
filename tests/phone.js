// Checks what the phone sends the watch, with the encryption left out.
//   node tests/phone.js
var assert = require('assert');
var secure = require('../src/pkjs/secure');
var KEY = 'ab'.repeat(32), sent = [], asked = [], handlers = {}, answers = {}, drops = 0, hangs = 0;
var store = { settings: JSON.stringify({ url: 'http://bridge', key: KEY }) };

// The real thing first: each direction has its own key, and an answer only fits its own request.
var nacl = require('../src/pkjs/vendor/nacl-fast');
var sealed = secure.seal(KEY, { op: 'state' });
assert.ok(sealed.wire.length > 1000 && sealed.wire.indexOf(sealed.nonce) === 0);
assert.throws(function () { secure.open(KEY, sealed.wire, sealed.nonce); });

var clock = global.setTimeout;  // Twenty times as fast.
global.setTimeout = function (then, ms) { return clock(then, ms / 20); };
secure.seal = function (key, body) { return { wire: JSON.stringify(body), nonce: '' }; };
secure.open = function (key, text) { return JSON.parse(text); };
global.localStorage = { getItem: function (k) { return k in store ? store[k] : null; }, setItem: function (k, v) { store[k] = v; } };
global.Pebble = { addEventListener: function (n, f) { handlers[n] = f; }, sendAppMessage: function (m, done) { sent.push(m); done(); } };
global.XMLHttpRequest = class {
  open() {}
  setRequestHeader() {}
  abort() {}
  send(wire) {
    var body = JSON.parse(wire);
    asked.push(body);
    if (drops > 0) { drops--; return setTimeout(this.onerror, 5); }
    if (hangs > 0) { hangs--; return; }
    if (!(body.op in answers)) return;
    this.status = 200;
    this.responseText = JSON.stringify(answers[body.op]);
    this.onload();
  }
};
var js = require('../src/pkjs/index.js');
function watch(cmd, id, text, seq) { sent = []; asked = []; handlers.appmessage({ payload: { CMD: cmd, SEQ: seq || 9, ID: id || '', TEXT: text } }); return sent; }
function rows(m) { return m.DATA.split('\x1e').map(function (r) { return r.split('\x1f'); }); }
function ok(body) { return { status: 200, body: body }; }

answers.state = ok({ mark: 'a', sessions: [{ id: 's1', state: 'needs', title: 'One\x1f', line: 'Run\na command', at: Date.now() / 1000 - 300, canReply: true, step: [2, 5], seconds: 65, running: true, private: true, chat: true }],
                     asks: [{ id: 'r1', session: 's1', kind: 'permission', name: 'One', title: 'Run a command', detail: 'rm x', hidden: 12 }] });
var out = watch('state');
assert.deepStrictEqual(rows(out[0]), [['s1', 'needs', 'One', 'Incognito · Run a command', '5m', '1', '2/5', '65', '1']]);
assert.deepStrictEqual(rows(out[1])[0].slice(0, 7), ['r1', 's1', 'permission', 'One', 'Run a command', 'rm x', '12']);
assert.strictEqual(rows(out[1])[0][9], '0');
answers.state.body.asks[0].easier = true;
answers.state.body.sessions[0].side = 'Two';

// Only the two exact words decide anything, and each decision keeps its number.
answers.decide = ok({ status: 'done' });
watch('decide', 'r1', 'allow', 77);
assert.deepStrictEqual(asked, [{ op: 'decide', id: 'r1', allow: true, nonce: 'watch-77' }]);
watch('decide', 'r1', 'deny');
assert.strictEqual(asked[0].allow, false);
watch('decide', 'r1', 'auto', 78);
assert.deepStrictEqual(asked, [{ op: 'decide', id: 'r1', allow: true, mode: 'auto', nonce: 'watch-78' }]);
watch('decide', 'r1', '');
assert.strictEqual(asked.length, 0);
watch('constructor');  // Not a command.

answers.answer = ok({ status: 'more' });
watch('answer', 'r1', '2\x1fBlue');
assert.deepStrictEqual([asked[0].number, asked[0].text], [2, 'Blue']);

var session = { id: 's1', state: 'done', title: 'One', at: 0, canReply: true, steps: [['Look', 'completed'], ['Build', 'completed']], prompt: 'Go', activity: '', summary: 'It works.', by: 'Haiku', coming: false,
                ask: 'Commit it?', message: 'word '.repeat(500), cut: 5000, offers: ['Commit it'], general: ['Continue'], queued: 0, tokens: 90000, window: 200000, wrote: 15234, seconds: 754, running: false, asks: [] };
answers.session = ok(session);
out = watch('session', 's1');
assert.deepStrictEqual(rows(out[0]), [['1', 'Commit it'], ['0', 'Continue']]);
var said = rows(out[1]);
assert.deepStrictEqual(said[0].slice(3), ['1', '754', '0', '15k', '45%']);
assert.deepStrictEqual(said.slice(1, 6), [['t', '?', 'Claude asks', 'Commit it?', ''], ['t', '=', 'Summary · Haiku', 'It works.', ''], ['s', 'l', 'Steps · 2 of 2 done', 'Look', '2'],
                                          ['s', 'l', '', 'Build', '2'], ['t', 'b', 'You said', 'Go', '']]);
assert.ok(said.length <= 28 && Buffer.byteLength(out[1].DATA) <= 6000);
watch('close');

// How much it asks, and side chats. One that can't be replied to yet still has these.
Object.assign(session, { canReply: false, mode: 'manual', then: 'auto', modes: ['auto', 'manual'], canSide: true });
out = watch('session', 's1');
assert.deepStrictEqual(rows(out[0]), [['3'], ['4', 'Auto', 'A safety check decides', 'auto', '0'], ['4', 'Ask me', 'Before each step', 'manual', '1']]);
assert.ok(rows(out[1]).some(function (r) { return r[2] === 'Permissions' && r[3] === 'Ask me. Auto once you next allow something.'; }));
answers.mode = ok({ status: 'next' });
session.wrote += 5000;
out = watch('mode', 's1', 'auto', 90);
assert.deepStrictEqual(asked[0], { op: 'mode', id: 's1', mode: 'auto', nonce: 'watch-90' });
assert.deepStrictEqual(out.map(function (m) { return m.CMD; }).sort(), ['result', 'session']);  // The same ways to reply aren't sent again.
answers.side = ok({ status: 'started', id: 'new1' });
out = watch('side', 's1', 'What is this?', 91);
assert.deepStrictEqual([asked[0], out[0].ID, out[0].DATA], [{ op: 'side', id: 's1', text: 'What is this?', nonce: 'watch-91' }, 'new1', 'started']);
Object.assign(session, { mode: '', then: '', modes: [], canSide: false, private: true, side: 'Two' });
out = watch('session', 's1');
assert.deepStrictEqual(rows(out[0]), [['2', 'End and forget']]);
assert.ok(rows(out[1]).some(function (r) { return r[2] === 'Side chat' && /^A copy of Two/.test(r[3]); }) && !/Incognito/.test(out[1].DATA));
watch('close');

// A long list keeps the step being worked on in sight.
var many = [];
for (var i = 0; i < 30; i++) many.push(['Step ' + i, i < 20 ? 'completed' : i === 20 ? 'in_progress' : 'pending']);
said = js.stepRows(many);
assert.strictEqual(said.length, 12);
assert.ok(said.some(function (r) { return r[4] === '1' && r[3] === 'Step 20'; }) && said[0][2] === 'Steps · 20 of 30 done');
assert.ok(js.pieces('a'.repeat(2000), 450).every(function (p) { return p.length <= 450; }));

answers.usage = ok({ summaries: { on: true, by: 'Haiku', problem: '' }, plan: { at: Date.now() / 1000 - 7200, five: null, week: 42 }, tokens: { five: [2400000, 465000], week: [1, 2] } });
said = rows(watch('usage')[0]);
assert.deepStrictEqual(said.slice(0, 3), [['t', 't', '5-hour limit', 'Not known', ''], ['p', 'c', 'Weekly limit', '42% used', '42'], ['t', '', '', 'As of 2h ago, when the Claude app last noted it.', '']]);

// New sessions begin at what's usual, until a setting or an earlier choice says otherwise.
answers.options = ok({ models: ['opus', 'sonnet'], efforts: ['low', 'medium', 'high'], folders: [{ path: '/a', name: 'a' }, { path: '/b', name: 'b' }],
                       usual: { model: 'opus', effort: { opus: 'high', sonnet: 'medium' } }, computer: { model: 'sonnet', effort: '' } });
assert.deepStrictEqual(rows(watch('new')[0]).slice(0, 3), [['0', '0', '1', '0', '0'], ['m', 'Opus', '2'], ['m', 'Sonnet', '1']]);
answers.options.body = Object.assign({ kinds: ['code', 'chat'], modes: ['auto', 'acceptEdits', 'manual'], private: true }, answers.options.body);
answers.start = ok({ status: 'started' });
watch('new');
out = watch('start', '', '1\x1f0\x1f1\x1f0\x1f0\x1f2\x1fTidy the notes', 80);
assert.deepStrictEqual(asked, [{ op: 'start', chat: false, private: false, model: 'sonnet', effort: 'low', folder: '/b', text: 'Tidy the notes', mode: 'manual', ownMode: false, nonce: 'watch-80' }]);
assert.strictEqual(out[0].DATA, 'started');
assert.ok(watch('start', '', '7\x1f0\x1f1\x1f0\x1f0\x1f0\x1fHi')[0].ERROR && !asked.length);
assert.deepStrictEqual(rows(watch('new')[0])[0], ['0', '1', '1', '1', '0']);  // Only the folder is remembered. Opus is for Claude Code, and Sonnet for chats.
watch('start', '', '0\x1f2\x1f0\x1f1\x1f0\x1f0\x1fHi');
assert.deepStrictEqual([asked[0].chat, asked[0].private, asked[0].folder], [true, false, '']);
var kept = store.started;
watch('start', '', '1\x1f2\x1f0\x1f1\x1f1\x1f0\x1fA secret\x1f!');
assert.deepStrictEqual([asked[0].chat, asked[0].private, asked[0].text], [true, true, 'A secret !']);
assert.strictEqual(store.started, kept);  // Nothing of an incognito one stays on the phone.
answers.end = ok({ status: 'ended' });
assert.strictEqual(watch('end', 's1', '', 81)[0].DATA, 'ended');
assert.deepStrictEqual(asked, [{ op: 'end', id: 's1', nonce: 'watch-81' }]);
function set(m) { m.type = 'start'; handlers.configmessage({ data: m, respond: function () {} }); }
set({ model: 'last', chatModel: 'last', effort: 'last', asks: 'last' });
assert.deepStrictEqual(rows(watch('new')[0]).slice(0, 3), [['1', '1', '0', '1', '2'], ['m', 'Opus', '2'], ['m', 'Sonnet', '0']]);
set({ model: 'computer', chatModel: 'opus', effort: 'computer', asks: 'acceptEdits' });
assert.deepStrictEqual(rows(watch('new')[0]).slice(0, 3), [['1', '1', '0', '1', '1'], ['m', 'Opus', '2'], ['m', 'Sonnet', '1']]);
set({ model: 'opus', effort: 'low', asks: 'own' });
set({ model: 'nonsense' });
said = rows(watch('new')[0]);
assert.deepStrictEqual(said.slice(0, 2), [['0', '1', '0', '1', '0'], ['m', 'Opus', '0']]);
assert.deepStrictEqual(said.filter(function (r) { return r[0] === 'p'; }).map(function (r) { return r[1]; }), ["Computer's choice", 'Auto', 'Accept edits', 'Ask me']);
watch('start', '', '0\x1f0\x1f0\x1f0\x1f0\x1f0\x1fHi');
assert.deepStrictEqual([asked[0].ownMode, asked[0].mode], [true, 'own']);
// The setting from before 0.3.0, and a bridge from then.
store.settings = JSON.stringify(Object.assign(JSON.parse(store.settings), { asks: 'ask' }));
assert.strictEqual(rows(watch('new')[0])[0][4], '2');
delete answers.options.body.modes;
assert.ok(!rows(watch('new')[0]).some(function (r) { return r[0] === 'p'; }));
watch('start', '', '0\x1f0\x1f0\x1f0\x1f0\x1f0\x1fHi');
assert.deepStrictEqual([asked[0].ownMode, asked[0].mode], [false, 'manual']);

store.settings = '{}';
assert.strictEqual(watch('state')[0].CMD, 'setup');
handlers.configmessage({ data: { type: 'save', code: 'nonsense' }, respond: function (r) { assert.ok(/whole pairing code/.test(r.message)); } });
handlers.configmessage({ data: { type: 'save', code: ' 100.1.2.3:8795#' + KEY.toUpperCase() + '\n' }, respond: function (r) { assert.ok(r.ok, r.message); } });
assert.strictEqual(JSON.parse(store.settings).url, 'http://100.1.2.3:8795');

// iOS pauses the Pebble app and drops its connections, so one that's gone is tried again before the watch hears of it.
function errors() { return sent.filter(function (m) { return m.ERROR; }); }
function after(ms, then) { setTimeout(then, ms); }
watch('state');
after(500, function () {
  sent = []; drops = 2;
  after(2500, function () {
    assert.strictEqual(drops, 0);
    assert.deepStrictEqual(errors(), []);
    assert.ok(sent.some(function (m) { return m.CMD === 'sessions'; }), 'It carries on');
    sent = []; drops = 1;
    handlers.appmessage({ payload: { CMD: 'usage', SEQ: 1, ID: '' } });
    after(1500, function () {
      assert.deepStrictEqual(errors(), []);
      assert.ok(sent.some(function (m) { return m.CMD === 'usage'; }));
      // A computer that's really gone is still said to be, and found again.
      sent = []; drops = Infinity;
      after(2500, function () {
        assert.ok(errors().length === 1 && /reach your computer/.test(errors()[0].ERROR));
        drops = 0; sent = [];
        after(5500, function () {
          assert.ok(sent.some(function (m) { return m.CMD === 'sessions' && m.DATA; }));
          // Nor does one that never answers hold it up for good.
          sent = []; hangs = 1;
          after(32000, function () {
            assert.strictEqual(hangs, 0);
            assert.deepStrictEqual(errors(), []);
            sent = [];
            after(3000, function () {
              assert.ok(sent.some(function (m) { return m.CMD === 'sessions'; }));
              console.log('The phone side works.');
              process.exit();
            });
          });
        });
      });
    });
  });
});
