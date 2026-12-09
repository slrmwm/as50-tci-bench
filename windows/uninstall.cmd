@echo off
rem AS50 TCI: removes the Start menu entries (the program folder and logs stay; delete them by hand).
setlocal
set "AS50_UNINSTALL=1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "iex ([IO.File]::ReadAllText('%~dp0install.ps1'))"
echo.
pause
