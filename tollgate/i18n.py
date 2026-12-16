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
    "Skip": "Пропустити",
    "On battery: {files} wait for the charger to become questions.": "Працює від батареї: {files} чекають на зарядку, щоб стати питаннями.",
    "Make AI questions on battery too": "Робити питання ШІ і від батареї",
    "Off: a laptop on battery leaves new files for when the charger is plugged in. The local AI keeps the processor busy for minutes and drains the battery.":
        "Вимкнено: ноутбук від батареї відкладає нові файли до підключення зарядки. Локальний ШІ хвилинами навантажує процесор і розряджає батарею.",
    "Laptop": "Ноутбук",
    "This computer has {ram} GB of RAM: too little for a local AI. Tollgate makes questions without it.":
        "На цьому комп'ютері {ram} ГБ оперативної пам'яті: замало для локального ШІ. Tollgate робить питання без нього.",
    "This computer has {ram} GB of RAM: use {model} or a smaller model.":
        "На цьому комп'ютері {ram} ГБ оперативної пам'яті: беріть {model} або меншу модель.",
    "Skip anyway": "Все одно пропустити",
    "needs {cost} XP": "треба {cost} XP",
    "−{cost} XP · {left} left": "−{cost} XP · ще {left}",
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
    "Easy": "Легке",
    "Medium": "Середнє",
    "Hard": "Складне",
    "easy questions": "легкі питання",
    "medium questions": "середні питання",
    "hard questions": "складні питання",
    "Correct: +{gain} XP · wrong or “I don’t know”: −{loss} XP": "Правильно: +{gain} XP · помилка або «Не знаю»: −{loss} XP",
    "Skip needs {cost} XP — you have {xp}": "Пропуск коштує {cost} XP — у вас {xp}",
    "Earn XP with correct answers to buy skips. Or press “I don’t know”.":
        "Заробляйте XP правильними відповідями, щоб купувати пропуски. Або натисніть «Не знаю».",
    "{name} is open for {minutes} min (+{perk} for Level {level}).": "{name} відкрито на {minutes} хв (+{perk} за рівень {level}).",
    "{name} is open for {minutes} min.": "{name} відкрито на {minutes} хв.",
    "Level up: Level {n}, {perk} min more free time after a correct answer.":
        "Новий рівень {n}: на {perk} хв більше вільного часу після правильної відповіді.",
    "Level down: Level {n}.": "Рівень знизився: тепер {n}.",
    "{n} correct in a row: harder questions from now on.": "{n} правильні поспіль: тепер складніші питання.",
    "{n} mistakes in a row: easier questions for now.": "{n} помилки поспіль: поки що легші питання.",
    "Difficulty: {level}": "Складність: {level}",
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
    "Easy {easy} · medium {medium} · hard {hard}": "Легкі {easy} · середні {medium} · складні {hard}",
    "Less": "Менше",
    "More": "Більше",
    "Put PDF, PPTX, DOCX, TXT or MD files into your study folder. Each subfolder is a subject, for example "
    "Study/Biology/lecture-4.pdf. New files are picked up within a minute.":
        "Покладіть PDF, PPTX, DOCX, TXT або MD у папку для навчання. Кожна підпапка — окремий предмет, "
        "наприклад Study/Біологія/лекція-4.pdf. Нові файли з'являються тут протягом хвилини.",
    "Open folder": "Відкрити папку",
    "Rescan now": "Пересканувати",
    "Regenerate selected": "Переробити вибрані",
    "Turn off selected": "Вимкнути вибрані",
    "Turn on selected": "Увімкнути вибрані",
    "Stop asking questions from the selected files, or ask them again. Nothing is deleted: the questions keep their progress.":
        "Не ставити питання з вибраних файлів або знову ставити їх. Нічого не видаляється: прогрес питань зберігається.",
    "Untick a file to stop getting questions from it. To regenerate, click a file's name to select it (Ctrl+click "
    "for several).":
        "Зніміть позначку з файлу, щоб він більше не давав питань. Щоб переробити, клацніть назву файлу, щоб "
        "вибрати його (Ctrl+клац — кілька).",
    "Select a file first: click its name in the table, then press “Regenerate selected”.":
        "Спершу виберіть файл: клацніть його назву в таблиці, потім натисніть «Переробити вибрані».",
    "Making new questions ({files}). The file shows “processing” until they are ready.":
        "Роблю нові питання ({files}). Поки вони не готові, у файлу статус «обробка».",
    "Nothing to regenerate: demo questions are fixed, and files that are being processed now are left alone.":
        "Нічого переробляти: демо-питання незмінні, а файли, які зараз обробляються, не чіпаються.",
    "Ask questions from this source": "Ставити питання з цього джерела",
    "off": "вимкнено",
    "Turned off: {n} (Materials)": "Вимкнено: {n} (див. «Матеріали»)",
    "Adaptive": "Адаптивно",
    "Easy only": "Лише легкі",
    "Medium only": "Лише середні",
    "Hard only": "Лише складні",
    "Starts with easy questions. 3 correct answers in a row bring harder questions, 2 mistakes in a row bring easier ones.":
        "Спершу легкі питання. 3 правильні відповіді поспіль — складніші питання, 2 помилки поспіль — легші.",
    "Only easy questions: a term, name, place or date, asked with the words of your material.":
        "Лише легкі питання: термін, назва, місце чи дата, словами вашого матеріалу.",
    "Only medium questions: why, what for or what happens, or one fact asked in other words.":
        "Лише середні питання: чому, навіщо чи що відбувається, або факт іншими словами.",
    "Only hard questions: each needs two facts from different places of your material.":
        "Лише складні питання: кожне потребує двох фактів з різних місць матеріалу.",
    "None of your questions is “{level}” yet, so you get the closest ones.":
        "Серед ваших питань ще немає рівня «{level}», тож будуть найближчі за складністю.",
    "Now: {level}.": "Зараз: {level}.",
    "Correct +{e} / +{m} / +{h} XP (easy / medium / hard) · wrong or “I don’t know” −{le} / −{lm} / −{lh} · skip −{skip}":
        "Правильно +{e} / +{m} / +{h} XP (легке / середнє / складне) · помилка або «Не знаю» −{le} / −{lm} / −{lh} · пропуск −{skip}",
    "Level perk: +{n} min of free time after a correct answer": "Бонус рівня: +{n} хв вільного часу після правильної відповіді",
    "Level 2 adds a minute of free time after every correct answer":
        "Рівень 2 додає хвилину вільного часу після кожної правильної відповіді",
    "Combine folder": "Об'єднати папку",
    "Separate folder": "Роз'єднати папку",
    "New questions for the selected files, different from the current ones. XP and history stay.":
        "Нові питання для вибраних файлів, інші, ніж зараз. XP та історія зберігаються.",
    "Make questions from all files of the selected file's folder together (for example a lecture, a textbook "
    "chapter and notes on one topic). Select a combined folder to separate it again.":
        "Питання з усіх файлів папки вибраного файлу разом (наприклад, лекція, розділ підручника й конспект "
        "з однієї теми). Виберіть об'єднану папку, щоб роз'єднати її.",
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
    "Questions from all your sources are turned off. Turn some on in Materials.":
        "Питання з усіх ваших джерел вимкнено. Увімкніть потрібні в «Матеріалах».",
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
    "own neural network": "власна нейромережа",
    "neural": "власна нейромережа",
    "Tollgate’s own neural network — built in, works without Ollama":
        "власна нейромережа Tollgate — вбудована, працює без Ollama",
    # ---- lock after no answer
    "Keep the site locked after Skip or “I don’t know”": "Не відкривати сайт після «Пропустити» чи «Не знаю»",
    "On: skipping, “I don’t know” or an empty answer gives no free time. The next question comes at once, until you "
    "answer one correctly. The daily limit does not open the site then; only Pause does.":
        "Увімкнено: пропуск, «Не знаю» або порожня відповідь не дають вільного часу. Наступне питання з'являється "
        "одразу, доки ви не відповісте правильно. Денний ліміт тоді сайт не відкриває, лише пауза.",
    "No answer": "Без відповіді",
    "Lock after wrong answers in a row": "Блокувати після неправильних відповідей поспіль",
    "This many missed answers in a row (wrong, “I don’t know” or Skip, “Ask me now” questions too) lock the sites "
    "(YouTube, TikTok…) until you answer a question correctly. 0 = never.":
        "Стільки помилок поспіль (неправильна відповідь, «Не знаю» чи пропуск, і в «Запитай зараз» теж) блокують сайти (YouTube, TikTok…), доки ви "
        "правильно не відповісте на питання. 0 = ніколи.",
    "Missed answers in a row: {n}. {name} is locked until you answer a question correctly.":
        "Помилок або пропусків поспіль: {n}. {name} заблоковано, доки ви правильно не відповісте на питання.",
    "Missed answers in a row left before the sites lock: {n}.":
        "Ще помилок або пропусків поспіль до блокування сайтів: {n}.",
    "Missed answers in a row: {n}. YouTube, TikTok and the other sites are locked until you answer a question "
    "correctly.":
        "Помилок або пропусків поспіль: {n}. YouTube, TikTok та інші сайти заблоковано, доки ви правильно не "
        "відповісте на питання.",
    "The sites stay locked: answer a question correctly to open them.":
        "Сайти лишаються заблокованими: відповідайте правильно на питання, щоб відкрити їх.",
    "Sites are locked until you answer a question correctly.":
        "Сайти заблоковано, доки ви правильно не відповісте на питання.",
    "{name} stays locked until a correct answer": "{name} заблоковано до правильної відповіді",
    "{name} stays locked: the next question comes at once.": "{name} лишається заблокованим: наступне питання — одразу.",
    "{name} stays locked: answer the next question correctly to open it.":
        "{name} лишається заблокованим: відповідайте правильно на наступне питання, щоб відкрити.",
    # ---- settings
    "Interface language": "Мова інтерфейсу",
    "Context: {context}": "Контекст: {context}",
    "Who makes the questions": "Хто складає питання",
    "Tollgate’s own neural network is built in: a few kilobytes, no download, works on any computer. Its questions "
    "are simpler: a gap in a sentence of your notes or “Who / What …?”. Ollama runs a bigger AI model on your own "
    "computer (free, a few GB to download): its questions are richer, but it is slower and needs 8 GB of RAM.":
        "Власна нейромережа Tollgate вбудована: кілька кілобайтів, без завантаження, працює на будь-якому "
        "комп'ютері. Її питання простіші: пропуск у реченні вашого конспекту або «Хто / Що …?». Ollama запускає "
        "більшу модель ШІ на вашому комп'ютері (безкоштовно, кілька ГБ завантаження): питання багатші, але вона "
        "повільніша і потребує 8 ГБ RAM.",
    "Tollgate’s own neural network (built in)": "Власна нейромережа Tollgate (вбудована)",
    "Local AI (Ollama)": "Локальний ШІ (Ollama)",
    "Files already made into questions keep them. To remake a file with the other engine, select it in Materials "
    "and press “Regenerate selected”.":
        "Файли, з яких уже зроблено питання, їх зберігають. Щоб переробити файл іншим способом, виберіть його в "
        "«Матеріалах» і натисніть «Переробити вибрані».",
    "Questions by": "Питання складає",
    "Check whether Ollama is running and the model is downloaded":
        "Перевірити, чи запущено Ollama і чи завантажено модель",
    "✓ Tollgate’s own neural network makes the questions: built in, works without Ollama. “Check” tells whether "
    "Ollama is ready, if you want to switch.":
        "✓ Питання складає власна нейромережа Tollgate: вбудована, працює без Ollama. «Перевірити» покаже, чи "
        "готова Ollama, якщо захочете перемкнутися.",
    "Free AI questions (Ollama)": "Безкоштовні питання від ШІ (Ollama)",
    "Ollama runs a small AI model on your own computer: no account, no payment, and your files never leave the "
    "computer. Without it (or with this box off) Tollgate uses its own small neural network: built in, a few "
    "kilobytes, no download. Its questions are simpler: a gap in a sentence of your notes or “Who / What …?”.":
        "Ollama запускає невелику модель ШІ прямо на вашому комп'ютері: без реєстрації, без оплати, і файли "
        "нікуди не надсилаються. Без неї (або коли цю галочку знято) Tollgate використовує власну невелику "
        "нейромережу: вбудовану, на кілька кілобайтів, без завантаження. Її питання простіші: пропуск у реченні "
        "вашого конспекту або «Хто / Що …?».",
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
    "Question difficulty": "Складність питань",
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
