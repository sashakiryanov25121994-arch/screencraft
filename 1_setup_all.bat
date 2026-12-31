@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set PYEXE=python\python.exe

if exist "%PYEXE%" goto :install

echo ============================================
echo  ScreenCraft: one-click setup
echo ============================================
echo [1/3] Downloading Python 3.11 (~26 MB)...
if not exist python_installer.exe (
    curl -L -o python_installer.exe https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe
    if errorlevel 1 goto :err_dl
)
echo [1/3] Installing Python locally (no admin, no PATH changes)...
python_installer.exe /quiet TargetDir="%~dp0python" Include_pip=1 Include_launcher=0 AssociateFiles=0 Shortcuts=0 PrependPath=0
if errorlevel 1 goto :err_inst
del python_installer.exe 2>nul

:install
if not exist "%PYEXE%" goto :err_nopy
echo Using Python: %PYEXE%
echo [2/3] Installing libraries...
"%PYEXE%" -m pip install --upgrade pip >nul 2>nul
"%PYEXE%" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :err_pip
echo [3/3] Building EXE...
"%PYEXE%" -m PyInstaller --onefile --windowed --name ScreenCraft --collect-all customtkinter --collect-all mss --hidden-import pynput.keyboard._win32 --hidden-import pynput.mouse._win32 screencraft.pyw
if errorlevel 1 goto :err_build
echo.
echo ============================================
echo  [OK] Done! EXE: dist\ScreenCraft.exe
echo  Move it anywhere - it is self-contained.
echo ============================================
pause
exit /b 0

:err_dl
echo [ERROR] Could not download Python. Check internet connection.
pause & exit /b 1
:err_inst
echo [ERROR] Silent install failed. Run installer manually: python_installer.exe
pause & exit /b 1
:err_nopy
echo [ERROR] python\python.exe not found after install.
pause & exit /b 1
:err_pip
echo [ERROR] pip install failed. Check internet connection.
pause & exit /b 1
:err_build
echo [ERROR] PyInstaller build failed. Send the text above to the assistant.
pause & exit /b 1
