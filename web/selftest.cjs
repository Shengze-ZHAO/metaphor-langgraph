/* Headless self-test for web/index.html core pipeline.
 * Loads the page's main <script> with a minimal DOM shim, feeds a real
 * session from web/server.py /api/parse plus a synthetic three-judge merged
 * set, then reproduces computeAndRenderStats() and buildWorkbookBlob().
 * Emits web/_selftest_output.xlsx for openpyxl verification.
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

/* ---------- tiny DOM shim ---------- */
function fakeEl(id) {
  return {
    id, innerHTML: '', textContent: '', value: '', type: 'password',
    disabled: false, dataset: {}, href: '', download: '',
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    addEventListener() {}, appendChild() {}, remove() {}, click() {},
    focus() {}, files: null, querySelector() { return null; },
    childNodes: [], removeChild() {}, firstChild: null, lastChild: null,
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
  body: { appendChild() {}, removeChild() {}, classList: { contains: () => false, toggle() {}, add() {}, remove() {} } },
  documentElement: { lang: '', clientWidth: 1280, clientHeight: 800, scrollHeight: 2000, scrollWidth: 1280, style: {} },
  addEventListener() {},
};
const storage = new Map();
const localStorageShim = {
  getItem: k => (storage.has(k) ? storage.get(k) : null),
  setItem: (k, v) => storage.set(k, String(v)),
  removeItem: k => storage.delete(k),
};

/* ---------- 1. fetch a REAL session from the local server ---------- */
(async () => {
  const corpus = fs.readFileSync(path.join(ROOT, '..', 'examples', 'sample_corpus_2024.txt'), 'utf-8');
  const r = await fetch('http://127.0.0.1:8765/api/parse', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text: corpus }),
  });
  const parsed = await r.json();
  if (!parsed.available) throw new Error('server parse unavailable: ' + parsed.error);
  const session = parsed.session;
  console.log('[selftest] session ok:', session.pairs.length, 'pairs; zh tokens',
    session.pairs.reduce((a, p) => a + (p.zh.tokens || []).length, 0),
    '; en tokens', session.pairs.reduce((a, p) => a + (p.en.tokens || []).length, 0));

  /* ---------- 2. build synthetic RAW RECORDS as the three judges would ---------- */
  const LABELS = ['MRW, indirect', 'MRW, direct', 'MRW, implicit', 'SIM', 'WIDLII'];
  let seed = 42;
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
        if (rnd() > 0.55) continue; // annotate ~55% of candidates
        const roll = rnd();
        let votes;
        if (roll < 0.55) votes = [LABELS[0], LABELS[0], LABELS[0]];        // unanimous indirect
        else if (roll < 0.68) votes = [LABELS[1], LABELS[1], LABELS[1]];   // unanimous direct
        else if (roll < 0.76) votes = [LABELS[2], LABELS[2], LABELS[2]];
        else if (roll < 0.82) votes = [LABELS[3], LABELS[3], LABELS[3]];
        else if (roll < 0.88) votes = [LABELS[4], LABELS[4], LABELS[4]];   // WIDLII
        else if (roll < 0.95) votes = [LABELS[0], LABELS[0], LABELS[1]];   // 2/3 majority -> conf .67
        else votes = [LABELS[0], LABELS[1], LABELS[2]];                    // all differ -> WIDLII .5
        ['judge1', 'judge2', 'judge3'].forEach((role, i) =>
          byRole[role].push(mkAnn(p, lang, t, votes[i])));
      }
    }
  }
  const rawRecords = ['judge1', 'judge2', 'judge3'].map(role =>
    ({ batch_idx: 1, role, attempt: 1, n: byRole[role].length, annotations: byRole[role] }));

  /* ---------- 3. run the page script with shims ---------- */
  const sandbox = {
    document: documentShim,
    localStorage: localStorageShim,
    location: { protocol: 'file:', hash: '', href: 'file://test' },
    fetch: () => Promise.reject(new Error('no network in selftest')),
    navigator: { clipboard: { writeText: async () => {} } },
    window: {},
    Blob: class { constructor(parts, opts) { this.parts = parts; this.type = opts && opts.type; }
      async arrayBuffer() { const all = this.parts.map(p => Buffer.from(p)); return Buffer.concat(all); } },
    URL: { createObjectURL: () => 'blob:fake', revokeObjectURL() {} },
    console, setTimeout, clearTimeout, setInterval, clearInterval,
    AbortController, JSON, Math, Date, Promise,
    TextEncoder, TextDecoder,
    __log: [],
  };
  sandbox.window = sandbox;
  vm.createContext(sandbox);
  try {
    vm.runInContext(code, sandbox, { filename: 'mlg-app.js' });
  } catch (e) {
    console.error('[selftest] FATAL during script eval:', e.stack);
    process.exit(1);
  }
  const S = sandbox.window.__mlg.state();
  console.log('[selftest] script loaded; running=', S.running);

  S.session = session;
  S.rawRecords = rawRecords;
  S.merged = []; S.adjudMeta = null;

  // run the real adjudicator (majority vote / confidence / reliability)
  try {
    sandbox.window.__mlg.parse && await sandbox.window.__mlg.parse(false);
  } catch (e) { /* corpus empty in shim — fine */ }
  S.session = session; S.rawRecords = rawRecords; S.merged = []; // restore in case parse reset them

  // access adjudicate via a fresh eval inside the same sandbox
  try {
    vm.runInContext('adjudicate();', sandbox);
    console.log('[selftest] adjudicate() ok; mode=', S.adjudMeta && S.adjudMeta.mode,
      '; merged=', S.merged.length, '; pending=', S.pending.length);
    console.log('[selftest] reliability: AC1=', S.adjudMeta && S.adjudMeta.gwet_ac1,
      'fleiss=', S.adjudMeta && S.adjudMeta.fleiss_kappa,
      'agreement=', S.adjudMeta && S.adjudMeta.percent_agreement_3judge);
  } catch (e) {
    console.error('[selftest] adjudicate() FAILED:', e.stack);
    process.exit(1);
  }

  // statistics + rendering (this reproduces the browser rendering path)
  try {
    vm.runInContext('computeAndRenderStats();', sandbox);
    const sm = S.summary;
    console.log('[selftest] computeAndRenderStats() ok');
    console.log('[selftest] summary: density zh', sm.zh_metaphor_density_per_1000,
      '/ en', sm.en_metaphor_density_per_1000, '| low conf words', sm.low_confidence_words.length,
      '| contrast', JSON.stringify({ b: sm.pair_contrast.both_metaphorical, z: sm.pair_contrast.zh_only, e: sm.pair_contrast.en_only }));
  } catch (e) {
    console.error('[selftest] computeAndRenderStats() FAILED (this is the browser bug):', e.stack);
    process.exit(1);
  }

  // export the workbook
  try {
    const blob = vm.runInContext('buildWorkbookBlob();', sandbox);
    const buf = Buffer.from(await blob.arrayBuffer());
    const out = path.join(ROOT, '_selftest_output.xlsx');
    fs.writeFileSync(out, buf);
    console.log('[selftest] buildWorkbookBlob() ok ->', out, buf.length, 'bytes');
  } catch (e) {
    console.error('[selftest] buildWorkbookBlob() FAILED:', e.stack);
    process.exit(1);
  }

  // CSV + JSONL exports for completeness
  try {
    const csv = vm.runInContext('exportCsv && 1', sandbox); // presence check
    const rows = vm.runInContext('gatherRows(S.session, S.merged);', sandbox);
    console.log('[selftest] gatherRows ok:', rows.length, 'rows');
    const jsonl = vm.runInContext('S.rawRecords.map(r => JSON.stringify(r)).join("\\n");', sandbox);
    console.log('[selftest] jsonl lines:', jsonl.split('\n').length);
  } catch (e) {
    console.error('[selftest] export helpers FAILED:', e.stack);
    process.exit(1);
  }

  console.log('[selftest] ALL OK');
})().catch(e => { console.error('[selftest] harness error:', e); process.exit(1); });
