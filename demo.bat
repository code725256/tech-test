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
set "COPY=demo_run\mirror copy"
if exist "demo_run" rmdir /s /q "demo_run"
mkdir "demo_run"

echo === Шаг 1. Запускаю учебный сайт на 127.0.0.1:8100 и 8101 (отдельное окно) ===
start "TrainingSite" "%PY%" "training_site\server.py" --site-port 8100 --assets-port 8101
"%PY%" "training_site\ctl.py" wait
if errorlevel 1 exit /b 1
pause

echo === Шаг 2. Первая полная загрузка (исправленная версия v2) ===
"%PY%" "app\v2\arkoffline.py" update --dir "%COPY%"
pause

echo === Шаг 3. Повторный запуск: качать нечего ===
"%PY%" "app\v2\arkoffline.py" update --dir "%COPY%"
pause

echo === Шаг 4. На сайте изменилась одна глава: качается только она ===
"%PY%" "training_site\ctl.py" revision n=2
"%PY%" "app\v2\arkoffline.py" update --dir "%COPY%"
pause

echo === Шаг 5. Дефекты D1 (обрыв файла) и D3 (зависание без сети): v1 и v2 ===
"%PY%" -m pytest tests --app v1 -q -p no:cacheprovider -k "D1 or D3"
"%PY%" -m pytest tests --app v2 -q -p no:cacheprovider -k "D1 or D3"
pause

echo === Шаг 6. Все тесты на v1 и v2 ===
"%PY%" -m pytest tests --app v1 -q -p no:cacheprovider
"%PY%" -m pytest tests --app v2 -q -p no:cacheprovider
pause

echo === Шаг 7. Чтение копии через локальный сервер: http://127.0.0.1:8102/ ===
echo Закройте окно сервера, когда закончите.
start "ReaderServer" "%PY%" "app\v2\arkoffline.py" serve --dir "%COPY%" --port 8102 --no-fill
pause

echo Останавливаю учебный сайт и сервер чтения...
taskkill /fi "WINDOWTITLE eq TrainingSite*" /t /f >nul 2>nul
taskkill /fi "WINDOWTITLE eq ReaderServer*" /t /f >nul 2>nul
echo Показ закончен.
exit /b 0
