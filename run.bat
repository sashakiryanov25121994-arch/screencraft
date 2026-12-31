@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PYEXE="
if exist "%~dp0python\python.exe" set "PYEXE=%~dp0python\python.exe"
if not defined PYEXE (python --version >nul 2>nul && set "PYEXE=python")
if not defined PYEXE (py -3 --version >nul 2>nul && set "PYEXE=py -3")

if not defined PYEXE (
    echo [ERROR] No Python found.
    echo FIX: run 1_setup_all.bat
    pause
    exit /b 1
)

"%PYEXE%" screencraft.pyw
pause
