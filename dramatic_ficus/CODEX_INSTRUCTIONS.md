# Драматичный фикус — техническое задание для Codex

## 1. Задача и границы проекта

Реализуй полностью работоспособную демонстрационную лабораторную работу по программной инженерии. Предметная область: виртуальный датчик влажности почвы и Telegram-бот, который от лица фикуса эмоционально сообщает владельцу, что ему нужна вода. У каждого пользователя один собственный фикус. Администратор имитирует физический датчик из отдельной локальной веб-панели. Пользователь Telegram не меняет влажность, а смотрит состояние и выбирает драматичность сообщений. Уведомления приходят автоматически.

Приоритеты: простота запуска на Windows 10, прозрачная объектно-ориентированная архитектура, воспроизводимость демонстрации, отсутствие лишней инфраструктуры. Не добавляй функций, которые не описаны здесь. Не используй настоящий датчик, LLM, облачную БД, Docker, Redis, Celery, React, микросервисы, вебхуки, регистрацию по паролю, несколько растений у одного пользователя, графики или сложные ORM.

### Согласованные решения и принятые по умолчанию параметры

Из переписки: Python, Aiogram 3, FastAPI, SQLite, JSON-реплики, локальная панель, отдельное растение у каждого пользователя, независимые влажность/драма/высыхание, автоматические уведомления и антиспам. Исходные изображения в общей переписке не загрузились; требования восстановлены из текстовых сообщений.

Численные параметры ниже — предлагаемые демонстрационные значения, а не утверждённые ранее требования. Вынеси их в конфигурацию:
- начальная влажность 60%, драма 3;
- здоровое растение: 40–100%, хочет пить: 20–39%, критическое: 0–19%;
- ручной полив +20 п.п., высушивание −20 п.п.;
- естественное высыхание −1 п.п. каждые 60 секунд работы приложения;
- проверка уведомлений каждые 5 секунд;
- минимальный интервал между автоматическими сообщениями одному пользователю 60 секунд;
- история последних 30 событий в панели (максимум 100 по API).

## 2. Технологии и архитектурное решение

Python 3.11 или 3.12; Aiogram 3 (long polling), FastAPI + Uvicorn, aiosqlite, python-dotenv, pytest, pytest-asyncio, httpx для тестов. Подбери совместимые версии, запиши проверенные версии в requirements.txt и requirements-dev.txt. SQLite — один локальный файл, доступ асинхронно. HTML/CSS/JS без сборщика. Один процесс, один asyncio event loop. Хост HTTP строго 127.0.0.1, порт 8000 по умолчанию. Telegram требует интернет, панель — нет. Секрет токена только в .env.

Оригинальная многослойная концепция удачна: бот, бизнес-логика, хранилище, пул реплик. FastAPI оправдан только для отдельной панели. Не выделяй датчик и бота в разные процессы: это усложнит синхронизацию, развёртывание и диагностику. Вместо отдельного администратора в БД — локальный оператор ноутбука. Отдельная таблица plants не нужна: связь пользователя и фикуса строго 1:1, одна запись хранит обе части состояния. Доменный класс PlantState всё равно представляет растение явно.

```mermaid
flowchart TD
    TG["Telegram-бот"] --> PS["PlantService"]
    WEB["FastAPI-панель"] --> PS
    BG["BackgroundWorker"] --> PS
    BG --> NS["NotificationService"]
    NS --> PS
    NS --> AS["AntiSpamService"]
    NS --> DS["DramaService"]
    NS --> TX["TelegramNotifier"]
    PS --> R["PlantRepository"]
    R --> DB["SQLite"]
    DS --> JSON["drama_pool.json"]
```

Правила: интерфейсы вызывают сервисы, а не SQL. Репозиторий не знает о Telegram или HTTP. Домен не импортирует инфраструктуру. Антиспам и определение состояния — чистые функции/методы, без БД. Никаких глобальных изменяемых singleton: зависимости создаются в main и передаются явно.

## 3. Структура репозитория

```text
dramatic_ficus/
  app/
    __init__.py
    main.py
    config.py
    domain.py
    database/
      __init__.py
      database.py
      repository.py
      schema.sql
    services/
      __init__.py
      plant_service.py
      drama_service.py
      anti_spam_service.py
      notification_service.py
      background_worker.py
    bot/
      __init__.py
      handlers.py
      keyboards.py
      notifier.py
    web/
      __init__.py
      routes.py
      schemas.py
      static/
        index.html
        style.css
        app.js
    data/
      drama_pool.json
  tests/
    conftest.py
    test_domain.py
    test_repository.py
    test_plant_service.py
    test_drama_service.py
    test_notifications.py
    test_worker.py
    test_web.py
    test_bot.py
  .env.example
  .gitignore
  requirements.txt
  requirements-dev.txt
  README.md
  CODEX_INSTRUCTIONS.md
```

Runtime БД создаётся в папке runtime/ (в .gitignore). Все пути вычисляй относительно расположения проекта, не текущей директории. Все текстовые файлы UTF-8. Все пакеты app имеют __init__.py.

## 4. Доменная модель (app/domain.py)

Используй dataclass(frozen=True, slots=True) для DTO, Enum со строковыми значениями для состояний и событий, type hints. Время — aware datetime UTC; в БД ISO 8601 UTC одинакового формата. Для тестов передавай now явно или внедряй clock: Callable[[], datetime].

- PlantStatus(str, Enum): HEALTHY="healthy", THIRSTY="thirsty", CRITICAL="critical".
- EventType: REGISTERED, HUMIDITY_SET, WATERED, DRIED, NATURAL_DRYING, DRAMA_CHANGED, NOTIFICATION_SENT со строковыми snake_case значениями.
- PlantState: telegram_user_id:int; chat_id:int; display_name:str; username:str|None; humidity:int; drama_level:int; created_at:datetime; updated_at:datetime; last_notification_at:datetime|None; last_notified_humidity:int|None; notification_enabled:bool.
- Event: id:int; telegram_user_id:int; type:EventType; old_value:int|None; new_value:int|None; message:str|None; created_at:datetime.
- NotificationCandidate: telegram_user_id:int; chat_id:int; humidity:int; drama_level:int; status:PlantStatus.
- DomainError(Exception); PlantNotFoundError(DomainError); ValidationError(DomainError).
- get_status(humidity:int)->PlantStatus: validates 0..100, returns status according to thresholds.
- clamp_humidity(value:int)->int: restrict to 0..100. Manual direct set uses validation and does not silently clamp; incremental actions use clamp.
- validate_drama(level:int)->None: only integer 1..5, reject bool.
- validate_humidity(value:int)->None: only integer 0..100, reject bool.

No separate User, Sensor or Admin classes: no independent behavior justifies them in this small project. PlantService implements simulated sensor behavior.

## 5. Конфигурация (app/config.py)

Class Settings (frozen dataclass): bot_token:str; db_path:Path; drama_pool_path:Path; host:str="127.0.0.1"; port:int=8000; initial_humidity:int=60; initial_drama:int=3; water_step:int=20; dry_step:int=20; drying_interval_seconds:int=60; drying_amount:int=1; check_interval_seconds:int=5; notification_cooldown_seconds:int=60.
Settings.from_env()->Settings: load .env, require BOT_TOKEN unless explicit test construction, validate positive numeric parameters and valid ranges, forbid non-loopback host. Do not log token. Use clear Russian error if missing. Optional DB_PATH, PORT and interval overrides through env. No mandatory external dependencies beyond requirements.

## 6. SQLite, схема и атомарность

```sql
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS plants (
    telegram_user_id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    display_name TEXT NOT NULL,
    username TEXT,
    humidity INTEGER NOT NULL CHECK(humidity BETWEEN 0 AND 100),
    drama_level INTEGER NOT NULL CHECK(drama_level BETWEEN 1 AND 5),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_notification_at TEXT,
    last_notified_humidity INTEGER CHECK(last_notified_humidity BETWEEN 0 AND 100),
    notification_enabled INTEGER NOT NULL DEFAULT 1 CHECK(notification_enabled IN (0,1))
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_user_id INTEGER NOT NULL REFERENCES plants(telegram_user_id),
    event_type TEXT NOT NULL CHECK(event_type IN (
      'registered','humidity_set','watered','dried','natural_drying',
      'drama_changed','notification_sent')),
    old_value INTEGER,
    new_value INTEGER,
    message TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_events_user_id ON events(telegram_user_id, id DESC);
```

Database(path:Path), app/database/database.py:
- async open()->None: create parent directory, open one aiosqlite connection, row_factory=Row; PRAGMA foreign_keys=ON, busy_timeout=5000, journal_mode=WAL for file DB; run schema.sql.
- async close()->None: close after tasks stop.
- async transaction(): async context manager acquires asyncio.Lock, BEGIN IMMEDIATE, yields connection, commits if successful, rollbacks on exception or cancellation, releases lock.
- async read(): async context manager uses same lock (including reading cursor results) to avoid seeing uncommitted writes. No nested transactions. DB lock is never held while contacting Telegram.

PlantRepository(database:Database), app/database/repository.py:
- async get(user_id:int)->PlantState|None.
- async list_all()->list[PlantState]: stable order by user ID.
- async register(user_id:int, chat_id:int, display_name:str, username:str|None, initial_humidity:int, initial_drama:int, now:datetime)->PlantState: insert if absent and event registered atomically; otherwise update identity/chat/enabled only, preserve humidity, drama and notification state; no duplicate event.
- async change_humidity(user_id:int, *, absolute:int|None, delta:int|None, event_type:EventType, now:datetime)->PlantState: exactly one of absolute/delta; read current and compute inside transaction, validate, clamp delta, update and append event only when changed. If new humidity >=40 clear last_notified_humidity but retain last_notification_at for cooldown. Return current snapshot. Missing user raises PlantNotFoundError.
- async change_drama(user_id:int, level:int, now:datetime)->PlantState: validate; update and append event atomically only on actual change.
- async list_events(user_id:int, limit:int=30)->list[Event]: descending id; validate existing user, parameterized SQL.
- async record_notification(user_id:int, sent_humidity:int, text:str, now:datetime)->None: update last_notification_at; set last_notified_humidity to sent_humidity if current humidity still <40, otherwise NULL; insert notification_sent event (new_value=sent_humidity, message=text). Called only after successful delivery.
- async set_notification_enabled(user_id:int, enabled:bool)->None: disable when bot blocked, restore via /start.
- private _row_to_plant, _row_to_event; private _insert_event(connection, ...).
Use placeholders everywhere. Never concatenate untrusted input into SQL. No DB writes from handlers/routes. Update timestamps only for state or metadata changes. Do not log every status read or failed no-op action.

## 7. Сервисы и зависимости

### PlantService(repository:PlantRepository, settings:Settings, clock)
Public methods, all async:
- register_user(user_id, chat_id, display_name, username=None)->PlantState.
- get_plant(user_id)->PlantState: missing -> PlantNotFoundError.
- list_plants()->list[PlantState].
- set_humidity(user_id, value:int)->PlantState: validate, repository.change_humidity absolute with HUMIDITY_SET.
- water(user_id)->PlantState: change by +settings.water_step, WATERED.
- dry(user_id)->PlantState: change by −settings.dry_step, DRIED.
- set_drama(user_id, level:int)->PlantState: validate and persist.
- dry_all()->None: take current list of plant IDs, perform atomic change_humidity delta −drying_amount for each, NATURAL_DRYING; 0 stays 0 without event. No offline catch-up: time flows while app is running only. Iteration error logged, cancellation propagated.
- get_history(user_id, limit=30)->list[Event].
- mark_notification_sent(user_id, humidity, text)->None.
- disable_notifications(user_id)->None.

### DramaService(pool_path:Path, rng:random.Random|None)
- load()->None: read UTF-8 JSON once at startup, validate all required status/level keys and nonempty lists of nonblank strings, reject malformed or missing file with precise Russian message. No silent fallbacks.
- choose_message(status:PlantStatus, drama_level:int)->str: choose randomly from corresponding list; callable for healthy status too, though not sent automatically. Inject deterministic RNG for tests. Level affects style, not plant status or timing.

### AntiSpamService(cooldown_seconds:int)
- should_notify(plant:PlantState, now:datetime)->bool, pure:
  1. If notifications disabled or humidity >=40 → false.
  2. If last_notification_at exists and elapsed < cooldown_seconds → false.
  3. If last_notified_humidity equals humidity → false.
  4. Otherwise true.
A change in drama alone does not reset suppression. Improved but still low humidity may qualify (still needs water); normal humidity clears previous humidity marker, but not cooldown. On startup, use persisted values to prevent repeated notifications. No automatic healthy messages. Cooldown is per user; failure does not consume cooldown.

### TelegramNotifier(bot:aiogram.Bot), app/bot/notifier.py
- async send(chat_id:int, text:str)->None: bot.send_message, plain text (no parse mode). Raises SDK exceptions. NotificationService must depend on structural Protocol Notifier with same method to enable fake notifier in tests; no generic broker abstraction.
- Exception TelegramForbiddenError: NotificationService disables notifications.
- TelegramRetryAfter: delay this user's retry until provider retry_after, use in-memory retry dictionary.
- Other network or Telegram API errors: log user ID without token, retry on later cycle with in-memory 30-second backoff. Do not block all other users. Do not record success.

### NotificationService(plant_service, drama_service, anti_spam, notifier, clock)
- async check_all()->None: list plants, iterate independently, call _check_one(user_id); log per-user exceptions and continue (CancelledError must propagate). One check cycle at a time; use asyncio.Lock if exposed to another caller, but only BackgroundWorker normally invokes it.
- async _check_one(user_id)->bool: fetch current snapshot, check retry/backoff, should_notify, choose phrase, format "🌱 Фикус — влажность: N%\n<реплика>", await notifier.send, only after success call mark_notification_sent with sent humidity and actual message. Clear retry marker on success. A concurrent panel update during send may result in one slightly stale message; next cycle rechecks current state; acceptable for demo. Persisting successful delivery after a process crash is best effort, not exactly-once. Never hold DB lock across HTTP send.
- Notification calls are made only by background worker, not by web routes, not by Telegram status commands.

### BackgroundWorker(plant_service, notification_service, settings)
- async run_drying()->None: loop, await asyncio.sleep(drying_interval_seconds), then dry_all(); log unexpected cycle errors, continue; CancelledError propagates.
- async run_notifications()->None: check_all on startup, then sleep check_interval_seconds after each cycle; same exception policy.
Use separate tasks so Telegram delays do not freeze natural drying. No APScheduler. No other threads/processes needed.

## 8. Реплики (app/data/drama_pool.json)

JSON format: top-level keys healthy, thirsty, critical. Each maps string keys "1".."5" to arrays of Russian phrases. At least 3 distinct phrases per combination (45 total). No dynamic generation or placeholders. Examples:
```json
{
  "healthy": {"1":["Мне комфортно."],"2":["Спасибо за заботу."],"3":["Я расцвёл от радости!"],"4":["О, благодетель!"],"5":["Да восславится животворная влага!"]},
  "thirsty": {"1":["Пожалуйста, полей меня."],"2":["Почва уже подсохла."],"3":["Мои корни мечтают о воде!"],"4":["Ты забыл о моих корнях?!"],"5":["Неужто иссяк источник надежды?"]},
  "critical": {"1":["Мне срочно нужна вода."],"2":["Я очень сильно пересох."],"3":["Спаси мои листья!"],"4":["Моё зелёное сердце увядает!"],"5":["О, рок! Последняя капля жизни покидает меня!"]}
}
```
This is format illustration only; expand every array to >=3 original phrases. Styles: 1 factual, 2 mildly dissatisfied, 3 emotional, 4 dramatic reproach, 5 theatrical tragedy. No abuse toward owner.

## 9. Telegram interface

app/bot/keyboards.py functions main_keyboard()->ReplyKeyboardMarkup; drama_keyboard()->InlineKeyboardMarkup. Main menu Russian buttons: «🌿 Состояние», «🎭 Уровень драмы», «ℹ️ Помощь». Inline buttons 1..5 with callback data drama:1 ... drama:5. No humidity editing commands/buttons in Telegram.

app/bot/handlers.py:
def create_router(plant_service:PlantService)->Router: create router and closures with injected service.
- /start: only private chats; use message.from_user.id, chat.id, full_name, username; register, reply welcome, menu and current status. Repeat /start preserves state; after unblock enables notifications.
- /status or matching menu button: get current user state; render humidity/status/drama. No notification sent event. If not registered, prompt /start.
- /drama or menu button: explain five levels, display current level and keyboard.
- callback drama:N: validate exact format and range, use callback.from_user.id, not callback payload for identity; set drama; answer callback promptly and reply confirmation. Missing user asks /start. Malformed input receives answer with readable error. 
- /help or menu label: available commands and explanation that soil moisture is controlled by sensor/admin.
- Fallback: tell user to choose menu or /help. Ignore group messages and callbacks originating outside private chats. Do not support registration through other commands.
- helper format_status(plant)->str: Russian status labels; fixed clear format. Catch domain errors and report user-friendly text; unexpected failures logged, no traceback in chat.
Bot token is never passed to browser. Use long polling with allowed_updates from router and handle_signals=False (main handles shutdown).

## 10. HTTP API и панель

app/web/schemas.py: Pydantic response/input models. HumidityInput.value: strict int constrained 0..100. PlantResponse: telegram_user_id, display_name, username, humidity, drama_level, status, updated_at, notification_enabled. Do not expose chat_id, token or internal retry markers. EventResponse: id, type, old_value, new_value, message, created_at. Datetimes ISO 8601 UTC. Explicit mapping from domain objects.

app/web/routes.py: create_web_app(plant_service:PlantService, settings:Settings)->FastAPI. Mount /static; GET / serves index.html via FileResponse. JSON content type for data. HTTP routes:
| Method | Path | Service | Success |
|---|---|---|---|
| GET | /api/plants | list_plants | 200 array PlantResponse |
| GET | /api/plants/{user_id} | get_plant | 200 PlantResponse |
| PUT | /api/plants/{user_id}/humidity | set_humidity | 200 PlantResponse |
| POST | /api/plants/{user_id}/water | water | 200 PlantResponse |
| POST | /api/plants/{user_id}/dry | dry | 200 PlantResponse |
| GET | /api/plants/{user_id}/events?limit=30 | get_history | 200 array EventResponse |
| GET | /health | none | 200 {"status":"ok"} |

PUT body {"value":25}; POST water/dry no body. limit strict integer 1..100, user_id >0. Missing plant -> 404 {"detail":"Растение не найдено"}. Invalid JSON, unsupported types/range -> 422. Unexpected error -> 500 generic, log server side. No API for creating/deleting users or editing drama. Swagger optional local /docs.
Host fixed at loopback; do not enable CORS, do not publish port. For mutation requests require custom header X-Local-Panel: 1, reject foreign Origin if supplied (same local origin only), and accept allowed Host localhost or 127.0.0.1 plus port using TrustedHostMiddleware. This is minimal local protection against cross-origin browser actions, not authentication. Clearly document that anyone with access to local account can use panel.

### UI
index.html: title «Драматичный фикус — симулятор датчика», select users by displayed name + Telegram ID, empty state «Запустите бота и отправьте /start», selected plant card with percentage/progress bar, status badge, drama level read only, last update, slider range=0..100 and numeric preview, button «Установить влажность», buttons «Полить» and «Высушить», event list, connection/error indicator.
style.css: modest green theme, responsive for notebook, legible semantic labels; no CDN.
app.js: async fetch API same-origin; use textContent and createElement (never innerHTML from user values). Keep selection by numeric ID, refresh list/state/history every 5 seconds without overwriting unsaved slider edits; initialize slider on selection change or successful write. Ignore stale responses if selection changed while fetching; disable mutation controls while request pending. On success refresh selected data and history. On error show readable message and keep current selection. For action requests use X-Local-Panel header. Polling should not overlap; schedule next refresh after previous completes. No user passwords or sensitive information in localStorage. Empty database does not produce errors.

## 11. Композиция и жизненный цикл (app/main.py)

Define async main()->None and if __name__=="__main__": asyncio.run(main()). Construction order:
1. Settings.from_env, configure standard logging (no token, no full payloads).
2. Database.open; repository; PlantService; DramaService.load; AntiSpamService.
3. aiogram.Bot, Dispatcher; include create_router; TelegramNotifier.
4. NotificationService, BackgroundWorker, FastAPI app, uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=settings.port, workers=1, reload=False)).
5. Start four asyncio tasks: server.serve(), dp.start_polling(bot, handle_signals=False, close_bot_session=False), worker.run_drying(), worker.run_notifications().
6. Own shutdown centrally: avoid competing signal handlers (Uvicorn's signal capture must be disabled via small Server subclass overriding capture_signals for pinned version if necessary; verify behavior with installed versions). Wait for first task termination and propagate unexpected errors, log clearly. On Ctrl+C or task failure request server.should_exit, stop dispatcher if running, cancel remaining tasks, await gather(return_exceptions=True), close bot session, close DB. Ensure cleanup on partial initialization failure using try/finally or AsyncExitStack. No forced process kill required in normal operation. If port occupied or token invalid, exit with clear error. No Uvicorn multiprocess/reload. Print panel URL on startup after successful initialisation.
If SDK requires network during polling initialization, README must state internet prerequisite. No credentials in tests; use fake notifier and isolated test app.

## 12. Алгоритмы сценариев

### Registration
```mermaid
sequenceDiagram
    participant U as Telegram
    participant S as PlantService
    participant R as PlantRepository
    U->>S: /start + identity
    S->>R: register()
    R-->>S: Existing or new plant
    S-->>U: Current state
```

### Admin humidity change
Panel sends selected user ID and new humidity → FastAPI validates → PlantService → repository updates only that row and writes event in same transaction → JSON returned → panel refreshes. Other plants unchanged. Notification check runs independently, not synchronously in request.

### Automatic notification
```mermaid
flowchart TD
    A["Check plant"] --> B{"Enabled and below 40%?"}
    B -- No --> Z["Skip"]
    B -- Yes --> C{"Cooldown elapsed?"}
    C -- No --> Z
    C -- Yes --> D{"Humidity differs from last sent?"}
    D -- No --> Z
    D -- Yes --> E["Choose phrase and send"]
    E --> F{"Delivered?"}
    F -- Yes --> G["Persist sent state and event"]
    F -- No --> H["Log and defer retry"]
```

### Example demonstration
Register A and B; both 60% and drama 3. A sets drama 5. Panel selects A, sets 15%; B remains 60%. After next notification check A receives theatrical critical text; B receives nothing. Repeated check with unchanged 15% sends nothing. Change A to 10% within cooldown: no immediate send; after cooldown it may send. Water A until at least 40%; warning marker reset, no notification. Restart app: last persisted humidity and levels remain. Natural drying decreases each independently while process runs. For quick demo override intervals in .env, keeping positive values and cooldown.

## 13. Testing

Use pytest, pytest-asyncio; temp db_path per test, fixture initializes schema and closes cleanly; fake clock and FakeNotifier with list of sent messages and configurable errors. No real Telegram or internet in automated tests. Avoid actual 60-second waits.
- Domain: boundary 0,19,20,39,40,100; reject −1,101, bool, float, drama outside 1..5; clamp incremental.
- Repository: first /start makes one plant and registered event; repeated registration preserves state; isolation A/B; transaction rollback prevents orphaned event; no-op creates no event; persistence after reconnect; concurrent two delta writes do not lose updates; limits and ordering; unknown ID.
- Service: watering at 95 saturates 100; drying 5 saturates 0; dry_all all registered plants, no event at zero; drama unchanged humidity; crossing healthy resets marker but retains cooldown.
- Drama: all fifteen cells valid, deterministic RNG, invalid JSON/missing key/empty repo fails startup. Phrase always from correct status and level.
- AntiSpam: healthy, disabled, missing timestamp, same humidity, different humidity during cooldown, exact elapsed boundary, after recovery. Restart suppression.
- Notifications: success writes marker/event; failure writes neither, retry backoff; blocked user disabled; one error does not prevent second user delivery; no messages to healthy plant; updated drama changes tone without forcing duplicate.
- Worker: test one tick via fake service/short controlled interval; cancellation exits. No unbounded sleeping test.
- Web: httpx.AsyncClient with ASGITransport; 200 all routes, unknown 404, invalid types 422, range boundaries, missing custom header forbidden, cross-origin rejected, static file returns, no token/chat ID in responses.
- Bot: mock incoming data or use fake Bot session to test handlers registration, /status, invalid callback and missing user; verify caller ID used, group ignored.
- Manual: Windows launch, panel at localhost, Telegram /start, 2 accounts if available, verify selection independence, notifications, slider limits, empty list, Ctrl+C and restart.

## 14. Installation and README

README in Russian with steps:
1. Install Python 3.11/3.12 from official distribution, check py --version.
2. Open Telegram @BotFather, create bot /newbot, copy token to local .env (do not share).
3. From project folder in PowerShell:
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
.\.venv\Scripts\python.exe -m app.main
```
Use py -3.12 if installed instead. Direct interpreter path avoids ExecutionPolicy issues; no activation required.
4. Open http://127.0.0.1:8000, send /start to bot, select user. Stop Ctrl+C.
5. Tests: install requirements-dev.txt then .\.venv\Scripts\python.exe -m pytest -q.
6. Troubleshooting: missing Python launcher, invalid token, no internet, port busy (set PORT), SQLite permissions, empty list until /start, cooldown behavior. Explain that no messages are sent while app stopped.
.env.example:
```dotenv
BOT_TOKEN=
PORT=8000
DRYING_INTERVAL_SECONDS=60
CHECK_INTERVAL_SECONDS=5
NOTIFICATION_COOLDOWN_SECONDS=60
```
.gitignore includes .env, .venv/, __pycache__/, .pytest_cache/, runtime/, *.db, *.db-wal, *.db-shm. Do not commit credentials or runtime data.

## 15. План реализации для Codex

1. Inspect existing repository before changes; preserve unrelated files. Establish structure, config, domain, schema and repository with tests.
2. Implement PlantService, DramaService and JSON data with tests.
3. Implement anti-spam, notifier protocol, NotificationService and workers; check isolation and persistence.
4. Implement Telegram handlers/keyboards; use fake transport for tests.
5. Implement HTTP API and static panel. Verify API and manual UI.
6. Compose runtime and robust shutdown. Add README, dependency files, env example. Run complete tests.
7. Review layer dependencies, look for direct SQL or secret leaks, race conditions, unused abstractions. Fix issues and rerun tests.
8. Report created files, actual test results, instructions and any unverified manual behavior. Do not invent a successful live Telegram run without token.

## 16. Критерии готовности

- One command starts a single Python process with both Telegram and localhost panel.
- Registration produces precisely one independent plant per Telegram account; repeated /start is idempotent.
- Users can see their plant and select drama 1..5; there is no sensor manipulation from Telegram.
- Panel can select any registered plant, set 0..100 and increment/decrement; history and state immediately reflect actions.
- Plants dry independently; automatic messages match status/level and are suppressed according to cooldown/change rules; no message for healthy plants.
- DB persists humidity, drama, events and notification markers across restarts.
- No external database, Docker, real sensor, UI compilation, paid API or webhook required.
- Clear Russian UI and README, no secrets committed, no direct SQL in interface code, no deadlocks on shutdown.
- Automated tests pass; manual Telegram demonstration is documented separately if token unavailable.
- Keep scope simple: if a design choice is not covered here, choose the smallest testable implementation consistent with these rules and document the choice. Never silently change agreed business requirements.
