@echo off
setlocal

title OCR API - NVIDIA GPU
cd /d "%~dp0"

set "OCR_DEVICE=gpu:0"
set "OCR_PYTHON=C:\Users\M3aZ\.conda\envs\ocr311\python.exe"
set "API_PORT=8000"

if not "%~1"=="" (
    set "API_PORT=%~1"
) else (
    netstat -ano -p tcp | findstr /R /C:":8000 .*LISTENING" >nul
    if not errorlevel 1 set "API_PORT=8001"
)

if not exist "%OCR_PYTHON%" (
    echo.
    echo ERROR: Python was not found in the ocr311 environment:
    echo %OCR_PYTHON%
    echo.
    pause
    exit /b 1
)

echo.
echo Starting OCR API on NVIDIA GPU device 0...
echo Swagger: http://127.0.0.1:%API_PORT%/docs
echo Press Ctrl+C to stop the API.
echo.

"%OCR_PYTHON%" -m uvicorn api.app:app --host 127.0.0.1 --port %API_PORT%

if errorlevel 1 (
    echo.
    echo The API did not start. You can try another port, for example:
    echo start_api_gpu.cmd 8010
    echo.
    pause
)

endlocal
