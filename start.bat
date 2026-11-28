@echo off
title Nissan Kicks 2022 PRO Scanner (ELM327 WiFi)
cd /d "%~dp0"
echo Iniciando servidor PRO Scanner para Nissan Kicks 2022 MT...
echo Abre en tu navegador: http://localhost:8000
start "" http://localhost:8000
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
pause
