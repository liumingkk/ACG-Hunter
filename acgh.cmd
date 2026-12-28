@echo off
setlocal
if exist "%~dp0.venv\Scripts\acgh.exe" (
  "%~dp0.venv\Scripts\acgh.exe" %*
) else (
  set "PYTHONPATH=%~dp0src"
  python -B -X utf8 -m acg_hunter %*
)
