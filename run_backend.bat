@echo off
cd /d "%~dp0backend"
if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat
rem NOTE: no --reload on purpose (reload restarts the server while a request runs)
python -m uvicorn main:app --host 127.0.0.1 --port 8000
pause
