/* Proxy-banner regression: when an intranet model host is alive but CORS-
 * blocked and the local proxy is down, the console must show the orange
 * "network reachable — needs local proxy" guidance (NOT a red "unreachable").
 * Also covers the fully-down case (red) and the recovered case (green).
 * Simulates fetch behaviour with a scriptable mock. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
const protoStart = html.indexOf('id="mipvu-protocol"');
const scriptStart = html.indexOf('<script>', protoStart);
const scriptEnd = html.lastIndexOf('</script>');
const code = html.slice(scriptStart + '<script>'.length, scriptEnd);

/* ---------- DOM shim with capture ---------- */
const captured = {};
function fakeEl(id) {
  return {
    id, innerHTML: '', textContent: '', value: '', type: 'button',
    disabled: false, dataset: {}, href: '', download: '', className: '',
    classList: {
      _s: new Set(),
      add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); },
      toggle(c) { this._s.has(c) ? this._s.delete(c) : this._s.add(c); },
      contains(c) { return this._s.has(c); },
    },
    addEventListener() {}, appendChild() {}, remove() {}, click() {},
    focus() {}, files: null, querySelector() { return null; },
    childNodes: [], removeChild() {}, firstChild: null, lastChild: null,
  };
}
const els = new Map();
const $ = sel => { const k = String(sel); if (!els.has(k)) els.set(k, fakeEl(k)); return els.get(k); };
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

/* ---------- fetch mock: scriptable per-scenario ---------- */
let MODE = 'proxy-down';   // 'proxy-down' | 'all-down' | 'proxy-up'
const A100_MODELS = JSON.stringify({ object: 'list', data: [{ id: 'Qwen4-35B-A3B' }] });
function makeFetch() {
  return async (url, opts = {}) => {
    const u = String(url);
    if (MODE === 'proxy-up' && (u.startsWith('http://127.0.0.1:8765') || u.startsWith('/api/') || u === '/health')) {
      if (u.endsWith('/health')) return { ok: true, json: async () => ({ ok: true, parse: true, tokenizer: 'jieba' }) };
      if (u.endsWith('/api/probe')) return { ok: true, json: async () => ({ status: 200, body: A100_MODELS }) };
    }
    // direct call to the intranet host
    if (/192\.168\.0\.(194|213)/.test(u)) {
      if ((opts.mode || 'cors') === 'no-cors') {
        if (MODE === 'all-down') throw new TypeError('Failed to fetch');
        return { opaque: true };   // network-level success
      }
      throw new TypeError('Failed to fetch (CORS)');   // cors-mode always blocked for intranet
    }
    // direct call to any other host (deepseek etc.): pretend fine
    if ((opts.mode || 'cors') === 'no-cors') return { opaque: true };
    return { ok: true, status: 200, json: async () => ({ data: [{ id: 'x' }] }), text: async () => '{}' };
  };
}

const sandbox = {
  document: documentShim, localStorage: localStorageShim, console,
  navigator: { userAgent: 'test', clipboard: null },
  performance: { now: () => Date.now() },
  fetch: null,
  AbortController: class { constructor() { this.signal = {}; } abort() {} },
  URL: { createObjectURL: () => 'blob:x', revokeObjectURL() {} },
  Blob: class {}, FileReader: class {},
  setTimeout, clearTimeout, setInterval, clearInterval,
  TextDecoder: class { decode() { return ''; } },
  location: { protocol: 'http:', origin: 'http://127.0.0.1:8765' },
  open: () => {},
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);

let fails = 0, n = 0;
const ok = (cond, label) => { n++; if (cond) console.log('  ok: ' + label); else { fails++; console.log('  FAIL: ' + label); } };

sandbox.fetch = makeFetch();
try { vm.runInContext(code, sandbox, { filename: 'app.js' }); }
catch (e) { console.error('script load failed:', e.message); process.exit(1); }
const P = s => vm.runInContext(s, sandbox);

(async () => {
  /* ---- scenario 1: proxy down, intranet host alive (CORS blocked) ---- */
  MODE = 'proxy-down';
  sandbox.fetch = makeFetch();
  await P(`probeAll()`);
  const pr = P(`S.probe.a100`);
  ok(pr && pr.cls === 'warn', 'a100 = warn (not red) when host alive but CORS-blocked');
  ok(/start-console-nocors\.bat|local proxy|本地代理/i.test(pr.detail), 'a100 detail offers the nocors launcher / proxy fallback: ' + (pr && pr.detail));
  ok(P(`S.corsBlocked.has('a100')`) === true, 'corsBlocked tracks a100');
  P(`renderProxyBanner()`);
  const banner = $('#proxy-banner');
  const bannerText = $('#proxy-banner-text');
  ok(!banner.classList.contains('hidden'), 'proxy banner visible when proxy down');
  ok(/server\.py/.test(bannerText.innerHTML), 'banner shows the start command');
  ok(/不是模型故障|not an outage/i.test(bannerText.innerHTML), 'banner clarifies it is not an outage');

  /* ---- scenario 2: everything down (host really unreachable) ---- */
  MODE = 'all-down';
  sandbox.fetch = makeFetch();
  await P(`probeAll()`);
  const pr2 = P(`S.probe.a100`);
  ok(pr2 && pr2.cls === 'bad', 'a100 = bad when no network response at all');
  ok(/no response|unreachable/i.test(pr2.detail), 'red detail says no response: ' + (pr2 && pr2.detail));
  P(`renderProxyBanner()`);
  ok($('#proxy-banner').classList.contains('hidden'), 'proxy banner hidden when host is truly down');

  /* ---- scenario 3: proxy started, re-probe turns green ---- */
  MODE = 'proxy-up';
  sandbox.fetch = makeFetch();
  await P(`probeAll()`);
  const pr3 = P(`S.probe.a100`);
  ok(pr3 && pr3.cls === 'ok', 'a100 = ok via local proxy after re-probe');
  ok(P(`S.corsBlocked.size`) === 0, 'corsBlocked cleared');
  P(`renderProxyBanner()`);
  ok($('#proxy-banner').classList.contains('hidden'), 'proxy banner hidden after recovery');

  console.log(fails ? `\n${fails} FAILED of ${n}` : `\nALL OK (${n} checks)`);
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error('harness error:', e); process.exit(1); });
