@echo off
cd /d "%~dp0"
if not exist .venv python -m venv .venv
.venv\Scripts\python -c "import ortools, fastapi, uvicorn, openpyxl, multipart, pdfplumber" 2>nul || .venv\Scripts\python -m pip install -r requirements.txt
set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Ollama"
if not defined TIMETABLE_MODEL set "TIMETABLE_MODEL=qwen3.5:4b"
where ollama >nul 2>nul
if errorlevel 1 (
  echo The chat needs Ollama, a free program that runs the language model on this PC.
  echo Install it from https://ollama.com/download and start this file again.
) else (
  ollama show %TIMETABLE_MODEL% >nul 2>nul || (
    echo Downloading the language model %TIMETABLE_MODEL%. The default one is about 3.4 GB. This happens once.
    ollama pull %TIMETABLE_MODEL%
  )
)
.venv\Scripts\python app.py
pause
