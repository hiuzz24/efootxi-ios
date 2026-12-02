@echo off
chcp 65001 >nul
title Tao goi Efootxi-Import (anh + dt870 moi cho iOS)
cd /d D:\Efootxi2027-iOS\tools\import181
set "PY=python"
if not exist "%PY%" set "PY=python"
"%PY%" -m pip install -q -r requirements.txt
set "APK=%~1"
if "%APK%"=="" set "APK=D:\Telegram\efootxi-1.8.1.apk"
set "IPA=%~2"
if "%IPA%"=="" set "IPA=D:\Efootxi2027-iOS\out\x35\Efootxi-China-181-EFX-x35-Buff.ipa"
"%PY%" nhap_data_efootxi.py --apk "%APK%" --ipa "%IPA%" --utoc-goc D:\Efootxi2027-iOS\review\utoc-goc --utoc-ios D:\Efootxi2027-iOS\review\missing-packs-20261022\connected-phone\native-pak --out D:\Efootxi2027-iOS\update-181 --work D:\Efootxi2027-iOS\update-181\import-work
echo.
echo Thu muc can chep vao iPhone: D:\Efootxi2027-iOS\update-181\Efootxi-Import
pause
