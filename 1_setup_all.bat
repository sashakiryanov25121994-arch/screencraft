@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYEXE=%~dp0python\python.exe"

echo ============================================
echo  ScreenCraft: one-click setup and build
echo ============================================
echo.
echo This script will:
echo   1. Download Python (~26 MB) and install it into the local "python" folder
echo      - NO admin rights, NO PATH changes, NO Microsoft Store involvement
echo   2. Install all required libraries
echo   3. Build dist\ScreenCraft.exe
echo.

if exist "%PYEXE%" (
    echo [OK] Local Python already present, skipping download.
) else (
    echo --- Step 1/3: downloading Python installer...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe' -OutFile 'python-installer.exe'"
    if errorlevel 1 (
        echo [ERROR] Download failed. Check your internet connection and try again.
        pause
        exit /b 1
    )
    echo --- Step 2/3: installing Python into this folder (quiet, no admin)...
    "python-installer.exe" /quiet InstallAllUsers=0 PrependPath=0 Include_doc=0 Include_test=0 TargetDir="%~dp0python"
    if errorlevel 1 (
        echo [ERROR] Python installation failed.
        pause
        exit /b 1
    )
    del python-installer.exe
)

if not exist "%PYEXE%" (
    echo [ERROR] Python not found at: %PYEXE%
    pause
    exit /b 1
)
echo [OK] Using Python: %PYEXE%
"%PYEXE%" --version

echo.
echo --- Step 3/3: installing libraries (this may take a few minutes)...
"%PYEXE%" -m pip install --upgrade pip --no-warn-script-location
"%PYEXE%" -m pip install customtkinter mss opencv-python numpy pillow pynput pywin32 pygetwindow pyinstaller
if errorlevel 1 (
    echo [ERROR] Library installation failed. See messages above.
    pause
    exit /b 1
)

echo.
echo --- Building ScreenCraft.exe...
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
echo ============================================
echo  DONE!
echo  Your program:  dist\ScreenCraft.exe
echo  Move it anywhere and run by double-click.
echo ============================================
pause
