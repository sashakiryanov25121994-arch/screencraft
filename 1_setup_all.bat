@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo  ScreenCraft: full setup (Python + libs + EXE)
echo ============================================
set "PYEXE="
if exist "python\python.exe" set "PYEXE=python\python.exe"

if not defined PYEXE (
  where python >nul 2>nul
  if not errorlevel 1 (
    for /f "delims=" %%i in ('where python') do (
      echo %%i | findstr /i "WindowsApps" >nul
      if errorlevel 1 ( set "PYEXE=%%i" & goto :havepy )
    )
  )
)
if not defined PYEXE (
  where py >nul 2>nul
  if not errorlevel 1 set "PYEXE=py"
)
:havepy
if defined PYEXE (
  echo Using existing Python: %PYEXE%
  goto :install
)
echo Python not found. Downloading python-3.11.9-amd64.exe ...
powershell -NoProfile -Command "try { [Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe' -OutFile 'python-installer.exe' } catch { exit 1 }"
if errorlevel 1 (
  echo [ERROR] Download failed. Check your internet connection.
  pause
  exit /b 1
)
echo Installing Python locally (no admin rights, no PATH changes)...
python-installer.exe /quiet TargetDir="%cd%\python" Include_launcher=0 InstallLauncherAll=0 AssociateFiles=0 Shortcuts=0 PrependPath=0
del python-installer.exe
if not exist "python\python.exe" (
  echo [ERROR] Python install failed.
  pause
  exit /b 1
)
set "PYEXE=python\python.exe"
:install
echo Using Python: %PYEXE%
"%PYEXE%" -m pip install --upgrade pip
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
pause
