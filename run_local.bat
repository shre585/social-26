@echo off
title Social Media Repurposer - Local Runner
color 0A

echo ========================================================
echo    Starting Social Media Repurposer (social-26)
echo ========================================================
echo.

cd /d "%~dp0"

echo [1/2] Starting FastAPI Backend on http://127.0.0.1:8000 ...
start "Backend - FastAPI" cmd /k "python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload"

echo [2/2] Starting React Vite Frontend on http://127.0.0.1:5173 ...
start "Frontend - Vite" cmd /k "cd frontend && npm.cmd run dev -- --host 127.0.0.1 --port 5173"

echo.
echo Both servers have been launched in separate windows!
echo Opening http://127.0.0.1:5173 in your default browser...
timeout /t 3 >nul
start http://127.0.0.1:5173

echo.
echo You can keep those two command windows open while using the app.
echo Done!
pause
