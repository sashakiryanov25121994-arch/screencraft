@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  ScreenCraft: installing libraries...
echo ============================================
set "PYEXE="
if exist "python\python.exe" set "PYEXE=python\python.exe"
if not defined PYEXE (
  where python >nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)
if not defined PYEXE (
  where py >nul 2>nul
  if not errorlevel 1 set "PYEXE=py"
)
if not defined PYEXE (
  echo [ERROR] Python not found. Run 1_setup_all.bat first
  pause
  exit /b 1
)
echo Using Python: %PYEXE%
"%PYEXE%" -m pip install --upgrade pip
"%PYEXE%" -m pip install -r requirements.txt
echo Libraries installed.
pause
