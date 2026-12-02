@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY=D:\PES2027\device-tools\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
echo Dang dong IPA x37j, cho khoang 3-5 phut...
"%PY%" -u build_x37.py > x37j-build.log 2>&1
echo XONG-BAT >> x37j-build.log
