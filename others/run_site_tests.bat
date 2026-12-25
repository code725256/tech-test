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
rem Браузерные тесты этапа 4 (Edge): run_site_tests.bat [current] [current_fixed]
set "VERSIONS=%~1"
if "%VERSIONS%"=="" set "VERSIONS=current current_fixed"
set "RC=0"
for %%V in (%VERSIONS%) do call :run %%V
"%PY%" tools\make_site_report.py
echo Отчёт: reports\site\index.html
exit /b %RC%

:run
echo.
echo ================= Браузерные тесты, версия %~1 =================
if exist "reports\site\%~1" rmdir /s /q "reports\site\%~1"
"%PY%" -m pytest tests_site --app %~1 -p no:cacheprovider -q --junitxml="reports\site\junit_%~1.xml"
if errorlevel 1 set "RC=1"
exit /b 0
