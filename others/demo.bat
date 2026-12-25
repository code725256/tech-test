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
rem demo.bat        — показ с паузами (Enter между шагами)
rem demo.bat auto   — без пауз и без браузера (для замера времени и проверки)
set "P=pause"
set "MIN="
set "NOBROWSER="
if /i "%~1"=="auto" (
    set "P=rem"
    set "MIN=/min"
    set "NOBROWSER=--no-browser"
)
set "COPY=demo_run\mirror copy"
if exist "demo_run" rmdir /s /q "demo_run"
mkdir "demo_run"

echo === Шаг 1. Учебный сайт на 127.0.0.1:8100 и 8101 (отдельное окно) ===
start "TrainingSite" %MIN% "%PY%" "training_site\server.py" --site-port 8100 --assets-port 8101
"%PY%" "training_site\ctl.py" wait
if errorlevel 1 exit /b 1
%P%

echo === Шаг 2. Первая полная загрузка, исправленная версия v2 ===
"%PY%" "app\v2\arkoffline.py" update --dir "%COPY%"
%P%

echo === Шаг 3. Повторный запуск: содержимое не качается ===
"%PY%" "app\v2\arkoffline.py" update --dir "%COPY%"
%P%

echo === Шаг 4. На сайте изменилась глава 2: качается только она ===
"%PY%" "training_site\ctl.py" revision n=2
"%PY%" "app\v2\arkoffline.py" update --dir "%COPY%"
%P%

echo === Шаг 5. Тесты дефектов D1 (обрыв файла) и D3 (serve без сети): v1, затем v2 ===
"%PY%" -m pytest tests --app v1 -q -p no:cacheprovider -k "D1 or D3" --tb=line
"%PY%" -m pytest tests --app v2 -q -p no:cacheprovider -k "D1 or D3" --tb=line
%P%

echo === Шаг 6. D3 в реальном времени: живой замер v2 и сохранённые замеры v1 ===
"%PY%" "tools\show_d3.py"
%P%

echo === Шаг 7. Итог всех 21 тест-кейса (reports\summary.json) ===
"%PY%" "tools\show_summary.py"
%P%

echo === Шаг 8. Чтение копии через локальный сервер: http://127.0.0.1:8102/ ===
start "ReaderServer" %MIN% "%PY%" "app\v2\arkoffline.py" serve --dir "%COPY%" --port 8102 --no-fill %NOBROWSER%
"%PY%" -c "import time,urllib.request as u;time.sleep(1.5);print('serve отвечает:', u.urlopen('http://127.0.0.1:8102/story.html?id=ch02',timeout=5).status)"
%P%

echo Останавливаю учебный сайт и сервер чтения...
"%PY%" "training_site\ctl.py" shutdown >nul
taskkill /fi "WINDOWTITLE eq TrainingSite*" /t /f >nul 2>nul
taskkill /fi "WINDOWTITLE eq ReaderServer*" /t /f >nul 2>nul
echo Показ закончен.
exit /b 0
