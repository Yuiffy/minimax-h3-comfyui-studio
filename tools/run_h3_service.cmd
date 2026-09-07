@echo off
setlocal

set "H3_RUNTIME=F:\ai\video\comfyui"
set "H3_LOG_DIR=%H3_RUNTIME%\logs"
set "H3_TOOLS=%~dp0"

if not exist "%H3_LOG_DIR%" mkdir "%H3_LOG_DIR%"

:wait_for_capacity
cscript.exe //NoLogo "%H3_TOOLS%check_h3_capacity.vbs" 1>>"%H3_LOG_DIR%\h3-supervisor.log" 2>&1
if errorlevel 1 (
    timeout.exe /t 60 /nobreak >nul
    goto wait_for_capacity
)

call "%H3_RUNTIME%\start_comfyui_video.bat" 1>>"%H3_LOG_DIR%\h3-comfyui-stdout.log" 2>>"%H3_LOG_DIR%\h3-comfyui-stderr.log"
set "H3_EXIT_CODE=%ERRORLEVEL%"
echo [%date% %time%] H3 exited with code %H3_EXIT_CODE%; retrying in 60 seconds.>>"%H3_LOG_DIR%\h3-supervisor.log"
timeout.exe /t 60 /nobreak >nul
goto wait_for_capacity
