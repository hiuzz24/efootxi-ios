@echo off
chcp 65001 >nul
set "PY=python"
where py >nul 2>nul && set "PY=py -3"
%PY% "%~dp0efootxi_modkit.py" %*
