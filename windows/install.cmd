@echo off
rem AS50 TCI (bench, WATER ONLY): Windows installer for an unpacked release. Double-click this file.
rem It runs install.ps1 next to it, read as UTF-8, and installs from this folder (no download).
setlocal
set "AS50_SRC_DIR=%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex ([IO.File]::ReadAllText('%~dp0install.ps1'))"
echo.
pause
