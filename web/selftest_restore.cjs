/* Headless round-trip test: saveLastRun() -> reset -> restoreLastRun().
 * Validates the localStorage checkpoint/resume path of web/index.html
 * without a browser: synthetic three-judge data -> adjudicate -> stats ->
 * saveLastRun -> wiped state -> restoreLastRun -> verify full recovery,
 * including the API-key preservation guard.
 * Emits nothing; exits 0 on success.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = __dirname;
const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf-8');
const protoStart = html.indexOf('id="mipvu-protocol"');
const scriptStart = html.indexOf('<script>', protoStart);
const scriptEnd = html.lastIndexOf('</script>');
const code = html.slice(scriptStart + '<script>'.length, scriptEnd);

/* ---------- tiny DOM shim (extends selftest.cjs with scrollIntoView) ---------- */
function fakeEl(id) {
  return {
    id, innerHTML: '', textContent: '', value: '', type: 'password',
    disabled: false, dataset: {}, href: '', download: '', className: '',
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    addEventListener() {}, appendChild() {}, remove() {}, click() {},
    focus() {}, files: null, querySelector() { return null; },
    childNodes: [], removeChild() {}, firstChild: null, lastChild: null,
    scrollIntoView() {}, style: {},
  };
}
const els = new Map();
const $ = sel => {
  const key = String(sel);
  if (!els.has(key)) els.set(key, fakeEl(key));
  return els.get(key);
};
const documentShim = {
  querySelector: $, querySelectorAll: () => [],
  getElementById: id => $('#' + id),
  createElement: tag => fakeEl('created-' + tag),
  body: { appendChild() {}, removeChild() {} },
  addEventListener() {},
};
const storage = new Map();
const localStorageShim = {
  getItem: k => (storage.has(k) ? storage.get(k) : null),
  setItem: (k, v) => storage.set(k, String(v)),
  removeItem: k => storage.delete(k),
};

const assert = (cond, msg) => {
  if (!cond) { console.error('[restore-test] FAIL:', msg); process.exit(1); }
  console.log('[restore-test] ok:', msg);
};

(async () => {
  const corpus = fs.readFileSync(path.join(ROOT, '..', 'examples', 'sample_corpus_2024.txt'), 'utf-8');
  const r = await fetch('http://127.0.0.1:8765/api/parse', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: corpus }),
  });
  const parsed = await r.json();
  if (!parsed.available) throw new Error('server parse unavailable: ' + parsed.error);
  const session = parsed.session;

  /* synthetic three-judge records (same recipe as selftest.cjs) */
  const LABELS = ['MRW, indirect', 'MRW, direct', 'MRW, implicit', 'SIM', 'WIDLII'];
  let seed = 7;
  const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const mkAnn = (p, lang, t, vote) => ({
    pair_id: p.pair_id, lang, word: t.word,
    contextual_meaning: 'ctx-' + t.word, basic_meaning: 'base-' + t.word,
    basic_domain: 'B', context_domain: 'L', conceptual_metaphor: 'LIFE IS A JOURNEY',
    source_domain: 'journey', target_domain: 'life', dict_source: 'test-lexicon',
    note: '', mipvu_label: vote, confidence: 0.9,
  });
  const byRole = { judge1: [], judge2: [], judge3: [] };
  for (const p of session.pairs) {
    for (const lang of ['zh', 'en']) {
      const cands = (p[lang].tokens || []).filter(t => t.is_candidate);
      for (const t of cands) {
        if (rnd() > 0.55) continue;
        const roll = rnd();
        let votes;
        if (roll < 0.55) votes = [LABELS[0], LABELS[0], LABELS[0]];
        else if (roll < 0.68) votes = [LABELS[1], LABELS[1], LABELS[1]];
        else if (roll < 0.76) votes = [LABELS[2], LABELS[2], LABELS[2]];
        else if (roll < 0.82) votes = [LABELS[3], LABELS[3], LABELS[3]];
        else if (roll < 0.88) votes = [LABELS[4], LABELS[4], LABELS[4]];
        else if (roll < 0.95) votes = [LABELS[0], LABELS[0], LABELS[1]];
        else votes = [LABELS[0], LABELS[1], LABELS[2]];
        ['judge1', 'judge2', 'judge3'].forEach((role, i) =>
          byRole[role].push(mkAnn(p, lang, t, votes[i])));
      }
    }
  }
  const rawRecords = ['judge1', 'judge2', 'judge3'].map(role =>
    ({ batch_idx: 1, role, attempt: 1, n: byRole[role].length, annotations: byRole[role] }));

  /* run the page script */
  const sandbox = {
    document: documentShim,
    localStorage: localStorageShim,
    location: { protocol: 'file:', hash: '', href: 'file://test' },
    fetch: () => Promise.reject(new Error('no network in restore-test')),
    navigator: { clipboard: { writeText: async () => {} } },
    window: {},
    Blob: class { constructor(parts, opts) { this.parts = parts; this.type = opts && opts.type; }
      async arrayBuffer() { const all = this.parts.map(p => Buffer.from(p)); return Buffer.concat(all); } },
    URL: { createObjectURL: () => 'blob:fake', revokeObjectURL() {} },
    console, setTimeout, clearTimeout, setInterval, clearInterval,
    AbortController, JSON, Math, Date, Promise,
    TextEncoder, TextDecoder,
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: 'mlg-app.js' });
  const S = sandbox.window.__mlg.state();
  S.session = session;
  S.rawRecords = rawRecords;
  S.merged = []; S.adjudMeta = null;

  vm.runInContext('adjudicate();', sandbox);
  assert(S.merged.length > 0, 'adjudicate produced ' + S.merged.length + ' merged annotations');
  vm.runInContext('computeAndRenderStats();', sandbox);
  assert(S.summary && S.summary.zh_metaphor_density_per_1000 > 0, 'summary density computed');

  /* --- simulate the user's pre-run state: stored key + corpus text --- */
  vm.runInContext('S.config.apiKey = "sk-test-key-preserve";', sandbox);
  $('#corpus-text').value = 'TEST CORPUS TEXT';

  /* --- 1. saveLastRun --- */
  vm.runInContext('saveLastRun();', sandbox);
  const saved = localStorageShim.getItem('mlg.lastrun.v1');
  assert(!!saved, 'lastrun written to localStorage');
  const savedJ = JSON.parse(saved);
  assert(savedJ.merged.length === S.merged.length, 'lastrun merged count matches (' + savedJ.merged.length + ')');
  assert(savedJ.config.apiKey === 'sk-test-key-preserve', 'lastrun stores config (opt-in keys included)');
  assert(savedJ.corpusText === 'TEST CORPUS TEXT', 'lastrun stores corpus text');
  assert(savedJ.summary && savedJ.summary.zh_metaphor_density_per_1000 > 0, 'lastrun stores summary');

  /* --- 2. wipe in-memory state, then restore --- */
  vm.runInContext('resetResults();', sandbox);
  S.merged = []; S.summary = null; S.adjudMeta = null; S.session = null;
  $('#pairs').innerHTML = ''; $('#stats-cards').innerHTML = '';
  $('#corpus-text').value = '';
  const restored = vm.runInContext('restoreLastRun();', sandbox);
  assert(restored === true, 'restoreLastRun returned true');
  assert(S.merged.length === savedJ.merged.length, 'merged restored (' + S.merged.length + ')');
  assert(S.summary && S.summary.zh_metaphor_density_per_1000 > 0, 'summary restored');
  assert($('#pairs').innerHTML.length > 0, 'annotation pairs re-rendered');
  assert($('#stats-cards').innerHTML.length > 0, 'statistics cards re-rendered');
  assert($('#report-body').innerHTML.length > 0, 'report pane populated');
  assert($('#corpus-text').value === 'TEST CORPUS TEXT', 'corpus text restored');
  assert(S.config.apiKey === 'sk-test-key-preserve', 'stored apiKey intact after restore');

  /* --- 3. key-preservation guard: lastrun WITHOUT apiKey must not clobber --- */
  const noKey = JSON.parse(JSON.stringify(savedJ));
  noKey.config.apiKey = '';
  localStorageShim.setItem('mlg.lastrun.v1', JSON.stringify(noKey));
  vm.runInContext('S.config.apiKey = "sk-fresh-browser-key";', sandbox);
  vm.runInContext('restoreLastRun();', sandbox);
  assert(S.config.apiKey === 'sk-fresh-browser-key',
    'blank lastrun key did NOT clobber existing key (guard works)');

  /* --- 4. fatal-only lastrun renders the error state instead of crashing --- */
  const fatal = JSON.parse(JSON.stringify(savedJ));
  fatal.merged = []; fatal.fatalError = 'boom: test fatal';
  localStorageShim.setItem('mlg.lastrun.v1', JSON.stringify(fatal));
  vm.runInContext('S.merged = []; S.summary = null; resetResults();', sandbox);
  const restoredFatal = vm.runInContext('restoreLastRun();', sandbox);
  assert(restoredFatal === true, 'fatal-only lastrun restores without crash');
  assert($('#error-banner').textContent.includes('boom'), 'fatal error surfaced in error banner');

  console.log('[restore-test] ALL OK');
  process.exit(0);
})().catch(e => { console.error('[restore-test] harness error:', e); process.exit(1); });
