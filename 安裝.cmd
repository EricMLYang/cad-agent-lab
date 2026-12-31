@echo off
call "%~dp0tools\setup\windows.cmd"
echo.
type "%~dp0tools\setup\zh\enter.txt" 2>nul || echo Press any key to close.
pause >nul
