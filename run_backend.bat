@echo off
cd /d "%~dp0"
py -m venv .venv
call .venv\Scripts\activate
py -m pip install -r requirements.txt
if not exist .env copy .env.example .env
py -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
