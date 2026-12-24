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

set "RC=0"
rem Можно запустить одну версию: run_tests.bat v1
set "VERSIONS=%~1"
if "%VERSIONS%"=="" set "VERSIONS=v1 v2"
for %%V in (%VERSIONS%) do call :run %%V
"%PY%" "tools\make_summary.py"
echo.
echo Отчёты: reports\v1\report.html и reports\v2\report.html
echo Покрытие кода: reports\v1\coverage\index.html и reports\v2\coverage\index.html
echo Сводка: reports\summary.json
exit /b %RC%

:run
set "V=%~1"
echo.
echo ================= Тесты версии %V% =================
if not exist "reports\%V%" mkdir "reports\%V%"
if exist "reports\%V%\.coverage" del /q "reports\%V%\.coverage"
"%PY%" -m coverage run --data-file="reports\%V%\.coverage" --source="app\%V%" -m pytest tests --app %V% -p no:cacheprovider --html="reports\%V%\report.html" --self-contained-html --junitxml="reports\%V%\junit.xml" -q
if errorlevel 1 (
    echo Версия %V%: есть упавшие тесты, подробности в reports\%V%\report.html
    set "RC=1"
)
"%PY%" -m coverage report --data-file="reports\%V%\.coverage" > "reports\%V%\coverage.txt"
"%PY%" -m coverage json --data-file="reports\%V%\.coverage" -o "reports\%V%\coverage.json" -q
"%PY%" -m coverage html --data-file="reports\%V%\.coverage" -d "reports\%V%\coverage" -q
type "reports\%V%\coverage.txt"
exit /b 0
