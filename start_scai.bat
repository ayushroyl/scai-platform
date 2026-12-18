@echo off
setlocal

set "ROOT_DIR=%~dp0"
set "VENV_PY=%ROOT_DIR%backend\.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    set "VENV_PY=%ROOT_DIR%data-science\.venv\Scripts\python.exe"
)
set "BACKEND_DIR=%ROOT_DIR%backend"
set "FRONTEND_DIR=%ROOT_DIR%frontend"

if not exist "%VENV_PY%" (
    echo [ERROR] Python virtual environment not found at:
    echo         %ROOT_DIR%backend\.venv\Scripts\python.exe
    echo         or %ROOT_DIR%data-science\.venv\Scripts\python.exe
    pause
    exit /b 1
)

if not exist "%FRONTEND_DIR%\node_modules" (
    echo [INFO] Installing frontend dependencies...
    pushd "%FRONTEND_DIR%"
    call npm install
    popd
)

if not exist "%BACKEND_DIR%\.env" (
    if exist "%BACKEND_DIR%\.env.example" (
        copy /Y "%BACKEND_DIR%\.env.example" "%BACKEND_DIR%\.env" >nul
        echo [INFO] Created backend\.env from backend\.env.example
    )
)

echo [INFO] Running Alembic database migrations...
pushd "%BACKEND_DIR%"
"%VENV_PY%" -m alembic upgrade head
if errorlevel 1 (
    popd
    echo [ERROR] Alembic migration failed.
    pause
    exit /b 1
)
popd

echo [INFO] Starting FastAPI Backend on http://127.0.0.1:8000 ...
start "SCAI Backend (FastAPI :8000)" cmd /k "cd /d "%BACKEND_DIR%" && "%VENV_PY%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"

timeout /t 2 /nobreak >nul

echo [INFO] Starting React Frontend on http://localhost:5173 ...
start "SCAI Frontend (Vite :5173)" cmd /k "cd /d "%FRONTEND_DIR%" && npm run dev"

echo.
echo ============================================================
echo  SCAI Platform started!
echo  Frontend UI : http://localhost:5173
echo  Backend Docs: http://127.0.0.1:8000/docs
echo ============================================================
endlocal
