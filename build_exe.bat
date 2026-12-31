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
    echo FIX: run 1_setup_all.bat - it downloads and installs Python automatically.
    pause
    exit /b 1
)

echo Using Python: %PYEXE%
echo Building ScreenCraft.exe...
"%PYEXE%" -m PyInstaller --onefile --windowed --name ScreenCraft ^
  --collect-all customtkinter ^
  --collect-all mss ^
  --hidden-import pynput.keyboard._win32 ^
  --hidden-import pynput.mouse._win32 ^
  screencraft.pyw
if errorlevel 1 (
    echo [ERROR] Build failed. See messages above.
    pause
    exit /b 1
)
echo.
echo [OK] Your program: dist\ScreenCraft.exe
pause
