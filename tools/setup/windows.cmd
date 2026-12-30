@echo off
rem Windows installer. No administrator rights needed. Everything goes into this folder (.venv and .cad).
rem ASCII only: cmd reads this file in the local code page. The Chinese messages are in zh\*.txt.
setlocal
set "HOME_DIR=%~dp0..\.."
pushd "%HOME_DIR%" || exit /b 1
set "PYTHONUTF8=1"
set "UV_CACHE_DIR=%CD%\.cad\cache"
set "UV_PYTHON_INSTALL_DIR=%CD%\.cad\python"
set "UV_SYSTEM_CERTS=1"
set "UV_LINK_MODE=copy"
rem Full paths: Claude Code runs this from Git Bash, where tar.exe is GNU tar and cannot open a zip.
if not defined SystemRoot set "SystemRoot=C:\Windows"
set "SYS=%SystemRoot%\System32"
"%SYS%\chcp.com" 65001 >nul
call :say start
set "UV=%CD%\.cad\uv\uv.exe"
if exist "%UV%" goto :sync
"%SYS%\where.exe" uv >nul 2>nul
if not errorlevel 1 set "UV=uv" & goto :sync
call :say 1
set "ARCH=x86_64"
set "SUM=4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "ARCH=aarch64"
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" set "SUM=8499027486706f43a068b484e8ff22cc2eafe84d9207da46de848832544ff404"
if not exist ".cad\uv" mkdir ".cad\uv"
"%SYS%\curl.exe" -sSfL --retry 2 -o ".cad\uv\uv.zip" "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-%ARCH%-pc-windows-msvc.zip" || goto :fail
"%SYS%\certutil.exe" -hashfile ".cad\uv\uv.zip" SHA256 | "%SYS%\findstr.exe" /i "%SUM%" >nul || goto :wrong
"%SYS%\tar.exe" -xf ".cad\uv\uv.zip" -C ".cad\uv" || goto :fail
del ".cad\uv\uv.zip"
:sync
call :say 2
"%UV%" sync -q || goto :fail
if exist ".cad\cache" rmdir /s /q ".cad\cache"
call :say 3
".venv\Scripts\python.exe" cad.py doctor --get
set "CODE=%ERRORLEVEL%"
popd
exit /b %CODE%
:wrong
call :say wrong
del ".cad\uv\uv.zip"
:fail
call :say fail
popd
exit /b 1
:say
type "tools\setup\zh\%1.txt"
exit /b 0
