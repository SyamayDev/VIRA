@echo off
title Pasang VIRA
cd /d "%~dp0"
if not exist "scripts\setup.ps1" (
  echo Klik kanan berkas zip-nya, pilih "Extract All", lalu buka "Pasang VIRA.bat" dari folder hasilnya.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\setup.ps1" %*
echo.
pause
