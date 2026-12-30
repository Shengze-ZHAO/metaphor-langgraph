@echo off
rem Double-click launcher for the Metaphor LangGraph web console.
rem Serves web/index.html + CORS-free LLM proxy at http://127.0.0.1:8765
rem
rem IMPORTANT: prefer `uv run` — the repo's jieba tokenizer lives in the uv
rem environment. A bare system `python` may start the proxy fine but then
rem /health reports parse:false (jieba missing) and the console falls back to
rem approximate browser tokenization.
cd /d "%~dp0"
where uv >nul 2>nul
if %errorlevel%==0 (
  uv run python "%~dp0server.py" %*
  goto :eof
)
where python >nul 2>nul
if %errorlevel%==0 (
  python "%~dp0server.py" %*
  goto :eof
)
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 "%~dp0server.py" %*
  goto :eof
)
echo Python was not found on PATH.
echo Install Python, or run:  uv run python "%~dp0server.py"
pause
