@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYEXE="
if exist "python\pythonw.exe" set "PYEXE=python\pythonw.exe"
if not defined PYEXE (
  if exist "python\python.exe" set "PYEXE=python\python.exe"
)
if not defined PYEXE (
  where pythonw >nul 2>nul
  if not errorlevel 1 set "PYEXE=pythonw"
)
if not defined PYEXE (
  where python >nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
  echo [ERROR] Python not found. Run 1_setup_all.bat first.
  pause
  exit /b 1
)
start "" "%PYEXE%" screencraft.pyw
