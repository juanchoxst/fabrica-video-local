@echo off
chcp 65001 >nul
title Centro de Control del Estudio
cd /d "%~dp0"
where python >nul 2>nul || (
  echo [ERROR] No se encontro Python 3.12 en el sistema.
  echo Instalalo con: winget install -e --id Python.Python.3.12
  pause
  exit /b 1
)
python -B herramientas\menu_estudio.py %*
if errorlevel 1 pause
