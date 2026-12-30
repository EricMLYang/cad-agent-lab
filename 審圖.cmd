@echo off
rem Drop a DXF, a DWG or a folder on this file. The review page opens in the browser.
setlocal
set "PYTHONUTF8=1"
chcp 65001 >nul
if not exist "%~dp0.venv\Scripts\python.exe" call "%~dp0tools\setup\windows.cmd"
if not exist "%~dp0.venv\Scripts\python.exe" goto :end
"%~dp0.venv\Scripts\python.exe" "%~dp0cad.py" review --open %*
:end
echo.
pause
