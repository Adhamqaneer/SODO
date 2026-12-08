@echo off
setlocal
set "musicdesk_python=%~dp0.runtime\python\tools\pythonw.exe"
if exist "%musicdesk_python%" goto launch
set "musicdesk_python=%~dp0.venv\Scripts\pythonw.exe"
if exist "%musicdesk_python%" goto launch
echo Set up the Python environment as described in README.md, then try again.
pause
exit /b 1

:launch
start "" "%musicdesk_python%" "%~dp0app.py"
