# Competitor Offers Analyzer

Инструмент конкурентной разведки для офферволов (витрин рекламных предложений).
Собирает офферы с витрин конкурентов, извлекает структурированные данные локальной LLM,
хранит в БД и показывает, **какие предложения есть у конкурентов, которых нет у вас**.

Сделан для продукта [dealsy.ru](https://dealsy.ru), но работает с любыми офферволами.

---

## Возможности

**Сбор данных (без CSS-конфигов)**
- **API-first**: перехватывает JSON-ответы витрины, LLM один раз строит маппинг полей
  конкурента на нашу схему (кэшируется), дальше данные применяются детерминированно и точно.
- **DOM-fallback**: карточки находятся по повторяющимся структурам (не по селекторам),
  бесконечный скролл с stagnation detection, стартовые экраны (сплэш, колесо, «Выбрать сейчас»),
  попапы с раскрытием «Подробнее» / «Да», перехват переходов на сайт партнёра (новая вкладка).
- Stealth-режим (UA, spoof `navigator.webdriver`), опция видимого браузера для сайтов с детектом.
- Кооперативная **остановка** сбора с сохранением частичного результата, **лимит** офферов за запуск,
  живой **прогресс** (стадия + %).
- Артефакты каждого запуска в `debug_html/` (HTML, скриншоты, карточки, попапы, сетевые JSON, метрики).

**Извлечение (локальная LLM)**
- Ollama + llama3.1 (кастомная модель с контекстом 8192) + Instructor (structured outputs).
- Чистка HTML (BeautifulSoup) и **grounding** — защита от галлюцинаций: значения полей обязаны
  присутствовать в исходнике; промокод/CTA/URL проверяются по формату и контексту.
- 16 полей: название, партнёр, описание, условия, вознаграждение (текст/сумма/валюта), категория,
  URL партнёра, рекламодатель (юрлицо + ИНН), erid, бейдж, промокод, картинка, CTA.

**Хранение**
- SQLite (async SQLAlchemy), дедупликация по content-hash + имени.
- **Локи полей** 🔒: ручные правки не перезаписываются повторным сбором; лок можно снять.
- **Мягкое удаление** офферов и конкурентов с восстановлением и undo; сбор не «воскрешает» скрытое.
- Конкурент = домен, несколько витрин-URL у одного конкурента.
- Нормализованный поиск по 6 полям (корректный регистронезависимый поиск по кириллице).

**Аналитика**
- «Чего нет у нас»: сравнение с вашей витриной по erid (точное) + брендо-зависимому матчингу
  (транслит брендов, взвешенные по редкости токены, гейт «разные бренды», бонусы ИНН/категории).
- **«≈ наш»** — LLM-судья по топ-5 кандидатам: вердикт `same_offer` /
  `same_product_different_terms` / `different` + причина; кэш verdict'ов, принудительная перепроверка.
- Сводка с покрытием, диаграмма категорий (клик = фильтр), сортировка.
- **Алерты мониторинга**: резкое падение извлечения (≥40%), упавший сбор, устаревшие данные (>7 дней).
- Экспорт CSV: полный и «видимые» (текущие колонки в текущем порядке, с учётом фильтров), Excel-friendly.

**Веб-интерфейс (без сборки, тёмная тема)**
- Вкладки: Конкуренты / Офферы / Аналитика.
- CRUD конкурентов и офферов, запуск сбора с прогрессом и остановкой, история запусков.
- Поиск с подсветкой, сортировка, выбор и **перетаскивание колонок**, **сохранённые виды**
  (создать/применить/перезаписать/переименовать/удалить), плотность таблиц.
- Drawer предпросмотра оффера: карточка / попап / raw HTML / правка с локами.
- Сравнение 2–3 офферов (наш vs конкурент, подсветка различий, «только различия»).
- Массовый выбор, скрытие с undo, лоадеры и защита от спам-кликов, горячая клавиша `/` — поиск.

---

## Как это работает

```
URL витрины
   │
   ├─► Playwright открывает страницу (stealth, intro-экраны)
   │      ├─► сниффер JSON: найден массив офферов?
   │      │      └─► API-режим: LLM строит маппинг полей (1 раз, кэш) → детерминированное применение
   │      │           + добор пагинации через context.request
   │      └─► иначе DOM-режим: скролл до упора → карточки (повторяющиеся структуры)
   │             → клик по карточке → попап → раскрытие «Подробнее/Да» → HTML
   │             → (или перехват новой вкладки партнёра)
   │
   ├─► LLM-извлечение (Instructor + Pydantic) → grounding → upsert в SQLite (дедуп, локи)
   │
   └─► Аналитика: missing vs своя витрина (erid + брендовый матчинг + LLM-судья), алерты, CSV
```

Принцип: **никаких CSS-селекторов в конфигах**. Навигация — на фундаментальных свойствах веба
(z-index, видимость, повторяемость структур, стабильность DOM), семантика — на LLM.
При смене разметки конкурента меняется только маппинг/промпт, а не код.

---

## Структура проекта

```
competitor-offers-analyzer/
├── backend/
│   ├── main.py               # FastAPI: lifespan (init_db), CORS, static-фронт, роутеры
│   ├── config.py             # настройки из .env (pydantic-settings)
│   ├── database.py           # async engine, сессии, init_db
│   ├── schemas.py            # Pydantic-схемы API
│   ├── models/               # SQLAlchemy: Competitor, Offer, ScrapeRun, MatchCache
│   ├── routers/              # competitors / offers / scraping / analytics
│   ├── services/             # бизнес-логика: CRUD, upsert+локи, ingest, аналитика, матчинг
│   └── llm/                  # клиент Ollama+Instructor, промпты, чистка HTML, grounding,
│                             #   api_mapping (LLM-маппинг), matcher (LLM-судья)
├── scraper/
│   ├── playwright_scraper.py # оркестратор: API-first → DOM-fallback, артефакты
│   ├── api_collector.py      # детект JSON-офферов, пагинация, применение маппинга
│   ├── card_collector.py     # поиск карточек по повторяющимся структурам
│   ├── scroll_handler.py     # скролл до упора (+внутренние контейнеры)
│   ├── intro_handler.py      # стартовые экраны и кнопки входа
│   ├── popup_handler.py      # попапы: поиск, раскрытие, закрытие, обход
│   ├── tab_handler.py        # перехват новых вкладок (партнёрские редиректы)
│   └── control.py            # остановка + живой прогресс (in-memory)
├── frontend/                 # index.html / app.js / styles.css (vanilla, без сборки)
├── scripts/                  # init_db, test_*, cleanup, миграции (см. ниже)
├── data/                     # offers.db + api_mappings/<домен>.json   (gitignore)
├── debug_html/               # артефакты запусков                        (gitignore)
├── samples/                  # HTML-сэмплы для тестов LLM                (gitignore)
├── Modelfile                 # llama3.1-8k: num_ctx 8192, temperature 0
├── requirements.txt
├── .env.example
└── .gitignore
```

---

## Требования

| Компонент | Минимум | Рекомендуется |
|---|---|---|
| OS | Windows 10 / Linux / macOS | Windows 10/11 или Ubuntu 22.04+ |
| Python | 3.11 | 3.13 (проверено) |
| RAM | 8 ГБ | 16 ГБ |
| GPU | не обязателен | NVIDIA ≥6 ГБ VRAM (8B-модель целиком на GPU) |
| Диск | ~10 ГБ | модель ~5 ГБ + браузер + данные |
| Ollama | актуальная | с поддержкой structured outputs |

Без GPU 8B-модель работает на CPU, но медленно (минуты на оффер) — см. «Выбор модели».

---

## Быстрый старт

### 1. Ollama и модель

```bash
# установить Ollama: https://ollama.com/download
ollama pull llama3.1:8b

# кастомная модель с большим контекстом (важно для попапов):
ollama create llama3.1-8k -f Modelfile
```

`Modelfile` (уже в репозитории):
```
FROM llama3.1:8b
PARAMETER num_ctx 8192
PARAMETER temperature 0
```

Проверка:
```bash
ollama ps        # PROCESSOR: 100% GPU (или CPU), CONTEXT: 8192
```

### 2. Проект (Windows)

```bat
git clone https://github.com/NoCommentsCode/competitor-offers-analyzer.git
cd competitor-offers-analyzer
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
copy .env.example .env
python -m scripts.init_db
uvicorn backend.main:app
```

### 2'. Проект (Linux / macOS)

```bash
git clone https://github.com/NoCommentsCode/competitor-offers-analyzer.git
cd competitor-offers-analyzer
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install --with-deps chromium   # --with-deps только Linux
cp .env.example .env
python -m scripts.init_db
uvicorn backend.main:app
```

Открыть **http://127.0.0.1:8000** — веб-интерфейс. Swagger: **/docs**.

> Таблицы БД создаются автоматически при старте (lifespan). `scripts.init_db` — для явной инициализации.

---

## Настройка

### `.env`

| Переменная | По умолчанию | Описание |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///<проект>/data/offers.db` | строка подключения к БД |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | OpenAI-совместимый endpoint Ollama |
| `OLLAMA_MODEL` | `llama3.1:8b` | модель; рекомендуется `llama3.1-8k` |
| `OLLAMA_API_KEY` | `ollama` | заглушка, Ollama не проверяет ключ |
| `APP_HOST` | `127.0.0.1` | хост uvicorn |
| `APP_PORT` | `8000` | порт |
| `DEBUG` | `true` | режим отладки |
| `OWN_DOMAIN` | `dealsy.ru` | домен вашей витрины для сравнения «чего нет у нас» |

`.env` в `.gitignore` — в репозиторий не коммитится. В репо только `.env.example`.

### Выбор модели

- **GPU ≥6 ГБ**: `llama3.1-8k` (качество/скорость ~3–10 с на оффер).
- **CPU / слабая GPU**: `ollama pull llama3.2:3b`, аналогичный Modelfile
  (`FROM llama3.2:3b` + `num_ctx 8192`), `OLLAMA_MODEL=llama3.2-3b-8k`.
  Для извлечения полей карточек/попапов 3B обычно достаточно.
- Проверить, где считается модель: `ollama ps` → колонка `PROCESSOR`.

### Своя витрина

Аналитика сравнивает конкурентов с витриной, чей домен = `OWN_DOMAIN`.
Добавьте свою витрину как конкурента (например `https://dealsy.ru/23/offers`) и соберите её —
она станет базой для «чего нет у нас» и «≈ наш».

---

## Запуск

```bash
# разработка (автоперезагрузка кода):
uvicorn backend.main:app --reload

# продакшен:
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

> **Важно: один процесс/worker.** Прогресс и остановка живут в памяти процесса, фоновые задачи —
> в `BackgroundTasks`, БД — SQLite. Не используйте `--workers > 1`.
>
> **Windows + Playwright:** сбор запускается в отдельном потоке с собственным `ProactorEventLoop`,
> поэтому работает и с `--reload`, и без него (обходит известную проблему SelectorEventLoop).

---

## Использование

### Веб-интерфейс

**Конкуренты**
1. «+ Добавить»: название + URL витрины.
2. «Собрать» — запуск (popups+LLM). Опции: «видимый браузер» (для сайтов с детектом headless),
   лимит офферов, «показать удалённых».
3. Во время сбора: бейдж `running`, прогресс-бар, кнопка «⏹ стоп» (сохранит частичное).
4. По завершении: toast с количеством, статус `success/stopped/failed`, история запусков ниже.
5. ✎ правка, 🗑 мягкое удаление, ↩ восстановление.

**Офферы**
- Фильтр по конкуренту, поиск (подсветка), статус (активные/удалённые/все).
- Колонки: чекбоксы + перетаскивание/стрелки ▲▼; виды: 💾 сохранить, ⚙ менеджер
  (применить/перезаписать/переименовать/удалить). Порядок колонок влияет и на CSV.
- 👁 drawer (карточка/попап/raw/правка), ✎ правка (поля лочатся 🔒), 🗑 скрыть (undo в toast).
- Чекбоксы → «Сравнить» (2–3 оффера, наш vs конкурент, «только различия»).
- Массово: «Скрыть выбранные» (undo), «Снять выбор».

**Аналитика**
- Сводка по конкурентам (всего / нет у нас / покрытие), сортировка.
- «Показать» → список отсутствующих: поиск, фильтр по категориям (клик по диаграмме),
  сортировка, свои колонки/виды, «⬇ CSV видимые».
- «≈ наш» — LLM-поиск похожего нашего оффера (вердикт + причина), ⟳ — перепроверка.
- Панель алертов с кнопкой «Пересобрать».
- «⬇ CSV полный» — все отсутствующие, все поля.

### CLI

```bash
# сбор одной витрины с сохранением в БД:
python -m scripts.test_scraper https://ris.promo/ --headed --save-db

# все витрины по умолчанию, с попапами и LLM:
python -m scripts.test_scraper --headed --save-db --popups --llm

# лимит 10 офферов, пересобрать LLM-маппинг API:
python -m scripts.test_scraper https://flocktory.com/interchange/<id> --save-db --limit 10 --remap

# только DOM (отладка), без API:
python -m scripts.test_scraper https://ris.promo/ --dom --headed
```

Флаги: `--headed` видимый браузер · `--save-db` писать в БД · `--llm` извлечение карточек ·
`--popups` обход попапов · `--limit N` · `--remap` пересобрать маппинг · `--dom` форс DOM.

### Локи полей

Правка поля в drawer → поле лочится (🔒) и **не перезаписывается сборщиком**.
Снять лок — 🔓 в режиме правки или `POST /api/offers/{id}/locks {"fields":[...],"locked":false}`.

---

## REST API (кратко)

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/competitors?include_deleted=` | список конкурентов |
| POST | `/api/competitors` | добавить |
| PATCH/DELETE | `/api/competitors/{id}` | правка / мягкое удаление |
| POST | `/api/competitors/{id}/restore` | восстановить |
| GET | `/api/offers?competitor_id=&q=&limit=&offset=&include_deleted=&only_deleted=` | список офферов |
| GET | `/api/offers/counts` | количество по конкурентам |
| GET | `/api/offers/{id}` / `/{id}/html` | оффер / сырой HTML |
| PATCH/DELETE | `/api/offers/{id}` | правка (лочит поля) / скрыть |
| POST | `/api/offers/{id}/restore` / `/{id}/locks` | восстановить / локи |
| POST | `/api/scraping/run/{competitor_id}?popups=&llm=&limit=&remap=&headed=` | запуск сбора |
| GET | `/api/scraping/runs?competitor_id=&limit=` | история запусков |
| POST | `/api/scraping/runs/{run_id}/stop` | остановить |
| GET | `/api/scraping/runs/{run_id}/progress` | живой прогресс |
| GET | `/api/analytics/summary` / `/missing` / `/missing.csv` | сводка / отсутствующие / CSV |
| GET | `/api/analytics/closest?offer_id=&force=` | LLM-поиск похожего нашего |
| GET | `/api/analytics/alerts` | алерты мониторинга |
| GET | `/health` | healthcheck |

Полная интерактивная документация: **/docs**.

---

## Скрипты

| Скрипт | Назначение |
|---|---|
| `scripts.init_db` | создать таблицы |
| `scripts.test_db` | смоук-тест БД и дедупликации |
| `scripts.test_llm_extract` | тест LLM-извлечения на сэмплах из `samples/` |
| `scripts.test_scraper` | CLI-сбор (флаги выше) |
| `scripts.cleanup_offers` | чистка мусорных promo_code/CTA/картинок-URL, слияние дублей |
| `scripts.migrate_competitors` | миграция: domain/showcase_urls, слияние дублей конкурентов |
| `scripts.migrate_iteration_a` | миграция: is_deleted, search_text |
| `scripts.migrate_iteration_b` | миграция: manual_fields |
| `scripts.fix_domains` | бэкфилл доменов + слияние дублей |

> Свежая установка: только `init_db`. Миграции нужны лишь при обновлении со старых версий.

---

## Данные и артефакты

- `data/offers.db` — SQLite: конкуренты, офферы, запуски, кэш LLM-матчинга.
- `data/api_mappings/<домен>.json` — LLM-маппинг полей API конкурента (кэш). Удалить файл или
  `--remap`, чтобы пересобрать.
- `debug_html/<домен>/` — на каждый запуск: `page.html`, `page.png`, `cards/`, `popups/`,
  `net_*.json` (перехваченные API), `metrics.json`, `offers_api.json`, `offers_mapped.json`.
  Это ваш датасет для отладки промптов и маппингов.
- `samples/` — HTML карточек/попапов для `test_llm_extract`.

Всё это в `.gitignore`.

---

## Деплой на сервер (Linux)

### systemd

```ini
# /etc/systemd/system/coa.service
[Unit]
Description=Competitor Offers Analyzer
After=network.target ollama.service

[Service]
User=coa
WorkingDirectory=/opt/competitor-offers-analyzer
ExecStart=/opt/competitor-offers-analyzer/venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8000
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now coa
```

Ollama ставится как сервис (`curl -fsSL https://ollama.com/install.sh | sh`), модель и Modelfile —
как в быстром старте. Приложение читает `.env` из своей директории.

### nginx (reverse proxy + доступ)

```nginx
server {
    listen 80;
    server_name coa.example.com;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_read_timeout 300s;
        # auth_basic "restricted"; auth_basic_user_file /etc/nginx/.htpasswd;
    }
}
```

> **Встроенной авторизации нет.** Не выставляйте приложение в интернет открытым:
> слушайте `127.0.0.1` и/или закройте proxy basic-auth / VPN / firewall.

### Docker (опционально)

`Dockerfile`:
```dockerfile
FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && playwright install --with-deps chromium
COPY . .
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

`docker-compose.yml`:
```yaml
services:
  ollama:
    image: ollama/ollama:latest
    volumes: [ollama:/root/.ollama]
    # для GPU: раскомментируйте и установите nvidia-container-toolkit
    # deploy:
    #   resources:
    #     reservations:
    #       devices: [{driver: nvidia, count: all, capabilities: [gpu]}]
  app:
    build: .
    environment:
      OLLAMA_BASE_URL: http://ollama:11434/v1
      OLLAMA_MODEL: llama3.1-8k
    volumes:
      - ./data:/app/data
      - ./debug_html:/app/debug_html
    ports: ["8000:8000"]
    depends_on: [ollama]
volumes: {ollama: {}}
```

```bash
docker compose up -d --build
docker compose exec ollama ollama pull llama3.1:8b
docker compose cp Modelfile ollama:/tmp/Modelfile
docker compose exec ollama ollama create llama3.1-8k -f /tmp/Modelfile
```

> На headless-сервере опция «видимый браузер» недоступна (нет дисплея). Stealth покрывает
> большинство сайтов; витрины с агрессивной капчей могут требовать отдельного подхода.

---

## Мониторинг

Каждый запуск пишет метрики: найдено карточек, открыто попапов, извлечено/новых/обновлено,
редиректы, ошибки, traceback. Алерты (`/api/analytics/alerts` и панель в UI):
- `drop` — извлечено на ≥40% меньше, чем в прошлом успешном запуске (сломалась разметка/API);
- `failed` — последний запуск упал;
- `stale` — не собирался >7 дней;
- `never` — ни разу не собирался.

---

## Troubleshooting

| Симптом | Причина / решение |
|---|---|
| Сбор из веба падает мгновенно, `NotImplementedError` | Старая версия без Proactor-потока. Обновите `scraping_service.py` (сбор в отдельном потоке). |
| Сайт не отдаёт данные headless (напр. giftclick) | Детект headless. Включите «видимый браузер» или обновите stealth. |
| Обрезанные/пустые поля у больших попапов | Контекст 4096. Создайте `llama3.1-8k` (num_ctx 8192) и укажите в `.env`. |
| Очень медленно на CPU | 8B на CPU. Перейдите на 3B-модель. |
| Дубли конкурентов (dealsy и т.п.) | `scripts.fix_domains` / `scripts.migrate_competitors`. |
| Мусорные promo_code / CTA / URL-картинки, дубли офферов | `scripts.cleanup_offers`. |
| 409 при добавлении ранее удалённого конкурента | Создание оживает soft-deleted (актуальная версия). |
| Фронт не обновляется после правок | Кэш: bump `?v=` в `index.html` + Ctrl+F5. |
| Кириллический поиск не находил | Решено нормализованным `search_text` (актуальная версия). |
| Капча (lovipodarki) | Stealth/headed; на headless-сервере может не пройти. |

---

## Ограничения и этика

- SQLite и один worker — рассчитано на сотни офферов и внутреннее использование.
  При росте можно мигрировать на PostgreSQL (заменить `DATABASE_URL`/драйвер), не тестировалось.
- Инструмент собирает **публичные** витрины для внутреннего конкурентного анализа.
  Уважайте условия сайтов и нагрузку: не запускайте сбор чаще необходимого, используйте лимиты.
- Не коммитьте `.env`, `data/`, `debug_html/`, `samples/` — они в `.gitignore`.

---

## Лицензия

MIT (или укажите свою).