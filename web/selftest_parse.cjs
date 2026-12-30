/* Parse-leniency regression: the corpus parser must accept the real-world
 * formats users paste, not only strict line-by-line interleaving.
 * Cases:
 *   1. strict interleaved zh-en lines (baseline, unchanged behaviour)
 *   2. interleaved with blank lines / blank groups between pairs
 *   3. explicit lang_order hint skips detection entirely
 *   4. mixed single lines  "中文句子 The English sentence."
 *   5. block pairing: two zh lines then two en lines, twice
 *   6. hopeless input still throws — bilingual diagnostic message
 * Also: extractJsonObject repairs common LLM JSON slips. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, 'index.html'), 'utf8');
const protoStart = html.indexOf('id="mipvu-protocol"');
const scriptStart = html.indexOf('<script>', protoStart);
const scriptEnd = html.lastIndexOf('</script>');
const code = html.slice(scriptStart + '<script>'.length, scriptEnd);

/* minimal DOM shim (same approach as selftest.cjs) */
function el() {
  return new Proxy({ style: {}, classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
    addEventListener() {}, appendChild() {}, setAttribute() {}, getBoundingClientRect: () => ({ width: 1200, height: 800 }),
    querySelectorAll: () => [], querySelector: () => el(), innerHTML: '', textContent: '', value: '', dataset: {} },
    { get(t, k) { if (k in t) return t[k]; return undefined; }, set(t, k, v) { t[k] = v; return true; } });
}
const document = {
  getElementById: () => el(),
  querySelector: () => el(),
  querySelectorAll: () => [],
  createElement: () => el(),
  documentElement: el(),
  body: el(),
  addEventListener() {},
};
const localStorage = { _s: {}, getItem(k) { return this._s[k] ?? null; }, setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; } };
const sandbox = {
  document, localStorage, console,
  window: {}, navigator: { userAgent: 'test' },
  performance: { now: () => Date.now() },
  fetch: async () => { throw new Error('network disabled in test'); },
  AbortController: class { constructor() { this.signal = {}; } abort() {} },
  URL: { createObjectURL: () => 'blob:x', revokeObjectURL() {} },
  Blob: class {}, FileReader: class {},
  setTimeout, clearTimeout, setInterval, clearInterval,
  TextDecoder: class { decode() { return ''; } },
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);

let fails = 0, n = 0;
function ok(cond, label) {
  n++;
  if (cond) console.log(`  ok: ${label}`);
  else { fails++; console.log(`  FAIL: ${label}`); }
}

try {
  vm.runInContext(code, sandbox, { filename: 'app.js' });
} catch (e) {
  console.error('script load failed:', e.message);
  process.exit(1);
}
const P = s => vm.runInContext(s, sandbox);

/* ---- 1. strict baseline ---- */
{
  const pairs = P(`parseInterleavedText('这家公司实现了盈利。\\nThe company made profits.\\n市场份额扩大了。\\nThe market share expanded.', 'auto')`);
  ok(pairs.length === 2, 'strict interleaved: 2 pairs');
  ok(pairs[0].zh === '这家公司实现了盈利。' && pairs[0].en === 'The company made profits.', 'strict interleaved: pair order zh-en');
}
/* ---- 2. blank lines between pairs ---- */
{
  const text = '这家公司实现了盈利。\n\nThe company made profits.\n\n市场份额扩大了。\n\nThe market share expanded.\n';
  const pairs = P(`parseInterleavedText(${JSON.stringify(text)}, 'auto')`);
  ok(pairs.length === 2, 'blank lines ignored: 2 pairs');
}
/* ---- 3. explicit order hint with an ambiguous corpus ---- */
{
  // two zh lines then two en lines: strict detection fails → block pairing
  // under the explicit hint produces ONE pair of merged blocks
  const text = '这家公司实现了盈利。\n市场份额扩大了。\nThe company made profits.\nThe market share expanded.';
  const pairs = P(`parseInterleavedText(${JSON.stringify(text)}, 'zh-en')`);
  ok(pairs.length === 1, 'explicit zh-en hint + block layout: 1 merged pair (no detection throw)');
  ok(pairs[0].zh.includes('盈利') && pairs[0].zh.includes('市场份额'), 'explicit zh-en hint: zh block correct');
  ok(pairs[0].en.includes('profits') && pairs[0].en.includes('share'), 'explicit zh-en hint: en block correct');
}
/* ---- 4. mixed single lines ---- */
{
  const text = '这家公司实现了盈利。The company made profits.\n市场份额扩大了。The market share expanded.';
  const pairs = P(`parseInterleavedText(${JSON.stringify(text)}, 'auto')`);
  ok(pairs.length === 2, 'mixed zh+En single lines: 2 pairs');
  ok(pairs[0].zh.includes('盈利') && pairs[0].en.includes('profits'), 'mixed single lines: split at script boundary');
}
/* ---- 5. block pairing (auto) ---- */
{
  const text = '这家公司实现了盈利。\n营收增长了。\nThe company made profits.\nRevenue grew.\n市场份额扩大了。\n成本下降了。\nThe market share expanded.\nCosts fell.';
  const pairs = P(`parseInterleavedText(${JSON.stringify(text)}, 'auto')`);
  ok(pairs.length === 2, 'block pairing (auto): 2 pairs from 4 alternating blocks');
  ok(pairs[0].zh.includes('营收') && pairs[0].en.includes('Revenue'), 'block pairing: correct zh/en assignment');
}
/* ---- 6. hopeless input still throws with bilingual diagnostics ---- */
{
  let threw = false, msg = '';
  try { P(`parseInterleavedText('hello world\\nfoo bar\\nbaz qux', 'auto')`); }
  catch (e) { threw = true; msg = String(e.message); }
  ok(threw, 'hopeless input throws');
  ok(/语料解析失败/.test(msg) && /Expected format/.test(msg), 'bilingual diagnostic present');
}
/* ---- 7. extractJsonObject lenient repairs ---- */
{
  const withNewline = '{"a": "line1\nline2"}';
  const r1 = P(`extractJsonObject(${JSON.stringify(withNewline)})`);
  ok(r1 && r1.a === 'line1\nline2', 'extractJsonObject: real newline inside string repaired');
  const r2 = P(`extractJsonObject('{"list": [1, 2, 3,]}')`);             // trailing comma
  ok(r2 && r2.list.length === 3, 'extractJsonObject: trailing comma repaired');
  const fenced = 'prefix prose\n```json\n{"ok": true}\n```\ntrailing prose';
  const r3 = P(`extractJsonObject(${JSON.stringify(fenced)})`);
  ok(r3 && r3.ok === true, 'extractJsonObject: fenced JSON with prose');
  const r4 = P(`extractJsonObject('{"annotations": [{"pair_id": 1, "word": "x"')`); // truncated — hopeless
  ok(r4 === null, 'extractJsonObject: truncated JSON without closing brace stays null');
}

console.log(fails ? `\n${fails} FAILED of ${n}` : `\nALL OK (${n} checks)`);
process.exit(fails ? 1 : 0);
