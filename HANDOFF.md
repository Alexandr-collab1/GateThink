# HANDOFF — передача контексту наступному Claude

> Цей файл написав Claude (сесія 29.11.2026) для наступного Claude, який продовжить роботу над проєктом.
> Прочитай його повністю перед будь-якими змінами. Тут: хто користувач, що ми вирішили і чому, як влаштований код, що перевірено, а що ні, і що робити далі.

---

## 1. Користувач і як з ним працювати

- Пише **українською** — відповідай українською. Інтерфейс програми англійською (ринок — увесь світ).
- Програмує на **Python**. ПК: Ubuntu, **GNOME на X11**, 16 ГБ RAM, **RTX 3050 8 ГБ**, 12 потоків CPU.
- **Диск майже повний (98%, ~1–3 ГБ вільно)**. Не створюй великих файлів без потреби; великі артефакти (`dist/`, `build/`) видаляй після перевірки.
- **Грошей немає.** Тільки безкоштовні рішення: жодних платних API, хостингу чи підписок за замовчуванням. Платний Claude лишився в коді як опція на майбутнє.
- Вимоги до продукту, які він додавав по черзі (усі мають виконуватись): унікальність, застосунок для ПК, **велика аудиторія**, розв'язує реальну проблему, **доведена користь**, люди готові платити, просто реалізувати, можна перевірити на своєму ПК **без вебкамери й додаткового обладнання**.
- Стиль: хоче дій, а не довгих переліків варіантів. Не любить, коли ідеї «маленькі» або «за це ніхто не платитиме». Коротко звітуй, що зроблено і що НЕ перевірено.

## 2. Як обрали ідею (щоб не пропонувати відкинуте знову)

Відкинуто (вже існує, мала аудиторія або не платитимуть): громадські сайти для України, «Carfax» для квартир, реєстр довговічності речей, job shadowing, паспорт речей, трекер КЕП, нормоконтроль курсових, режим економії мобільного трафіку, idle-ігри та улюбленці для робочого столу (Bongo Cat, Desktop Island…), «Screen Distance» через вебкамеру (вебкамера недоступна), дайджест сповіщень, аудит резервних копій, вартість електрики по іграх, «заробити час у грі задачами» (дублює iOS-застосунки), перехід з Windows на Linux, timelapse обличчя дитини, ШІ-звуки для D&D, напарник для ETS2.

**Обрано: Tollgate.** Перед відкриттям сайту, що відволікає (YouTube, Reddit, TikTok, Steam…), на весь екран з'являється одне питання з навчальних файлів користувача. Відповів — сайт вільний N хвилин.
- Користь доведена: Dunlosky et al. (2013) — лише **practice testing** і **distributed practice** мають «high utility» серед 10 технік навчання. Програма автоматично перетворює перечитування на ці дві техніки.
- Оригінальність: генератори карток з PDF існують (RemNote, Knowt, Flashka), але вони не вбудовують питання у звичайний день за ПК. Механіки «плата питанням за вхід на YouTube» ніде не знайшли.
- Аудиторія: студенти й школярі в усьому світі, люди, що готуються до сертифікацій. Гроші пізніше: підписка ~$5.99/міс або ~$39/рік.

## 3. Дизайн

- Полотно з варіантами інтерфейсу: https://claude.ai/artifact/ApgpVF2GruLp3UzzypYoyB (приватне, власник — користувач). Варіанти: A «спокійний» (відповідь словами), B «ігровий» (темний, лайм, 4 варіанти + таймер + XP), C «тихий» (картка в кутку + самооцінка).
- **Обрано: B (ігровий) + обидва типи питань:** тест з 4 варіантами і відповідь словами.
- Палітра (`tollgate/ui/theme.py`): фон `#0E1116`, поверхня `#171B23`, рамка `#2A303C`, текст `#F2F4F8`, приглушений `#A3ACBD`, акцент лайм `#C8F65D` (правильно, прогрес, основні кнопки), помаранчевий `#FFB36B` (помилки, серії). Іконки малюються QPainter-ом (`ui/icons.py`), окремих файлів зображень немає.

## 4. Архітектура

```
/home/skorpy/Site/New
├── tollgate/                 # десктопний застосунок (PySide6)
│   ├── __main__.py           # вхід: python -m tollgate [--toll-now] [--minimized] [--debug]
│   ├── app.py                # Controller: з'єднує все; коли показувати toll; snapshot() для дашборду
│   ├── config.py             # Settings (JSON у ~/.local/share/tollgate/settings.json), шляхи, DEFAULT_SERVER_URL
│   ├── db.py                 # SQLite (~/.local/share/tollgate/tollgate.db): materials, questions, reviews
│   ├── extract.py            # текст з PDF (pymupdf) / PPTX / DOCX / TXT / MD → Chunk(location, text); batches(~6000 симв.)
│   ├── generator.py          # generate() → (items, generator, note); офлайн-генератор (визначення + «встав слово»); DEMO_QUESTIONS
│   ├── llm.py                # mode(): direct | server | local | offline; generate_questions(); grade_answer(); Claude-виклики
│   ├── local_ai.py           # Ollama: status() (кеш 30 с), ready(), pull() з прогресом, chat_json() зі схемою
│   ├── grader.py             # перевірка: локально (normalize + difflib), неоднозначне → llm.grade_answer
│   ├── scheduler.py          # інтервальне повторення в стилі SM-2; recall_probability()
│   ├── gamify.py             # XP, рівні (поріг 50·n·(n−1)), серії днів
│   ├── scanner.py            # MaterialScanner: кожні 60 с сканує папку Study, обробляє файли у фоновому потоці
│   ├── activity.py           # активне вікно: X11 (xprop) і Windows (ctypes); Wayland і macOS не підтримуються
│   └── ui/
│       ├── toll_window.py    # повноекранне питання: тест (A–D) або поле для відповіді, таймер, XP, Skip
│       ├── dashboard.py      # головне вікно: Home (картки, heatmap, предмети), Materials (таблиця)
│       ├── settings_page.py  # Settings: локальний ШІ (Check, Download model) → толли → платний Claude (необов'язково)
│       ├── tray.py           # іконка в треї: Open, Ask me now, Pause 1 h, Quit
│       ├── widgets.py        # Card, label(), progress(), Heatmap, clear_layout()
│       ├── theme.py, icons.py
├── server/                   # НЕОБОВ'ЯЗКОВИЙ платний сервер для тестерів (FastAPI): коди доступу + ліміти + Claude
│   ├── app.py (/health, /v1/status, /v1/generate, /v1/grade), codes.py (SQLite), manage.py (CLI), Dockerfile
├── packaging/build.py, launcher.py   # PyInstaller → dist/Tollgate-<ver>-<os>.zip
├── scripts/fix-ollama.sh            # ремонт служби Ollama на ПК користувача (запускати через sudo)
├── .github/workflows/build.yml       # збірка для Windows і Linux через GitHub Actions (ще не запускалася)
├── tests/                    # test_core.py, test_server.py, test_local_ai.py — 46 тестів, усі OK
├── README.md, TESTERS.md, TESTERS.uk.md, SERVER.md, run.sh, requirements.txt
```

### Потоки даних
1. **Файли → питання:** `scanner.scan()` знаходить нові або змінені файли в `~/Study/<Предмет>/…` (предмет = перша підпапка) → `extract.extract()` → `generator.generate()` → `db.add_questions()`. Файл зник з папки → `forget_missing_materials()` видаляє його питання.
2. **Відволікання → toll:** `ActivityWatcher` кожні 1.5 с читає заголовок активного вікна → `matching_trigger()` → `Controller.on_distraction()` → `_toll_allowed()` (немає відкритого toll, не на паузі, минула вільна хвилина `cooldown`, не вичерпано `daily_limit`) → `db.next_question()` → `TollWindow`.
3. **Відповідь:** тест → `grade_choice()`; текст → `grade_text()` у `ThreadPoolExecutor` (результат повертається сигналом `_graded`) → `finished(dict)` → `Controller._toll_finished()` → `scheduler.review()` + `db.update_schedule()` + `db.add_review()`.
4. **ШІ з'явився** (Ollama запустили або додали ключ): `Controller.refresh()` → `_upgrade_when_ai_appears()` видаляє матеріали з `generator == "offline"` і пересканує їх.

### Режими генерації (`llm.mode`, пріоритет зверху вниз)
1. `direct` — власний ключ Claude (`settings.api_key`, `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` або існує `~/.config/anthropic`).
2. `server` — заповнені `access_code` і `server_url` (наш FastAPI-сервер).
3. `local` — `use_local_ai` увімкнено і в Ollama є модель `local_model` (**безкоштовно, основний режим**).
4. `offline` — вбудований генератор.

### Ключові контракти
- Питання (dict, у БД): `kind` (`text`|`choice`), `question`, `answer`, `options` (рівно 4 різні, для choice), `correct_index` (0–3), `explanation`, `source` ("файл · page N").
- **ШІ пише не питання, а «картки»** (`llm.CARD_SCHEMA`): `question`, `answer` (1–4 слова), `wrong_answers` (3), `explanation`, `location`. Далі все робить Python:
  - `generator.card()` чистить картку і відкидає «неправильні» варіанти, довші за саму відповідь;
  - `generator.grounded()` перевіряє, що відповідь справді є в матеріалі (за першими 5 літерами слів, тож різні форми слова теж збігаються);
  - мова питання має збігатися з мовою матеріалу (`generator.language()` → `uk`/`en`; у промпт явно йде «Language: Ukrainian»);
  - `cards_to_questions()` вирішує, яка картка стане тестом, а яка відповіддю словами, і сам ставить правильний варіант на випадкову позицію. Тому модель **не може позначити правильним неправильний варіант**.
- `llm.GRADE_SCHEMA`: `verdict` (correct|partial|wrong) і `feedback`. Ті самі схеми йдуть в Ollama (`format`) і в Claude (`output_config.format`). `grader.shares_a_word()`: оцінка «partial» від ШІ без жодного спільного слова з еталоном знижується до «wrong».
- Вердикти й XP (за бажанням користувача **XP лише за правильну відповідь**): correct 10 (+5, якщо вклався в таймер), partial 0, wrong 0, skip −5 (−10, коли вільні пропуски закінчились).
- **Мова інтерфейсу** (`tollgate/i18n.py`): `tr("English {x}", x=…)` + словник `UK`, `count(n, "day")` з українськими формами множини. `Settings.ui_language` (порожньо = мова системи); вибір у Settings, зміна одразу перебудовує вікно (`Controller._rebuild_ui`; старе вікно лише ховається, а не видаляється — див. п. 5). Демо-питання підміняються мовою інтерфейсу (`generator.demo_questions`). `tests/test_i18n.py` падає, якщо в якогось `tr()`-рядка немає перекладу.
- Розклад: correct → 1 д, 3 д, далі ×ease; wrong → через 30 хв; skip → через 1 год.

### Налаштування (`config.Settings`)
`study_folder` (~/Study), `triggers`, `daily_limit` 15, `cooldown_minutes` 10, `timer_seconds` 30, `skips_per_day` 3, `choice_ratio` 0.5, `questions_per_chunk` 6, `use_local_ai` True, `local_model` "qwen3.5:2b-q4_K_M", `ollama_url`, `model` "claude-opus-5-5", `api_key`, `server_url`, `access_code`, `paused_until`.

## 5. Технічні нюанси, на які вже наступили (не повторюй)

- **Anthropic SDK 2.14 використовує `httpx2`, а не `httpx`.** Starlette TestClient теж на `httpx2`. У тестах патчити `httpx2.request`/`get`/`post`/`stream`.
- Без облікових даних SDK кидає **`TypeError`** ("Could not resolve authentication method"), а не APIError. Він ловиться в `llm._structured_call`.
- Claude-виклики: `client.beta.messages.create(... betas=["server-side-fallback-2026-07-01"], fallbacks="default", output_config={"effort": ..., "format": {"type": "json_schema", "schema": ...}})`. Модель `claude-opus-5-5` (дефолт від скіла claude-api). **Реально жодного разу не викликалось** — ключа немає.
- **Qt:** правило `font-size` для `QWidget` у глобальному QSS перебиває `setFont()`, тому його прибрано. `clear_layout()` має робити `hide()` + `setParent(None)` перед `deleteLater()`, інакше лишаються «привиди» карток. **Не можна відпускати останнє посилання на `TollWindow` всередині його ж сигналу** (падіння `malloc_consolidate`); використовується `deleteLater()` і `_retired_toll`.
- Перевірка UI без екрана: `QT_QPA_PLATFORM=offscreen`, `widget.grab().save("x.png")`, потім подивитися PNG. Повний «fullscreen» в offscreen має розмір 800×800.
- Не запускай програму на справжньому екрані користувача без попередження: toll відкривається на весь екран.
- Одного разу (29.11) offscreen-сценарій «перемкнути мову → відкрити питання» впав з `malloc_consolidate`; після того, як старе вікно перестали видаляти через `deleteLater`, у 5 повторах падіння не було. Якщо повториться — дивись на видалення Qt-об'єктів, поки фонові потоки ще шлють їм сигнали.
- **«Програма не бачить мій PDF» (01.12):** насправді файл обробляли, але цього не було видно. Якщо закрити програму посеред генерації, файл лишається `processing` з 0 питань і при наступному запуску обробляється заново (у PDF на 15 сторінок 7 частин, ~80 с на GPU). Тепер файл видно одразу (`scanner` шле `changed` після `start_material`), прогрес «частина N з M» показують головна й таблиця матеріалів (`MaterialScanner.progress()`), «Запитай зараз» пише «Ще готую питання з …», а демо-питання не повертаються, якщо в базі вже є файли користувача.
- `pkill -f "<шаблон>"` у тій самій bash-команді вбиває саму оболонку (exit 144). Зупиняй процеси окремою командою.
- PyInstaller не вміє крос-компіляцію: Windows-збірка лише на Windows або через GitHub Actions. Linux-zip ≈ 250 МБ (PySide6 ≈ 120 МБ, pymupdf ≈ 105 МБ).
- Визначення вікна: на Wayland не працює (лише кнопка «Ask me now»), на macOS не реалізовано.
- **Тести можуть випадково звертатися до справжньої Ollama**, якщо вона запущена: `llm.mode()` перевіряє її статус. Тому в тестах патчиться `has_own_key`, `local_ai.ready` або `httpx2.*`. Сервер створено з `Settings(use_local_ai=False)`: він працює тільки з Claude.

## 6. Ollama на ПК користувача (стан на 29.11.2026)

- Встановлено `/usr/local/bin/ollama` 0.32.9. **Системна служба зламана:** `/usr/share/ollama` належить root, тому служба падає з `permission denied` у нескінченному циклі перезапусків. Sudo вимагає пароль, тож Claude не може це полагодити сам. Для користувача є готовий скрипт:
  **`sudo bash scripts/fix-ollama.sh`** — зупиняє ручний `ollama serve`, переносить `~/.ollama/models` у `/usr/share/ollama/.ollama/models` (той самий диск, тому миттєво і без повторного завантаження), робить `chown ollama:ollama` і вмикає службу.
- Зараз Ollama запущено **вручну від користувача** (`ollama serve` у фоні сесії Claude). Моделі лежать у `~/.ollama/models`. Після перезавантаження ПК запуститься лише зламана служба: треба або полагодити її, або знову виконати `ollama serve`.
- Модель **`qwen3.5:2b-q4_K_M` завантажена** через `local_ai.pull()` (за `ollama list` — 1.9 ГБ). Вільного місця на диску після неї ~1.3 ГБ.
- **Реальна перевірка (29.11):** на GPU ~9–13 с на частину матеріалу разом із самоперевіркою; перший запит після запуску ~100 с, поки модель вантажиться в пам'ять. Перевірка відповіді словами ~1 с.
  - Перший прогін (без карток і самоперевірки) мав 2/7 тестів з неправильно позначеною відповіддю і питання англійською для українського матеріалу. Це виправлено картками, явною мовою і `grounded()`.
  - **Самоперевірка** (`llm.verify_cards`, `generator._self_checked`, лише в локальному режимі, temperature 0): друге звернення до моделі перевіряє кожну картку за матеріалом. На 8 ручних картках (4 правильні, 4 хибні, серед них «Матрична РНК») при temperature 0.2 вона вгадала 21 з 24 разів; тепер стоїть temperature 0. Щоб компенсувати відсіяне, локальна модель отримує запит на `questions_per_chunk + 2` карток.
  - Після всіх виправлень: усі питання з біології й економіки фактично правильні, відгуки мовою питання. Кількість питань з короткого конспекту коливається (3–6).
  - Лишилось: незграбна граматика («Що складається клітинна мембрана?»); дистрактори в англійських тестах іноді цілими реченнями.
  - Скрипт перевірки: `/tmp/claude-1000/-home-skorpy-Site-New/f7f5c63e-e52e-4d2c-92fa-e830a8be6fae/scratchpad/real_local_test.py` (scratchpad може зникнути; він генерує питання з UK/EN конспектів і оцінює 5 відповідей словами).

## 7. Що перевірено, а що ні

| Перевірено | НЕ перевірено |
|---|---|
| 46 юніт-тестів (логіка, БД, витяг тексту, картки, офлайн-генератор, сервер з моком Claude, Ollama з моком HTTP) | Реальні запити до Claude (немає ключа) |
| Offscreen-знімки всіх вікон; повний цикл toll → XP → розклад | Повна програма з Ollama на справжньому екрані (живий toll на YouTube) |
| **Реальна генерація і перевірка відповідей через Ollama** (п. 6) | |
| Сервер, запущений справжнім uvicorn, і клієнт через реальний HTTP | Визначення YouTube у живому браузері на екрані користувача |
| Linux-збірка PyInstaller запускалась і робила питання (потім `dist/` видалено, щоб звільнити диск) | Windows-збірка і GitHub Actions |

## 8. Що робити далі (пріоритет)

1. Користувач має запустити `sudo bash scripts/fix-ollama.sh`. Потім перевір `systemctl is-active ollama` і `ollama list`.
2. Якість: граматика й дистрактори (п. 6). Можна спробувати більшу модель (4B), коли на диску з'явиться місце. Перевіряти тільки реальним прогоном, а не моками.
3. Git: репозиторій створено (гілка `main`, перший коміт). Далі GitHub (безкоштовно; `gh` не встановлено, потрібен акаунт користувача) → Actions → Windows-zip → GitHub Releases. Потім роздати тестерам [TESTERS.uk.md](TESTERS.uk.md) / [TESTERS.md](TESTERS.md), замінивши `[ВАШ КОНТАКТ]` / `[YOUR CONTACT]`.
4. Ідеї на потім: режим іспиту («бос», є в дизайні B); FSRS замість SM-2; вбудовані шрифти Space Grotesk/Inter; підтримка Wayland (через розширення браузера); менша збірка (виключити numpy тощо); форма відгуків; монетизація (підписка) лише після відгуків тестерів.

## 9. Корисні команди

```bash
cd /home/skorpy/Site/New
./run.sh                                   # запуск (створить .venv при першому запуску)
.venv/bin/python -m tollgate --toll-now    # одразу показати питання
.venv/bin/python -m unittest discover -s tests
.venv/bin/python -m pyflakes tollgate server packaging tests
.venv/bin/python packaging/build.py        # Linux zip у dist/ (~250 МБ — пам'ятай про диск)
ollama list; curl -s localhost:11434/api/tags
```

## 10. Пам'ять Claude Code

Довготривала пам'ять проєкту: `~/.claude/projects/-home-skorpy-Site-New/memory/` (індекс `MEMORY.md`, файл `product-idea-search.md`). Онови її, якщо зміняться рішення.
