@echo off
rem Drop a DXF, a DWG or a folder on this file. The review page opens in the browser.
rem Explorer does not quote a name that has & and no space, so %* stops at the &. Keep the whole line.
setlocal EnableDelayedExpansion
set "CAD_DROP=!CMDCMDLINE!"
set "CUT=!CAD_DROP:&=!"
set "STOP="
if not "!CUT!"=="!CAD_DROP!" set "STOP=1"
setlocal DisableDelayedExpansion
set "PYTHONUTF8=1"
chcp 65001 >nul
rem Not installed yet, or the folder was moved after installing: install (again).
"%~dp0.venv\Scripts\python.exe" -c "" >nul 2>nul || call "%~dp0tools\setup\windows.cmd"
"%~dp0.venv\Scripts\python.exe" -c "" >nul 2>nul || goto :wait
"%~dp0.venv\Scripts\python.exe" "%~dp0cad.py" review --open %*
rem 0: it already waited for Enter.
if "%ERRORLEVEL%"=="0" goto :end
:wait
echo.
rem With code page 65001 cmd itself only speaks English.
type "%~dp0tools\setup\zh\enter.txt" 2>nul || echo Press any key to close.
pause >nul
:end
rem Do not let cmd run what comes after the &.
if defined STOP exit
