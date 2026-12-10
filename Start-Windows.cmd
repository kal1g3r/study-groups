@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto :failed
)
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto :failed
".venv\Scripts\python.exe" -m src.seed || goto :failed
echo Open http://127.0.0.1:8000 in your browser. Stop with Ctrl+C.
".venv\Scripts\python.exe" -m flask --app src.web:create_app run --port 8000
exit /b
:failed
echo Check that Python 3.12 is installed and packages can be downloaded.
pause
exit /b 1
