# Competitor Ad-Intelligence Workflow

Повторюваний AI-workflow: збирає **активну рекламу конкурентів** у вузькій ніші
(D2C skincare/сироватки, ринки **UK + Німеччина**), через LLM розкладає кожен
креатив на структуру (**hook / offer / CTA / кут / формат / мова**), складає чисту
таблицю в Google Sheets, **дедуплікує**, перевіряє AI-результати й оформлює все в
SOP для повторення 10–100 разів.

> Кейс під роль «AI-операційний спеціаліст»: нечітка задача → критерії → інструмент
> → тест → збір → AI-структурування → таблиця → перевірка → висновок → SOP.

## Пайплайн
```
collect (Meta Ad Library API) → hard-dedup (ad_id) → qualify brands
   → soft-dedup (text/url) → AI-extract (strict JSON + confidence)
   → AdRecord (+ review_status) → aggregate Brands → Google Sheets / CSV
   → diff vs last run → Telegram alert (APScheduler)
```

## Швидкий старт (офлайн-демо, без жодних ключів)
```bash
pip install -r requirements.txt          # для демо досить: pip install pydantic
python main.py --once --mock             # читає collectors/sample_ads.json
# результат → ./output/ads.csv, brands.csv, conclusions.txt
```
Демо показує весь цикл: кваліфікацію брендів, дедуп, строгу AI-екстракцію,
роутинг у `needs_review` і автогенерований висновок.

```bash
pytest -q                                # smoke-тести mock-пайплайну (офлайн)
```

## Реальний запуск
```bash
cp .env.example .env      # заповнити META_TOKEN, ключ LLM, Google SA, Telegram
python main.py --once     # збір через Meta Ad Library API → Google Sheets
python main.py --serve    # щотижневий рефреш + Telegram-діф (APScheduler)
```

## Що в таблиці (Google Sheet)
- **Ads** — 1 рядок = 1 креатив (hook, hook_type, offer, cta, angle, format, мова,
  дні в роботі, confidence, статус перевірки, джерело).
- **Brands** — агрегація: активних оголошень, різних креативів, сигнал масштабування
  (✅/⚠️/—), топ hook-патернів, вердикт.
- **Conclusions** — висновок + рекомендації + **обмеження інструментів** (авто-генерація).
- **SOP** — кроки, поля, критерії якості, типові помилки (див. [SOP.md](SOP.md)).

## Перевірка AI (а не «AI сказав = факт»)
1. pydantic-схема `AdExtraction` (строгий JSON + enum) — невалідне не проходить;
2. `confidence < 0.7` → `needs_review`;
3. промпт «не вигадуй» (null + нижчий confidence);
4. ручний спот-чек ~10% → [validation_log.csv](validation_log.csv).

## Структура
```
collectors/  meta_api.py · apify_scraper.py (скелет, ToS-ризик) · sample_ads.json
ai/          extract.py (LLM + pydantic + retry; mock-провайдер) · prompts.py
storage/     sheets.py (Sheets/CSV) · dedup.py (3-рівневий + стан для діфу)
models.py · config.py · pipeline.py · scheduler.py · notify.py · main.py
SOP.md · README.md · Dockerfile · docker-compose.yml
```

## Docker

Контейнеризовано для відтворюваного запуску без локального Python — потрібен лише
встановлений Docker.

**Передумови:** заповнений `.env` (для реального запуску) і, якщо пишемо в Google
Sheets, файл ключа в `./credentials/sa.json` (шлях у `.env`: `GOOGLE_SA_JSON=./credentials/sa.json`).

### Збірка образу
```bash
docker compose build           # або: docker build -t ad-intel .
```

### Одноразовий прохід
```bash
# офлайн-демо (без ключів, дані з sample_ads.json → ./output):
docker compose run --rm ad-intel python main.py --once --mock

# реальний збір (бере .env: Meta + Gemini + Google Sheets):
docker compose run --rm ad-intel python main.py --once
```
`--rm` прибирає контейнер після завершення. `run` перевизначає дефолтну команду
(`--serve`) разовою.

### Планувальник (щотижневий рефреш + Telegram-діф)
```bash
docker compose up -d           # фон, дефолтна команда — python main.py --serve
docker compose logs -f         # дивитись лог у реальному часі
docker compose down            # зупинити
```
`restart: unless-stopped` піднімає контейнер після збою чи ребуту хоста, тож рефреш
продовжує йти за розкладом (щопонеділка 09:00 Europe/Kyiv).

### Томи (volumes) та де лишаються дані
| Том | Призначення |
|-----|-------------|
| `./output:/app/output` | CSV-вивід, коли Sheets не налаштовано |
| `./.state:/app/.state` | стан між запусками (дедуп + база для діфу) — переживає перезапуск контейнера |
| `./credentials:/app/credentials:ro` | Google SA-ключ лишається **на хості**, у образ не пакується; `:ro` = тільки читання |

### Секрети
`.env` і `credentials/` додані в [.dockerignore](.dockerignore) — **не потрапляють в образ**.
`.env` підключається на рантаймі через `env_file`, ключ — через том. Тож образ можна
збирати/ділити без витоку токенів.

### Зміна параметрів без перезбірки
Параметри обсягу/порогів читаються з `.env` на старті (`MAX_PAGES_PER_TERM`,
`MAX_ADS_EXTRACT`, `CONFIDENCE_THRESHOLD` тощо) — змінив `.env` і перезапустив
контейнер, образ перебирати не треба.

## Обмеження (коротко)
Meta API: повне комерційне покриття лише ЄС/UK; paused-оголошення зникають миттєво;
віддає текст + `snapshot_url`, не файл креативу. Apify — лише як альтернатива для
не-ЄС ринків (ризик ToS). Деталі — у [SOP.md](SOP.md) розділ 8.
