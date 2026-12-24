# Тестирование обработки ошибок — arkoffline.py

Экзаменационный проект по дисциплине «Технология тестирования программного обеспечения», тема 26.
Команда: [ФИО], [ФИО], [ФИО] (если есть). Группа: [Группа].

Объект тестирования — `arkoffline.py`, скрипт, который скачивает сайт в папку на диске (`update`)
и показывает копию через локальный сервер (`serve`). Все тесты идут только на **учебный сайт на 127.0.0.1**,
который входит в проект. Настоящий сайт не используется.

## Что нужно

- Windows 10/11, Python 3.9 или новее (проверено на 3.12.3).
- Интернет один раз — чтобы `setup.bat` поставил пакеты из PyPI в папку `.venv` внутри проекта.
  Глобально ничего не ставится.
- Свободные порты 8100–8102 и выше.
- Microsoft Office нужен только для пересборки PDF (постер, презентация, документ) и для `make_qr.py`.

## Запуск за 3 шага

1. `setup.bat` — создаёт `.venv` и ставит пакеты (около минуты).
2. `run_tests.bat` — 21 тест на исходной версии v1 и на исправленной v2, примерно 1,5 минуты.
   Код выхода 1 — это нормально: на v1 тесты с дефектами падают, так и должно быть.
   Отчёты: `reports\v1\report.html`, `reports\v2\report.html`, покрытие кода `reports\v*\coverage\index.html`,
   сводка `reports\summary.json`.
3. `demo.bat` — показ по шагам (Enter между шагами), около 2–3 минут вместе с рассказом.
   `demo.bat auto` — те же шаги без пауз и без браузера (около 30 секунд).

Отдельно: `.venv\Scripts\python tools\measure_d3.py` — реальный замер дефекта D3 (около 4 минут,
результат в `reports\d3_timing.csv`).

## Результаты (из reports\summary.json)

| | v1 (исходная) | v2 (исправленная) |
|---|---|---|
| Пройдено тестов | 15 из 21 (71,4%) | 21 из 21 (100%) |
| Покрытие кода | 84,8% | 85,0% |
| D3: ответ serve без сети, реальное время | 76,3 с | 4,1 с |

Найдено и исправлено 6 дефектов: высокой серьёзности 1, средней 4, низкой 1. 100% на v2 означает,
что v2 прошла этот набор тестов, а не что ошибок в ней нет. Подробности, ограничения и баг-репорты —
в `docs\test_documentation.pdf`.

## Структура

| Папка / файл | Что там |
|---|---|
| `app\original\` | исходный скрипт без изменений (в архиве для QR-папки его нет: там адрес настоящего сайта) |
| `app\v1\` | копия, изменены только адреса по умолчанию (127.0.0.1:8100/8101) и порт serve (8102) |
| `app\v2\` | v1 + исправления дефектов D1–D6, по одному коммиту на дефект |
| `training_site\` | учебный сайт «Библиотека маяка» со сбоями: 404, 500, 429, обрыв, зависание, отключение |
| `tests\` | тесты pytest (`test_error_handling.py`), каталог требований и тест-кейсов (`catalog.py`) |
| `tools\` | сводка, графики, скриншоты, сборка документа, презентации и постера, замер D3 |
| `reports\` | отчёты прогонов |
| `docs\` | тестовая документация (DOCX, PDF), `defense.md` — речь и ответы на вопросы |
| `presentation\` | презентация (PPTX, PDF) |
| `poster\` | постер А1 (PPTX, PDF) и `make_qr.py` |
| `video\script.md` | сценарий записи экрана |

## Управление учебным сайтом вручную

```
.venv\Scripts\python training_site\server.py --site-port 8100 --assets-port 8101
.venv\Scripts\python training_site\ctl.py fault path=/img/stamp.png mode=cut count=1
.venv\Scripts\python training_site\ctl.py revision n=2
.venv\Scripts\python training_site\ctl.py shutdown
```

## Пересборка материалов

```
.venv\Scripts\python tools\make_charts.py
.venv\Scripts\python tools\make_screenshots.py
.venv\Scripts\python tools\build_docs.py
.venv\Scripts\python tools\build_presentation.py
.venv\Scripts\python tools\build_poster.py
.venv\Scripts\python poster\make_qr.py https://ссылка-на-общую-папку
```

`build_poster.py` собирает постер заново с пустым местом под QR, поэтому после него снова запустите `make_qr.py`.

## Этап 4: моя офлайн-читалка в настоящем браузере

Главный объект — текущая версия программы (`app\current`: arkoffline.py из ARKNIGHTS PLOT с локальными
адресами, arkdata.py и файлы ru-*), «Библиотека маяка» остаётся вспомогательным стендом.

1. `site_sample` — часть офлайн-копии сайта (чужие материалы, в git и share не попадает). Делается из
   офлайн-копии: `.venv\Scripts\python tools\make_site_sample.py <папка arknights_offline>` (только чтение).
2. `run_tests.bat "v1 v2 current current_fixed"` — старые TC-01…TC-21 на всех версиях.
3. `run_site_tests.bat` — браузерные TC-22…TC-37 в Edge (Playwright) для `current` и `current_fixed`,
   затем отчёт `reports\site\index.html` (таблица, скриншоты, логи).
4. `demo_site.bat` — показ: нормальная работа, три сбоя и отчёт (около 2 минут).

Программа в тестах запускается только на 127.0.0.1: `serve --no-fill`, а докачка — только из локального
источника `training_site\sample_source.py`, который отдаёт site_sample с теми же сбоями, что учебный сайт.
Исправления дефектов — только в `app\current_fixed` (один коммит на дефект).
