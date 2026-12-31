#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""web/server.py — zero-dependency local companion server for the Metaphor
LangGraph web console (web/index.html).

Why it exists:
  * Some OpenAI-compatible endpoints (e.g. intranet vLLM servers) do not send
    CORS headers, so the browser cannot call them directly. /api/proxy relays
    requests and streams the (SSE) response back without any CORS restriction.
  * /api/parse runs the repo's own parse_input pipeline (jieba tokenization +
    domain lexicon + LL keyness) so the web console shows the exact same
    tokens/statistics as the CLI. If the repo packages are not importable,
    the page falls back to its browser-only approximation.

Endpoints:
  GET  /            -> web/index.html (served from this directory)
  GET  /health      -> {"ok": true, "parse": bool, "tokenizer": "..."}
  POST /api/parse   -> {"text": ..., "lang_order": null|"zh-en"|"en-zh"}
  POST /api/probe   -> {"url": ..., "headers": {...}} -> {"status": n, "body": str}
  POST /api/proxy   -> {"url": ..., "headers": {...}, "payload": {...}} -> streams upstream

Run:
  python web/server.py [--port 8765] [--no-open]
(the console is then served at http://127.0.0.1:8765)
"""
import argparse
import json
import os
import socket
import sys
import tempfile
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = Path(__file__).resolve().parent / "index.html"

DIAG_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>diag</title></head>
<body style="margin:0;font:12px/1.5 monospace;background:#111;color:#0f0;padding:8px">
<div id="out">running diagnostics...</div>
<iframe id="f" src="/" style="width:98vw;height:70vh;border:2px solid #0f0"></iframe>
<textarea id="d" style="width:98vw;height:55vh;background:#111;color:#0f0;border:1px solid #0f0;font:12px/1.5 monospace"></textarea>
<script>
const f = document.getElementById('f');
f.onload = () => {
  try {
    const w = f.contentWindow, d = f.contentDocument;
    const q = s => d.querySelector(s);
    const ra = q('#run-area'), es = q('#empty-state'), sec = q('.result-panel');
    const S = (w.__mlg && w.__mlg.state) ? w.__mlg.state() : null;
    const info = {
      readyState: d.readyState,
      layoutCols: getComputedStyle(q('.layout')).gridTemplateColumns,
      viewport: w.innerWidth + 'x' + w.innerHeight,
      docScroll: d.documentElement.scrollWidth + 'x' + d.documentElement.scrollHeight,
      resultPanel: sec ? { rect: JSON.stringify(sec.getBoundingClientRect()), display: getComputedStyle(sec).display } : 'NOT FOUND',
      runArea: ra ? { classes: ra.className, display: getComputedStyle(ra).display,
        rect: JSON.stringify(ra.getBoundingClientRect()), childCount: ra.children.length,
        scrollH: ra.scrollHeight } : 'NOT FOUND',
      emptyState: es ? { classes: es.className, display: getComputedStyle(es).display } : 'NOT FOUND',
      stepperChildren: ra ? ra.querySelector('#stepper').children.length : -1,
      tabsCount: d.querySelectorAll('#tabs .tab').length,
      exportButtons: d.querySelectorAll('[id^=export-]').length,
      statusText: q('#task-status') ? q('#task-status').textContent : '?',
      pairsHTMLlen: q('#pairs') ? q('#pairs').innerHTML.length : -1,
      stateRunning: S ? S.running : 'no __mlg',
      stateMerged: S ? (S.merged || []).length : -1,
      stateSummary: S ? (S.summary ? 'present' : 'null') : -1,
      corpusLen: q('#corpus-text') ? q('#corpus-text').value.length : -1,
      parsePreview: q('#parse-preview') ? q('#parse-preview').textContent.slice(0, 120) : '?',
      lastrunRaw: (() => { try { const v = w.localStorage.getItem('mlg.lastrun.v1'); if (!v) return 'NULL';
        const j = JSON.parse(v);
        return JSON.stringify({ generated: j.generated, merged: (j.merged || []).length,
          pending: (j.pending || []).length, fatalError: j.fatalError || '(none)',
          rawRecords: (j.rawRecords || []).map(r => ({ role: r.role, n: r.n, attempt: r.attempt, err: (r.error || '').slice(0, 120) })),
          summary: j.summary ? { dzh: j.summary.zh_metaphor_density_per_1000, den: j.summary.en_metaphor_density_per_1000 } : null,
          reportLen: (j.reportMd || '').length,
          configKey: (j.config || {}).apiKey ? 'present' : 'empty' });
      } catch (e) { return 'ERR:' + e.message; } })(),
      cfgRaw: (() => { try { const v = w.localStorage.getItem('mlg.config.v1'); if (!v) return 'NULL';
        const j = JSON.parse(v); if (j && j.apiKey) j.apiKey = '<redacted ' + j.apiKey.slice(0, 5) + '...>';
        return JSON.stringify(j).slice(0, 400); } catch (e) { return 'ERR:' + e.message; } })(),
      logTail: (() => { try { return q('#log') ? q('#log').textContent.slice(-800) : ''; } catch (e) { return ''; } })(),
    };
    document.getElementById('d').value = JSON.stringify(info, null, 1);
    document.getElementById('out').textContent = 'DIAG OK';
  } catch (e) {
    document.getElementById('d').value = 'DIAG ERROR: ' + e.message + '\\n' + (e.stack || '');
    document.getElementById('out').textContent = 'DIAG FAILED';
  }
};
</script></body></html>"""

DIAG2_INJECT = """<div style="position:fixed;bottom:0;left:0;right:0;z-index:99999;background:#111;color:#0f0;font:11px/1.4 monospace;padding:4px">
<span id="d2out">diag2 running...</span>
<button id="d2hide" style="float:right">hide</button>
</div>
<script>
window.__d2errs = [];
window.addEventListener('error', e => { window.__d2errs.push(String(e.message) + ' @' + (e.filename||'') + ':' + (e.lineno||'')); });
window.addEventListener('unhandledrejection', e => { window.__d2errs.push('REJECTION: ' + String(e.reason && e.reason.message || e.reason)); });
function __d2run() {
  try {
    const rp = document.querySelector('.result-panel');
    const es = document.getElementById('empty-state');
    const ra = document.getElementById('run-area');
    const tp = document.getElementById('task-status');
    const info = {
      cssViewport: document.documentElement.clientWidth + 'x' + document.documentElement.clientHeight,
      docScrollH: document.documentElement.scrollHeight,
      sections: document.querySelectorAll('section').length,
      resultPanel: rp ? { classes: rp.className, display: getComputedStyle(rp).display,
        rect: JSON.stringify(rp.getBoundingClientRect()), innerLen: rp.innerHTML.length } : 'NOT FOUND',
      emptyState: es ? { classes: es.className, display: getComputedStyle(es).display } : 'NOT FOUND',
      runArea: ra ? { classes: ra.className, display: getComputedStyle(ra).display } : 'NOT FOUND',
      taskStatus: tp ? tp.textContent : 'NOT FOUND',
      layout: (() => { const l = document.querySelector('.layout'); return l ? getComputedStyle(l).gridTemplateColumns : 'no layout'; })(),
      jsErrors: window.__d2errs,
    };
    document.getElementById('d2out').textContent = JSON.stringify(info);
    document.getElementById('d2out').style.color = '#0f0';
  } catch (e) {
    document.getElementById('d2out').textContent = 'DIAG2 ERR: ' + e.message;
    document.getElementById('d2out').style.color = '#f44';
  }
}
setTimeout(__d2run, 2500);
document.getElementById('d2hide').addEventListener('click', function () {
  const bar = this.parentElement; bar.style.display = 'none';
});

/* automated functional test: language toggle, layout collapse, metrics tab, stage I/O modal */
setTimeout(async () => {
  try {
    const r = {};
    const h1 = document.querySelector('h1');
    r.h1_before = h1 ? h1.textContent.trim().slice(0, 40) : 'NO H1';
    const lt = document.getElementById('lang-toggle');
    if (lt) { lt.click(); await new Promise(res => setTimeout(res, 400)); }
    r.h1_after_zh = h1 ? h1.textContent.trim().slice(0, 40) : 'NO H1';
    r.lang_btn_after = lt ? lt.textContent : 'NO BTN';
    r.start_btn_zh = (document.getElementById('start-button') || {}).textContent;
    const ci = document.getElementById('collapse-input');
    if (ci) { ci.click(); await new Promise(res => setTimeout(res, 200)); }
    r.body_collapsed = document.body.className;
    if (ci) { ci.click(); await new Promise(res => setTimeout(res, 200)); }
    r.body_restored = document.body.className;
    if (lt) { lt.click(); await new Promise(res => setTimeout(res, 400)); }
    r.h1_back_en = h1 ? h1.textContent.trim().slice(0, 40) : 'NO H1';
    r.tabs = Array.from(document.querySelectorAll('#tabs .tab')).map(t => t.dataset.tab).join(',');
    r.stages = document.querySelectorAll('#stepper .stage').length;
    r.metrics_pane = !!document.getElementById('pane-metrics');
    r.metrics_cards = !!document.getElementById('metrics-cards');
    const st = (window.__mlg && window.__mlg.state) ? window.__mlg.state() : null;
    r.presets = st ? Object.keys(st.config ? {} : {}).length + (document.querySelectorAll('.preset').length) : document.querySelectorAll('.preset').length;
    r.fullview_btn = !!document.getElementById('fullscreen-tab');
    // stage I/O modal smoke test
    window.__mlg && window.__mlg.state && (() => { const S = window.__mlg.state(); S.nodeIO.parse = { input: 'TEST-IN', output: 'TEST-OUT', at: '09:00:00' }; })();
    if (window.__mlg && window.__mlg.state) {
      const S = window.__mlg.state();
      document.querySelectorAll('#stepper .stage')[0] && document.querySelectorAll('#stepper .stage')[0].click();
      await new Promise(res => setTimeout(res, 200));
      r.modal_open = !document.getElementById('node-modal').classList.contains('hidden');
      r.modal_title = document.getElementById('node-modal-title').textContent.slice(0, 30);
      document.getElementById('node-modal-close').click();
      r.modal_closed = document.getElementById('node-modal').classList.contains('hidden');
    }
    document.getElementById('d2out').textContent = 'FUNCTEST ' + JSON.stringify(r);
    document.getElementById('d2out').style.color = '#0f0';
    document.title = 'FT ' + JSON.stringify(r).slice(0, 400);
  } catch (e) {
    document.getElementById('d2out').textContent = 'FUNCTEST ERR: ' + e.message;
    document.getElementById('d2out').style.color = '#f44';
    document.title = 'FT-ERR ' + e.message.slice(0, 200);
  }
}, 4000);
</script>"""

# Make the repo importable (for the exact jieba-based parse path)
sys.path.insert(0, str(ROOT / "src"))

PARSE_READY = False
PARSE_ERROR = ""
try:
    # jieba is imported lazily *inside* parse_input at call time, so a missing
    # jieba would only blow up on the first /api/parse request. Probe it here
    # so /health reports the truth before any request is made.
    import jieba  # noqa: F401
    from metaphor_langgraph.deterministic.parse_input import (  # noqa: F401
        build_session, parse_interleaved_txt,
    )
    PARSE_READY = True
except Exception as _e:  # pragma: no cover - environment without the repo deps
    PARSE_ERROR = str(_e)


def repo_parse(text: str, lang_order=None) -> dict:
    fd, tmp = tempfile.mkstemp(suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        pairs = parse_interleaved_txt(tmp, lang_order)
        return build_session(pairs, "web console paste (server jieba)")
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def repo_parse_pairs(pairs: list) -> dict:
    """Tokenize units already split by the browser (lenient/monolingual aware).

    The frontend owns corpus segmentation and boundary detection; this endpoint
    only contributes exact jieba tokenization. Either side of a unit may be
    empty (monolingual text) — build_session handles empty sides gracefully.
    """
    clean = [{"zh": str(p.get("zh") or ""), "en": str(p.get("en") or "")}
             for p in (pairs or []) if isinstance(p, dict)]
    if not clean:
        raise ValueError("pairs is empty")
    return build_session(clean, "web console paste (server jieba)")


def relay(url: str, headers: dict, payload=None, timeout: int = 600):
    """Forward the request; return (status, content-type, file-like response).

    HTTPError is returned as a response too, so API error bodies stream back
    to the browser with their original status code.
    """
    req = urllib.request.Request(url)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req.add_header("Content-Type", "application/json")
    try:
        resp = urllib.request.urlopen(req, data=data, timeout=timeout)
    except urllib.error.HTTPError as e:
        resp = e  # file-like; read() yields the error body
    status = getattr(resp, "status", None) or getattr(resp, "code", 0)
    ctype = resp.headers.get("Content-Type", "application/json") if resp.headers else "application/json"
    return status, ctype, resp


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # connection close delimits streamed bodies

    def log_message(self, fmt, *args):  # quieter request log
        sys.stderr.write("[server] %s\n" % (fmt % args))

    def end_headers(self):
        # CORS: the console may be opened as a local file (file://) or from
        # another origin while this server runs on the default port — the
        # proxy endpoints are only reachable cross-origin if we allow it.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Expose-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            body = INDEX.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/health":
            self._send_json({"ok": True, "parse": PARSE_READY,
                             "tokenizer": "jieba" if PARSE_READY else "unavailable",
                             "error": "" if PARSE_READY else PARSE_ERROR})
        elif path in ("/diag", "/diag2"):
            if path == "/diag":
                body = DIAG_HTML.encode("utf-8")
            else:
                # Full index.html with a layout-diagnostic script injected before </body>
                src = INDEX.read_text(encoding="utf-8")
                body = src.replace("</body>", DIAG2_INJECT + "</body>", 1).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
        else:
            self._send_json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        body = self._read_body()
        if path == "/api/parse":
            if not PARSE_READY:
                self._send_json({"available": False, "error": PARSE_ERROR})
                return
            try:
                if isinstance(body.get("pairs"), list):
                    # units pre-split by the browser (monolingual / lenient aware)
                    session = repo_parse_pairs(body["pairs"])
                else:
                    session = repo_parse(body.get("text", ""), body.get("lang_order"))
                self._send_json({"available": True, "session": session})
            except SystemExit as e:  # parse_interleaved_txt raises SystemExit on bad format
                self._send_json({"available": False, "error": str(e)})
            except Exception as e:
                self._send_json({"available": False, "error": f"{type(e).__name__}: {e}"})
        elif path == "/api/probe":
            try:
                status, _ctype, resp = relay(body.get("url", ""), body.get("headers") or {}, timeout=20)
                text = resp.read(65536).decode("utf-8", "ignore")
                try:
                    resp.close()
                except Exception:
                    pass
                self._send_json({"status": status, "body": text})
            except Exception as e:
                self._send_json({"status": 0, "error": f"{type(e).__name__}: {e}"})
        elif path == "/api/proxy":
            payload = body.get("payload") or {}
            pk = payload.get("payload") if isinstance(payload, dict) and isinstance(payload.get("payload"), dict) else payload
            try:
                thinking = (pk or {}).get("thinking")
                print(f"[proxy] -> {body.get('url')} | model={ (pk or {}).get('model') } | max_tokens={ (pk or {}).get('max_tokens') } | thinking={thinking}", flush=True)
            except Exception:
                pass
            try:
                status, ctype, resp = relay(body.get("url", ""), body.get("headers") or {},
                                            payload, timeout=300)
            except Exception as e:
                self._send_json({"status": 0, "error": f"{type(e).__name__}: {e}"}, 502)
                return
            print(f"[proxy] <- status {status} ({ctype})", flush=True)
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                while True:
                    chunk = resp.read(1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
            except Exception:
                pass  # client aborted or upstream closed mid-stream
            finally:
                try:
                    resp.close()
                except Exception:
                    pass
        else:
            self._send_json({"error": "not found"}, 404)


def main():
    ap = argparse.ArgumentParser(description="Metaphor LangGraph web console server")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1",
                    help="bind address; use 0.0.0.0 to share the console on the company LAN")
    ap.add_argument("--no-open", action="store_true", help="do not auto-open the browser")
    args = ap.parse_args()
    print(f"[server] Metaphor LangGraph web console -> http://{args.host}:{args.port}/")
    print(f"[server] parse pipeline: {'ready (jieba + domain lexicon)' if PARSE_READY else 'unavailable: ' + PARSE_ERROR}")
    if args.host == "0.0.0.0":
        print("[server] LAN sharing enabled — colleagues on the company network can open:")
        try:
            for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
                print(f"[server]   http://{ip}:{args.port}/")
        except Exception:
            pass
        print("[server] pretty hostname (like af-mqm's http://192.168.0.67:18183 or http://metaphor.zsz.edu.cn):")
        print("[server]   1) ask IT to add an internal DNS record  metaphor.zsz.edu.cn  ->  this machine's IP, or")
        print("[server]   2) add '<this-ip>  metaphor.zsz.edu.cn' to each colleague's hosts file (no DNS needed).")
    print("[server] press Ctrl+C to stop")
    httpd = ThreadingHTTPServer((args.host, args.port), Handler)
    if not args.no_open:
        try:
            webbrowser.open(f"http://127.0.0.1:{args.port}/")
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[server] bye")


if __name__ == "__main__":
    main()
