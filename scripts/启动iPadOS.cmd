@echo off
chcp 65001 >nul
setlocal
set "BASE=%~dp0"
set "FASTBOOT=%BASE%..\platform-tools\fastboot.exe"
set "BOOTIMG=%BASE%..\images\boot-unixnu-dagu.img"

if not exist "%FASTBOOT%" (
    echo [ERROR] fastboot.exe not found: "%FASTBOOT%"
    echo Please place platform-tools next to scripts\ or edit FASTBOOT path.
    pause
    exit /b 1
)
if not exist "%BOOTIMG%" (
    echo [ERROR] boot-unixnu-dagu.img not found: "%BOOTIMG%"
    pause
    exit /b 1
)

echo Waiting for dagu in fastboot mode...
"%FASTBOOT%" devices
echo Booting UniXNU iPadOS 17.7.11 (non-destructive fastboot boot)...
"%FASTBOOT%" boot "%BOOTIMG%"
pause
