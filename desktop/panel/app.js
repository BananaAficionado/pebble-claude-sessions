'use strict';
const { core, event } = window.__TAURI__;
const $ = id => document.getElementById(id);
const NAMES = { needs: 'Needs you', asks: 'Asks you', waiting: 'On this Mac', working: 'Working', done: 'Finished' };
let now = null, said = {}, busy = '', drawn = '', typing = false, newer = null;

function el(tag, props, ...inside) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...inside.filter(x => x != null));
  return e;
}

// `said` keeps what went wrong beside the button that was pressed.
async function ask(what, fields = {}, place = what) {
  busy = place;
  delete said[place];
  draw();
  try {
    return await core.invoke('ask', { what, fields });
  } catch (e) {
    said[place] = String(e);
  } finally {
    busy = '';
    draw();
  }
}

function visit(what) { delete said.visit; core.invoke('visit', { what }).catch(e => { said.visit = String(e); draw(); }); }

function button(text, press, main, place) {
  return el('button', { textContent: text, className: main ? 'main' : '', disabled: !!place && busy === place, onclick: press });
}

let copied = 0;
async function copy() {
  if (await ask('pair')) { copied = Date.now(); draw(); setTimeout(draw, 2600); }
}
const copyText = () => Date.now() - copied < 2500 ? 'Copied' : 'Copy Pairing Code';

function steps(s) {
  const phoneDone = s.paired;
  return [
    { name: 'Claude Code', ok: s.claude.found, text: s.claude.found ? 'It’s on this Mac.' : s.claude.known ? 'Claude Sessions works with Claude Code on this Mac. Install it and open it once.' : 'Looking for it…',
      does: s.claude.found || !s.claude.known ? [] : [button('Get Claude Code', () => visit('claude'), true)] },
    { name: 'Connect it', ok: s.on && s.connected,
      text: s.on && s.connected ? 'Your watch can answer Claude Code.'
        : 'Adds two hooks to Claude Code’s settings, so your watch can answer it. A copy of your settings is kept, and you can undo this at any time.'
          + (s.terminal ? ' This replaces the version you set up in Terminal, and your phone stays paired.' : ''),
      does: s.on && s.connected ? [] : [button(busy === 'on' ? 'Connecting…' : 'Connect', () => ask('on'), true, 'on')], place: 'on' },
    { name: 'Tailscale', ok: s.tailscale === 'on', text: s.tailscale === 'on' ? 'It’s on. Your phone needs it on too, with the same account.' : 'A free app that lets your phone reach this Mac privately from anywhere. Install it on both, and sign in to the same account.',
      does: s.tailscale === 'on' ? [] : [s.tailscale === 'off' ? button('Open Tailscale', () => visit('tailscale_app'), true) : button('Get Tailscale', () => visit('tailscale'), true)] },
    { name: 'The watch app', ok: phoneDone, text: phoneDone ? 'It’s on your watch.' : 'AirDrop this file to your phone, and open it with the Pebble app.',
      does: phoneDone ? [] : [button('Show the File', () => visit('watch'))] },
    { name: 'Pair your phone', ok: phoneDone, text: phoneDone ? 'Paired.' : '',
      list: phoneDone ? null : ['Copy the code here. It’s a password, so don’t share it.', 'In the Pebble app on your phone, open Claude Sessions’ settings.', 'Paste it into Pairing code, and tap Pair. Then open Claude Sessions on your watch.'],
      does: phoneDone ? [] : [button(copyText(), copy, true, 'pair'), copied ? el('span', { className: 'wait', textContent: 'Waiting for your phone' }) : null], place: 'pair', needs: s.on && s.tailscale === 'on' },
    { name: 'Sign in to Claude', extra: true, ok: s.claude.on, text: s.claude.on ? 'You’re signed in.' : 'Optional. For short summaries by Haiku, and for starting sessions from your watch. It uses your Claude plan.',
      does: s.claude.on || !s.claude.found ? [] : s.claude.waiting ? [el('span', { className: 'wait', textContent: 'Finish in your browser' }), button('Try Again', () => ask('sign_in'))] : [button('Sign In', () => ask('sign_in'), false, 'sign_in')], place: 'sign_in' },
  ];
}

function drawSteps(all, ready) {
  const next = all.find(x => !x.ok);
  $('steps').replaceChildren(...all.filter(x => !ready || !x.ok).map((x, i) => {
    const later = !x.ok && x !== next && (x.needs === false);
    const open = !x.ok && !later;
    return el('li', { className: x.ok ? 'ok' : x === next ? 'now' : later ? 'later' : '' },
      el('span', { className: 'mark', textContent: x.ok ? '✓' : ready ? '+' : i + 1 }),
      el('div', {},
        el('b', { textContent: x.name }),
        x.text ? el('p', { textContent: x.text }) : null,
        open && x.list ? el('ol', {}, ...x.list.map(t => el('li', { textContent: t }))) : null,
        later ? el('p', { textContent: 'After the steps above.' }) : null,
        open && x.does.length ? el('div', { className: 'do' }, ...x.does.filter(Boolean)) : null,
        said[x.place] ? el('p', { className: 'bad', textContent: said[x.place] }) : null));
  }));
}

function ago(seconds) {
  if (seconds < 90) return 'a minute ago';
  if (seconds < 5400) return Math.round(seconds / 60) + ' minutes ago';
  return Math.round(seconds / 3600) + ' hours ago';
}

function drawSummaries(s) {
  if (!typing) {
    $('by').value = s.summaries.by; $('url').value = s.summaries.url; $('model').value = s.summaries.model;
  }
  const by = $('by').value;
  $('about').textContent = { plan: s.claude.on ? 'Short, and on your watch in a moment.' : 'Sign in to Claude above first.', api: 'Billed to your Claude Console account.', ollama: 'Nothing leaves your own computers.', other: 'Anyone with an OpenAI-style address.', off: 'The watch shows how Claude’s message starts.' }[by];
  $('url-row').hidden = $('model-row').hidden = !(by === 'ollama' || by === 'other');
  $('key-row').hidden = !(by === 'api' || by === 'other');
  $('url').placeholder = by === 'ollama' ? 'http://127.0.0.1:11434' : 'https://example.com/v1';
  $('try').disabled = busy === 'summaries';
  $('try').textContent = busy === 'summaries' ? 'Trying…' : by === 'off' ? 'Save' : 'Save and Try';
  const wrong = said.summaries || (!typing && s.summaries.problem ? s.summaries.problem + '.' : '');
  $('tried').className = 'grow' + (wrong ? ' bad' : '');
  $('tried').textContent = wrong || said.sample || '';
  $('try-row').hidden = !typing && !$('tried').textContent && busy !== 'summaries';
}

function draw() {
  if (!now) return;
  const s = now.state, wrong = now.error || said.visit || (now.misplaced ? 'Drag Claude Sessions to your Applications folder, and open it from there.' : '');
  $('trouble').textContent = wrong;
  $('trouble').hidden = !wrong;
  $('version').textContent = 'Version ' + now.version;
  if (!s) return;
  const all = steps(s), left = all.filter(x => !x.ok && !x.extra), ready = !left.length;
  const count = (...names) => s.sessions.filter(x => names.includes(x.state)).length;
  const you = count('needs', 'asks', 'waiting'), working = count('working');
  $('title').textContent = ready ? (you ? you + ' waiting for you' : working ? working + ' working' : 'All quiet') : 'Claude Code on your Pebble';
  $('under').textContent = !ready ? (left.length === 1 ? 'One step left.' : left.length + ' steps to go.') : you && working ? working + ' working' : you || working ? 'Open Claude Sessions on your watch to answer.' : 'Claude Code isn’t doing anything right now.';

  // Only what changed is made again, so nothing under the pointer or the keyboard is replaced.
  const mark = JSON.stringify([ready, all.map(x => [x.ok, x.text, x.needs, said[x.place]]), busy, copyText(), s.claude.waiting, s.tailscale]);
  if (mark !== drawn) { drawSteps(all, ready); drawn = mark; }
  $('setup').hidden = !all.some(x => !x.ok);
  $('setup-name').textContent = ready ? 'One more, if you like' : 'Set up';
  $('setup').className = ready ? 'extra' : '';
  $('sessions').hidden = !ready || !s.sessions.length;
  $('list').replaceChildren(...s.sessions.slice(0, 8).map(x => el('li', { className: 'row' }, el('b', { className: 'grow title', textContent: x.title }), el('span', { className: 'chip ' + x.state, textContent: NAMES[x.state] || x.state }))));

  $('phone').hidden = !ready;
  $('near').className = 'dot' + (s.near ? ' on' : '');
  $('nearly').textContent = s.near ? 'Connected' : 'Not connected right now';
  $('seen').textContent = said.pair && ready ? said.pair : s.near ? 'Claude Sessions is open on your watch.' : s.phone != null && s.phone !== 0 ? 'Last seen ' + ago(s.phone) + '. It connects while the watch app is open.' : 'It connects while the watch app is open.';
  $('copy').textContent = copyText();
  $('settings').hidden = !s.on;
  $('writers').hidden = !ready;
  $('newer').className = said.updates ? 'bad' : '';
  $('newer').textContent = said.updates || (newer === null ? 'It only looks for a new version when you ask.' : newer ? 'Version ' + newer + ' is out.' : 'This is the newest version.');
  $('updates').textContent = busy === 'updates' ? 'Checking…' : newer ? 'Get It' : 'Check for Updates';
  $('updates').disabled = busy === 'updates';
  $('login').checked = now.prefs.login;
  $('awake').checked = now.prefs.awake;
  drawSummaries(s);
}

// A second press within a few seconds, for what can't be undone with one.
function sure(id, then) {
  const b = $(id), text = b.textContent;
  let until = 0, timer;
  const calm = () => { until = 0; b.className = ''; b.textContent = text; };
  b.onclick = () => {
    clearTimeout(timer);
    if (Date.now() < until) { calm(); then(); return; }
    until = Date.now() + 4000; b.className = 'sure'; b.textContent = b.dataset.sure;
    timer = setTimeout(calm, 4000);
  };
}

$('copy').onclick = copy;
$('file').onclick = () => visit('watch');
$('guide').onclick = e => { e.preventDefault(); visit('guide'); };
$('updates').onclick = async () => {
  if (newer) return visit('release');
  const r = await ask('updates');
  if (r) { newer = r.newer; draw(); }
};
sure('renew', async () => { if (await ask('new_code', {}, 'pair')) copied = Date.now(); draw(); });
sure('off', () => ask('off', {}, 'on'));
for (const name of ['login', 'awake']) $(name).onchange = e => core.invoke('choose', { what: name, on: e.target.checked });
for (const id of ['by', 'url', 'model', 'key']) $(id).oninput = () => { typing = true; delete said.summaries; delete said.sample; draw(); };
$('summaries').onsubmit = async e => {
  e.preventDefault();
  const r = await ask('summaries', { by: $('by').value, url: $('url').value, model: $('model').value, key: $('key').value });
  if (r) {
    typing = false; $('key').value = '';
    said.sample = r.sample ? 'It works. A test one: “' + r.sample + '”' : 'Saved.';
    now.state.summaries = { by: $('by').value, url: $('url').value, model: $('model').value, problem: '' };
    draw();
  }
};

event.listen('now', e => { now = e.payload; draw(); });
core.invoke('now').then(n => { now = n; draw(); });
