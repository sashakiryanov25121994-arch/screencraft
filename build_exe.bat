@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist python\python.exe (set PYEXE=python\python.exe) else (
  where python >nul 2>nul && (set PYEXE=python) || (
    where py >nul 2>nul && (set PYEXE=py) || (
      echo [ERROR] Python not found. Run 1_setup_all.bat first.
      pause & exit /b 1)))
echo Using Python: %PYEXE%
%PYEXE% -m pip install -q pyinstaller
%PYEXE% -m PyInstaller --onefile --windowed --name ScreenCraft --collect-all customtkinter --collect-all mss --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 screencraft.pyw
echo.
if exist dist\ScreenCraft.exe (echo [OK] dist\ScreenCraft.exe ready.) else (echo [ERROR] Build failed - see text above.)
pause
