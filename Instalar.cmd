@echo off
chcp 65001 >nul
title Instalador del Estudio
cd /d "%~dp0"
where python >nul 2>nul || (
  echo [ERROR] Falta Python 3.12 en este equipo.
  echo Instalalo con: winget install -e --id Python.Python.3.12
  pause
  exit /b 1
)

if not "%~1"=="" (
  python -B herramientas\instalar.py %*
  if errorlevel 1 (pause & exit /b 1)
  echo.
  echo Operacion terminada.
  pause
  exit /b 0
)

echo ========================================================================
echo   INSTALADOR DEL ESTUDIO (Solo necesario en PC nuevo o para reparar)
echo ========================================================================
echo   Instala herramientas en %%LOCALAPPDATA%%\FabricaVideo\runtime-v1
echo   NO borra ni modifica tus proyectos, voces ni videos exportados.
echo ------------------------------------------------------------------------
echo   1. Ver estado actual de modulos instalados (no descarga nada)
echo   2. Instalar / reparar BASE (HyperFrames, GSAP, Three.js, 16 fuentes OFL, OpenCV)
echo   3. Instalar modulo AUDIO (mastering -14 LUFS: Pedalboard + pyloudnorm)
echo   4. Instalar modulo WHISPER (subtitulos palabra por palabra; reusa CUDA si hay VOZ)
echo   5. Instalar modulo VOZ Qwen3-TTS (clonacion de voz CUDA)
echo   6. Instalar modulo LIMPIEZA VOCAL (UVR / audio-separator)
echo   7. Preparar motor MOTION 3D (Three.js + WebGL GPU + fuentes)
echo   8. Instalar modulo PREDICAS YOUTUBE (ligero: NumPy + YouTube API v3 + FFmpeg)
echo   0. Salir
echo ------------------------------------------------------------------------
set /p OP=Elige una opcion (0-8): 

if "%OP%"=="0" exit /b 0
if "%OP%"=="1" set MOD=estado
if "%OP%"=="2" set MOD=base
if "%OP%"=="3" set MOD=audio
if "%OP%"=="4" set MOD=whisper
if "%OP%"=="5" set MOD=voz
if "%OP%"=="6" set MOD=limpieza
if "%OP%"=="7" set MOD=motion3d
if "%OP%"=="8" set MOD=predicas

if not defined MOD (
  echo Opcion invalida.
  pause
  exit /b 1
)

python -B herramientas\instalar.py %MOD%
if errorlevel 1 (pause & exit /b 1)
echo.
echo Instalacion / comprobacion terminada.
pause
