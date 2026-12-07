@echo off
setlocal
cd /d "%~dp0"
set "VPY=%~dp0.venv\Scripts\python.exe"
if exist "%VPY%" goto deps
where py >nul 2>nul
if not errorlevel 1 (
  py -3.12 -c "import tkinter" >nul 2>nul && (py -3.12 -m venv .venv & goto verify)
  py -3.11 -c "import tkinter" >nul 2>nul && (py -3.11 -m venv .venv & goto verify)
)
where python >nul 2>nul
if not errorlevel 1 (
  python -c "import sys, tkinter; sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12)) else 1)" >nul 2>nul && (python -m venv .venv & goto verify)
)
echo Python 3.12 or 3.11 x64 with Tkinter is required.
echo Download: https://www.python.org/downloads/windows/
choice /C YN /M "Install Python 3.12 using winget now"
if errorlevel 2 goto finish
winget install --id Python.Python.3.12 --exact --scope user --accept-source-agreements --accept-package-agreements
if errorlevel 1 echo Install Python manually from the link above.
echo Close this window and run START.bat again after installation.
goto finish
:verify
if not exist "%VPY%" goto failed
:deps
if not exist ".venv\lecture_ready_ui1" goto install_deps
"%VPY%" -c "import cv2, imageio_ffmpeg, PIL, faster_whisper, tkinter, tkinterdnd2" >nul 2>nul
if not errorlevel 1 goto launch
:install_deps
echo Installing local dependencies. Internet required for first setup.
"%VPY%" -m pip install --upgrade pip
if errorlevel 1 goto failed
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 goto failed
"%VPY%" -c "import cv2, imageio_ffmpeg, PIL, faster_whisper, tkinter, tkinterdnd2"
if errorlevel 1 goto failed
echo ready>".venv\lecture_ready_ui1"
:launch
if /I "%~1"=="--selftest" goto selftest
echo Checking integrated OCR...
"%VPY%" -X utf8 ocr_runtime.py --setup
if errorlevel 1 echo OCR setup unavailable. LECTURE will still run with filename-based hints.
"%VPY%" app.py %*
if errorlevel 1 goto failed
exit /b 0
:selftest
"%VPY%" selftest.py
if errorlevel 1 goto failed
pause
exit /b 0
:failed
echo Setup or launch failed. Read the error above and run START.bat again.
:finish
pause
