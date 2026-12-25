@echo off
cd /d %~dp0
if not exist .venv (
  py -m venv .venv
)
.venv\Scripts\pip install --retries 10 --timeout 120 -r requirements.txt
.venv\Scripts\python main.py
pause
