# ParcelPass

Цифровий паспорт посилки: пломби, журнал передач між операторами, дані датчика ESP32, виявлення порушень, претензії та чернетка акта.

| Каталог | Вміст |
|---|---|
| `server` | Web API (Python 3.13, FastAPI), бізнес-логіка, міграції PostgreSQL, тести |
| `firmware` | Прошивка ESP32 (C++), тести ядра, емулятор датчика |
| `tools/demo.py` | Наскрізна демонстрація через API |
| `docs` | Специфікація API, діаграми |

Вебклієнт і мобільний застосунок не входять до проєкту. Вони можуть працювати через API: див. `docs/api.md` або `/docs` на запущеному сервері.

## Запуск сервера

1. Скопіюйте `.env.example` у `.env` та заповніть `DB_PASSWORD` і `JWT_SECRET`.
2. Виконайте:

```bash
docker compose up -d --build
docker compose exec api python -m app.seed demo
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt .
```

Друга команда створює демонстраційних користувачів і один раз друкує їхні паролі. Для справжньої системи замість неї створіть лише адміністратора: `python -m app.seed admin <email>`.

Swagger UI: https://localhost/docs. Браузер попередить про сертифікат власного центру Caddy; це очікувано для `localhost`.

### Без Docker

Потрібен PostgreSQL 15 або новіший.

```bash
cd server
pip install -r requirements-dev.txt
```

Створіть `server/.env`:

```
DATABASE_URL=postgresql+psycopg://користувач:пароль@localhost:5432/parcelpass
JWT_SECRET=<щонайменше 32 випадкові символи>
```

```bash
alembic upgrade head
python -m app.seed demo
uvicorn app.main:app
```

## Мовна модель

Без налаштування акт складається за шаблоном. Щоб увімкнути модель, задайте `LLM_BASE_URL` і `LLM_MODEL` (і `LLM_API_KEY`, якщо потрібен). Підійде сервіс з OpenAI-сумісним `/chat/completions` і режимом `json_object`. Текст із числами, яких немає у фактах, сервер відхиляє та використовує шаблон.

## Прошивка

Підключення: `firmware/include/board.h` та `docs/diagrams/wiring.svg`.

```bash
cd firmware
python tools/embed_ca.py ../root.crt
pio run -e esp32dev -t upload
pio device monitor
```

У моніторі з'явиться PIN для BLE. ESP32 не звіряє IP-адреси в сертифікаті, тому в локальній мережі задайте ім'я, наприклад `SITE_ADDRESS=192-168-1-10.sslip.io` і `CADDY_TLS=tls internal`.

Підключіться з телефона (наприклад, nRF Connect), введіть PIN і запишіть у характеристику `7d2f0003-…` по одному рядку:

```
wifi_ssid=...
wifi_pass=...
api_url=https://192-168-1-10.sslip.io
serial=PP-0001
device_key=<ключ із відповіді POST /devices>
```

Потім запишіть `apply` у характеристику `7d2f0004-…`. Результат останнього запису читається з `7d2f0005-…` (`ok` або `error`), стан — із `7d2f0002-…`. Інші команди: `upload`, `reboot`, `factory_reset`.

## Тести та емулятор

```bash
# сервер: потрібна окрема база, назва якої закінчується на _test (таблиці очищуються)
cd server
TEST_DATABASE_URL=postgresql+psycopg://користувач:пароль@localhost:5432/parcelpass_test python -m pytest

# стиль і складність коду сервера
ruff check . && ruff format --check .

# ядро прошивки та емулятор
cd firmware
cmake -B build && cmake --build build && ctest --test-dir build

# демонстрація в Docker (для SITE_ADDRESS=localhost); запитає пароль адміністратора
docker compose run --rm demo

# покрокова демонстрація бізнес-логіки (кожен крок — після Enter)
docker compose run --rm --build lab3
docker compose run --rm --build lab4

# прошивка в симуляторі wokwi.com: завантажте туди sketch.ino, diagram.json і partitions.csv з firmware/wokwi
docker compose up -d tunnel && docker compose logs tunnel   # тимчасова публічна адреса сервера
docker compose run --rm --build wokwi                       # налаштування датчика і його події

# демонстрація без Docker, з кореня проєкту (у Visual Studio емулятор буде в build/Debug/sim.exe)
python tools/demo.py https://localhost admin@example.com --sim firmware/build/sim --ca root.crt
```

## Будова сервера

| Каталог `server/app` | Відповідальність |
|---|---|
| `api` | Маршрути: формат запиту, роль, один `commit` на запит |
| `services` | Правила предметної області; `detection.py` містить чисті алгоритми без бази даних |
| `models`, `schemas` | Таблиці ORM та схеми запитів і відповідей, поділені за темами |

Коментарі в коді англійською. Повідомлення для користувачів і описи API — українською.

## Обмеження

- MPU6050 вимірює до ±16 g на вісь: сильніші удари фіксуються, але їхня сила занижена.
- Порушення обчислюються за всіма подіями посилки; для дуже тривалих перевезень із частими вимірами потрібна оптимізація.
- Ланцюг хешів виявляє зміну журналу, але не захищає від адміністратора бази, який перерахує весь ланцюг.
