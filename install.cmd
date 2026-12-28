@echo off
setlocal
python -X utf8 "%~dp0scripts\manage.py" install --mcp
if errorlevel 1 goto finish
"%~dp0.venv\Scripts\acgh.exe" --help
:finish
pause
