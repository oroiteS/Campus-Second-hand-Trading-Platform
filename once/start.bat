@echo off
setlocal
set "ROOT=%~dp0"
set "PYTHON=D:\ProgramData\anaconda3\envs\huawei\python.exe"
if not exist "%PYTHON%" (
  echo Python environment not found: %PYTHON%
  pause
  exit /b 1
)
if not exist "%ROOT%backend\app.py" (
  echo Backend not found: %ROOT%backend\app.py
  pause
  exit /b 1
)
if not exist "%ROOT%frontend\package.json" (
  echo Frontend not found: %ROOT%frontend\package.json
  pause
  exit /b 1
)
where npm.cmd >nul 2>&1
if errorlevel 1 (
  echo npm not found. Please install Node.js or add it to PATH.
  pause
  exit /b 1
)
start "campus-market-backend" /d "%ROOT%backend" cmd /k ""%PYTHON%" app.py"
start "campus-market-frontend" /d "%ROOT%frontend" cmd /k "npm.cmd run dev"
echo.
echo Wait for both servers to start, then open http://localhost:5173
pause
