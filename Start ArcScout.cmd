@echo off
setlocal
set "MODE="
if /i "%~1"=="phone" set "MODE=--phone"
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
python -c "import cv2, numpy, onnxruntime" >nul 2>&1
if not errorlevel 1 goto run
if exist ".venv\Scripts\python.exe" goto venv
echo Installing local video processing packages for ArcScout...
python -m venv .venv
if errorlevel 1 goto failed
:venv
.venv\Scripts\python.exe -c "import cv2, numpy, onnxruntime" >nul 2>&1
if not errorlevel 1 goto startvenv
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
:startvenv
.venv\Scripts\python.exe app.py %MODE%
if errorlevel 1 goto failed
exit /b 0
:run
python app.py %MODE%
if not errorlevel 1 exit /b 0
:failed
echo Could not launch ArcScout. Check the error above and the README.
pause
