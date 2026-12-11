"""Interface language: English (source strings) and Ukrainian.

tr("English text {x}", x=1) returns the text in the current language; count(n, "day") gives "5 days" / "5 днів".
"""

from __future__ import annotations

LANGUAGES = {"en": "English", "uk": "Українська"}
_language = "en"


def set_language(code: str) -> None:
    global _language
    _language = code if code in LANGUAGES else "en"


def current() -> str:
    return _language


def system_default() -> str:
    from PySide6.QtCore import QLocale
    return "uk" if QLocale.system().language() == QLocale.Language.Ukrainian else "en"


def tr(text: str, **values) -> str:
    template = UK.get(text, text) if _language == "uk" else text
    return template.format(**values) if values else template


# English one/other, Ukrainian one/few/many (1 день, 2 дні, 5 днів)
PLURALS = {
    "day": ("day", "days", "день", "дні", "днів"),
    "file": ("file", "files", "файл", "файли", "файлів"),
    "question": ("question", "questions", "питання", "питання", "питань"),
    "toll": ("toll", "tolls", "питання", "питання", "питань"),
}


def count(n: int, word: str) -> str:
    one, other, uk_one, uk_few, uk_many = PLURALS[word]
    if _language != "uk":
        return f"{n} {one if n == 1 else other}"
    if n % 10 == 1 and n % 100 != 11:
        form = uk_one
    elif 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        form = uk_few
    else:
        form = uk_many
    return f"{n} {form}"


UK = {
    # ---- toll window
    "Continue": "Продовжити",
    "Type your answer and press Enter": "Введіть відповідь і натисніть Enter",
    "I don’t know": "Не знаю",
    "Check  ⏎": "Перевірити  ⏎",
    "Level {n}": "Рівень {n}",
    "Streak: {days}": "Серія: {days}",
    "Start a streak today": "Почніть серію сьогодні",
    "Today: {tolls}": "Сьогодні: {tolls}",
    "Skip — costs {cost} XP · {left} left today": "Пропустити — мінус {cost} XP · залишилось {left} сьогодні",
    "Skip anyway — costs {cost} XP": "Все одно пропустити — мінус {cost} XP",
    "{s} s · speed bonus": "{s} с · бонус за швидкість",
    "No speed bonus": "Без бонусу за швидкість",
    "Could not check the answer.": "Не вдалося перевірити відповідь.",
    "Answer: {answer}": "Відповідь: {answer}",
    "TOLL": "ПИТАННЯ",
    "CHOOSE ONE": "ОБЕРІТЬ ВАРІАНТ",
    "WRITE THE ANSWER": "НАПИШІТЬ ВІДПОВІДЬ",
    "Click an option or press A–D": "Клацніть варіант або натисніть A–D",
    "Checking your answer…": "Перевіряю відповідь…",
    "{name} is locked until you answer": "{name} заблоковано, доки ви не відповісте",
    "Quick question": "Швидке питання",
    "Correct": "Правильно",
    "Almost": "Майже",
    "Not this time": "Цього разу ні",
    "speed bonus": "бонус за швидкість",
    "no XP": "без XP",
    "{name} is open for {minutes} min. ": "{name} відкрито на {minutes} хв. ",
    "Next review in {when}.": "Наступне повторення через {when}.",
    "{n} min": "{n} хв",
    "{n} h": "{n} год",
    # ---- tray
    "Open Tollgate": "Відкрити Tollgate",
    "Ask me now": "Запитай зараз",
    "Pause for 1 hour": "Пауза на 1 годину",
    "Resume tolls": "Відновити питання",
    "Quit": "Вийти",
    # ---- dashboard
    "Home": "Головна",
    "Materials": "Матеріали",
    "Settings": "Налаштування",
    "Level": "Рівень",
    "Streak": "Серія",
    "Today": "Сьогодні",
    "answered · {n} skipped": "відповідей · пропущено {n}",
    "{xp} / {ceiling} XP to Level {next}": "{xp} / {ceiling} XP до рівня {next}",
    "Done for today. Keep it going tomorrow.": "На сьогодні все. Продовжуйте завтра.",
    "Answer 1 question today to keep it.": "Дайте 1 відповідь сьогодні, щоб не втратити серію.",
    "Answer a question to start a streak.": "Дайте відповідь, щоб почати серію.",
    "{due} questions waiting · limit {limit} tolls a day": "Чекають на повторення: {due} · ліміт {limit} на день",
    "Last 12 weeks": "Останні 12 тижнів",
    "{n} questions answered": "Усього відповідей: {n}",
    "STATUS": "СТАН",
    "Paused until {time}": "Пауза до {time}",
    "Resume": "Відновити",
    "Tolls are on": "Питання увімкнені",
    "Pause 1 h": "Пауза 1 год",
    "Subjects": "Предмети",
    "Put PDF, PPTX or DOCX files into your study folder. Each subfolder becomes a subject.":
        "Покладіть PDF, PPTX або DOCX у папку для навчання. Кожна підпапка стане предметом.",
    "{questions} questions · {due} due": "Питань: {questions} · на повторення: {due}",
    "mastery": "засвоєно",
    "Less": "Менше",
    "More": "Більше",
    "Put PDF, PPTX, DOCX, TXT or MD files into your study folder. Each subfolder is a subject, for example "
    "Study/Biology/lecture-4.pdf. New files are picked up within a minute.":
        "Покладіть PDF, PPTX, DOCX, TXT або MD у папку для навчання. Кожна підпапка — окремий предмет, "
        "наприклад Study/Біологія/лекція-4.pdf. Нові файли з'являються тут протягом хвилини.",
    "Open folder": "Відкрити папку",
    "Rescan now": "Пересканувати",
    "Regenerate selected": "Переробити вибрані",
    "Combine folder": "Об'єднати папку",
    "Separate folder": "Роз'єднати папку",
    "New questions for the selected files, different from the current ones. XP and history stay.":
        "Нові питання для вибраних файлів, інші, ніж зараз. XP та історія зберігаються.",
    "Make questions from all files of the selected file's folder together (for example a lecture, a textbook "
    "chapter and notes on one topic). Select a combined folder to separate it again.":
        "Питання з усіх файлів папки вибраного файлу разом (наприклад, лекція, розділ підручника й конспект "
        "з однієї теми). Виберіть об'єднану папку, щоб роз'єднати її.",
    "Still making questions from {title}. Try again when it is done.":
        "Ще готую питання з {title}. Спробуйте, коли буде готово.",
    "{folder}: each file gets its own questions again.": "{folder}: кожен файл знову має власні питання.",
    "{folder}: making questions from all its files together.": "{folder}: готую питання з усіх файлів разом.",
    "Remove demo questions": "Прибрати демо-питання",
    "File": "Файл",
    "Subject": "Предмет",
    "Questions": "Питань",
    "Made by": "Хто створив",
    "Learned": "Вивчено",
    "Status": "Стан",
    "Added": "Додано",
    "ready": "готово",
    "processing": "обробка",
    "empty": "порожньо",
    "error": "помилка",
    "local AI": "локальний ШІ",
    "offline": "вбудований генератор",
    "demo": "демо",
    # level titles
    "Novice": "Новачок", "Learner": "Учень", "Apprentice": "Підмайстер", "Student": "Студент",
    "Scholar": "Знавець", "Expert": "Експерт", "Master": "Майстер", "Sage": "Мудрець", "Legend": "Легенда",
    # ---- status lines and notifications
    "Study folder: {folder} ({files})": "Папка для навчання: {folder} ({files})",
    "Questions by: {by}": "Питання робить: {by}",
    "Claude ({model}), your own API key": "Claude ({model}), ваш API-ключ",
    "Claude via the Tollgate server, access code {code}": "Claude через сервер Tollgate, код {code}",
    "free local AI ({model}) — your files stay on this computer":
        "безкоштовний локальний ШІ ({model}) — файли не залишають комп'ютер",
    "built-in generator — for better questions turn on free local AI in Settings":
        "вбудований генератор — для кращих питань увімкніть локальний ШІ в налаштуваннях",
    "Tolls appear on: {sites}": "Питання з'являються на: {sites}",
    "Window detection: on": "Визначення вікон: увімкнено",
    "Window detection: not available on this system yet — use “Ask me now”":
        "Визначення вікон: на цій системі поки недоступне — користуйтеся «Запитай зараз»",
    "Most tolls today: {site} ({n})": "Найчастіше сьогодні: {site} ({n})",
    "No questions yet. Add study files to your folder.": "Питань ще немає. Додайте навчальні файли в папку.",
    "Still making questions from {title}. They will appear when it is done.":
        "Ще готую питання з {title}. Вони з'являться, щойно обробка завершиться.",
    "Making questions from {title} (part {n} of {total})": "Готую питання з {title} (частина {n} з {total})",
    "Making questions from {title}": "Готую питання з {title}",
    "processing: part {n} of {total}": "обробка: частина {n} з {total}",
    "Your files are being turned into questions. Subjects appear here when they are ready.":
        "З ваших файлів зараз робляться питання. Предмети з'являться тут, щойно вони будуть готові.",
    "New questions": "Нові питання",
    "{title}: {questions} ({by})": "{title}: {questions} ({by})",
    "built-in generator": "вбудований генератор",
    # ---- settings
    "Interface language": "Мова інтерфейсу",
    "Free AI questions (Ollama)": "Безкоштовні питання від ШІ (Ollama)",
    "Ollama runs a small AI model on your own computer: no account, no payment, and your files never leave the "
    "computer. Without it Tollgate still works, with simpler questions made from the definitions in your files.":
        "Ollama запускає невелику модель ШІ прямо на вашому комп'ютері: без реєстрації, без оплати, і файли "
        "нікуди не надсилаються. Без неї Tollgate теж працює, але питання простіші — з визначень у ваших файлах.",
    "Use local AI when it is available": "Використовувати локальний ШІ, коли він доступний",
    "Local AI": "Локальний ШІ",
    "Check": "Перевірити",
    "Download model": "Завантажити модель",
    "Model": "Модель",
    "Browse": "Огляд",
    "Study folder": "Папка для навчання",
    "Words in a window title that start a toll, separated by commas":
        "Слова в заголовку вікна, на які з'являється питання, через кому",
    "Tolls appear on": "Питання з'являються на",
    "Tolls per day, at most": "Питань на день, не більше",
    "Free time after a toll": "Вільний час після питання",
    "Speed-bonus timer": "Таймер бонусу за швидкість",
    "Skips per day": "Пропусків на день",
    "4-option tests among new questions": "Частка тестів з 4 варіантами",
    "Questions per ~6000 characters": "Питань на ~6000 символів",
    "New questions after correct answers": "Нові питання після правильних відповідей",
    "never": "ніколи",
    "When this many questions from a file are answered correctly (or all of them, if it has fewer), "
    "the file gets new questions. 0 = never.":
        "Коли стільки питань з файлу отримали правильну відповідь (або всі, якщо їх менше), "
        "з файлу створюються нові питання. 0 — ніколи.",
    "You know {title} well: {questions} answered correctly. Making new questions from it.":
        "Ви добре знаєте {title}: {questions} з правильною відповіддю. Створюю з нього нові питання.",
    "Reset today": "Скинути день",
    "Count today's tolls from 0 again: the daily limit and free skips start over. XP, streak and history stay.":
        "Почати лік сьогоднішніх питань з 0: денний ліміт і безкоштовні пропуски знову доступні. "
        "XP, серія та історія зберігаються.",
    "Optional: Claude (paid)": "Необов'язково: Claude (платно)",
    "Only if you have a Claude API key or an access code for a Tollgate server. Leave empty to stay free.":
        "Лише якщо у вас є API-ключ Claude або код доступу до сервера Tollgate. Залиште порожнім — і все безкоштовно.",
    "Check code": "Перевірити код",
    "Access code": "Код доступу",
    "Tollgate server": "Сервер Tollgate",
    "Own Claude API key": "Власний API-ключ Claude",
    "Claude model": "Модель Claude",
    "Save settings": "Зберегти",
    "Saved": "Збережено",
    "Checking…": "Перевіряю…",
    "Starting the download…": "Починаю завантаження…",
    "✗ Ollama is not running. Install it for free from ollama.com (or start it), then run:\nollama pull {model}":
        "✗ Ollama не запущена. Встановіть її безкоштовно з ollama.com (або запустіть), потім натисніть "
        "«Завантажити модель» або виконайте:\nollama pull {model}",
    "✗ Ollama is running, but the model is not downloaded yet. Run:\nollama pull {model}":
        "✗ Ollama працює, але модель ще не завантажена. Натисніть «Завантажити модель» або виконайте:\n"
        "ollama pull {model}",
    "✓ Local AI is ready ({model}). Questions are made on this computer, for free.":
        "✓ Локальний ШІ готовий ({model}). Питання створюються на цьому комп'ютері, безкоштовно.",
    "✗ {error}. Install Ollama for free from ollama.com, start it, then try again.":
        "✗ {error}. Встановіть Ollama безкоштовно з ollama.com, запустіть її і спробуйте ще раз.",
    "Downloading {model}: {done} / {total} MB ({percent})": "Завантаження {model}: {done} / {total} МБ ({percent})",
    "✓ {model} is downloaded. Local AI is ready.": "✓ {model} завантажено. Локальний ШІ готовий.",
    "Enter the access code and the server address first.": "Спершу введіть код доступу та адресу сервера.",
    "✓ Code works · {files} file parts and {checks} answer checks left · until {until}":
        "✓ Код працює · залишилось частин файлів: {files}, перевірок відповідей: {checks} · до {until}",
    " min": " хв",
    " s": " с",
}
