@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo === Подготовка окружения ===
set "BASEPY="
where py >nul 2>nul && set "BASEPY=py -3"
if not defined BASEPY (
    where python >nul 2>nul && set "BASEPY=python"
)
if not defined BASEPY (
    echo [ОШИБКА] Python не найден. Установите Python 3.9 или новее: https://www.python.org/downloads/
    exit /b 1
)

%BASEPY% -c "import sys; print('Python', sys.version.split()[0]); sys.exit(0 if sys.version_info >= (3, 9) else 1)"
if errorlevel 1 (
    echo [ОШИБКА] Нужен Python 3.9 или новее.
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Создаю виртуальное окружение .venv ...
    %BASEPY% -m venv ".venv"
    if errorlevel 1 (
        echo [ОШИБКА] Не удалось создать .venv
        exit /b 1
    )
) else (
    echo .venv уже есть.
)

".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r "requirements.txt"
if errorlevel 1 (
    echo [ОШИБКА] Не удалось установить пакеты. Нужен доступ к PyPI.
    exit /b 1
)

".venv\Scripts\python.exe" -c "import pytest, pytest_html, coverage, matplotlib, pptx, segno; print('Пакеты на месте: pytest', pytest.__version__, '/ coverage', coverage.__version__)"
if errorlevel 1 exit /b 1
echo === Готово. Дальше: run_tests.bat или demo.bat ===
exit /b 0
