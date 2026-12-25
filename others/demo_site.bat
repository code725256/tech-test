@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Сначала запустите setup.bat
    exit /b 1
)
if not exist "site_sample\index.html" (
    echo Нет папки site_sample: её делает tools\make_site_sample.py из офлайн-копии сайта
    exit /b 1
)
rem Показ этапа 4: офлайн-читалка из site_sample, нормальная работа, три сбоя и отчёт (около 2 минут)
rem demo_site.bat fast — те же шаги с короткими паузами
"%PY%" tools\demo_site.py %*
exit /b %ERRORLEVEL%
