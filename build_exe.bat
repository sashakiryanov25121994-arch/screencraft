@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  ScreenCraft: building ScreenCraft.exe ...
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
  echo [ERROR] Python is not installed or hidden by the Microsoft Store stub.
  echo FIX 1: Install Python from https://www.python.org/downloads/
  echo        and CHECK the box "Add python.exe to PATH" in the installer.
  echo FIX 2: Or run 1_setup_all.bat - it installs Python automatically.
  pause
  exit /b 1
)
echo Using Python: %PYEXE%
"%PYEXE%" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
  echo [ERROR] pip install failed
  pause
  exit /b 1
)
"%PYEXE%" -m PyInstaller --noconfirm --windowed --onedir --name ScreenCraft --collect-all customtkinter --collect-all mss --hidden-import keyboard --hidden-import pystray screencraft.pyw
if errorlevel 1 (
  echo [ERROR] Build failed. See messages above.
  pause
  exit /b 1
)
echo.
echo Done! The exe is here: dist\ScreenCraft\ScreenCraft.exe
echo Copy the WHOLE dist\ScreenCraft folder anywhere you like.
pause
