# Сервер Tollgate (необов'язково, платний варіант на майбутнє)

> **Для безкоштовного тесту сервер не потрібен.** Питання робить локальний ШІ (Ollama) на комп'ютері тестера або вбудований генератор. Цей сервер знадобиться пізніше, якщо захочете дати тестерам Claude, а це коштує грошей.

Сервер потрібен, щоб тестери без власного ключа Claude отримували справжні питання. Ваш ключ API лежить **тільки на сервері**, а тестер отримує код доступу на кшталт `TG-7K2F-Q9MX` з лімітами.

```
Програма тестера ──(код + текст файлу)──> ваш сервер ──(ваш ключ)──> Claude API
```

Сервер зберігає лише лічильники для кожного коду. Тексти файлів і відповіді тестерів на диск не записуються.

---

## 0. Ключ Claude API

1. Зареєструйтесь у [Anthropic Console](https://console.anthropic.com), поповніть баланс і створіть API-ключ.
2. **Поставте місячний ліміт витрат у Console**, щоб тест точно не вийшов за бюджет.
3. Орієнтир: одна лекція на ~30 сторінок коштує ~$0.5–1 на `claude-opus-5-5`. Модель можна змінити змінною `TOLLGATE_MODEL`.

## 1. Запуск у себе (перевірка)

```bash
cd /home/skorpy/Site/New
.venv/bin/pip install -r server/requirements.txt
export ANTHROPIC_API_KEY="sk-ant-..."          # ваш ключ
.venv/bin/python -m uvicorn server.app:app --host 0.0.0.0 --port 8000
```

Перевірка: відкрийте http://localhost:8000/health, має бути `{"ok": true, ...}`.

## 2. Коди доступу

```bash
# новий код на 14 днів: 30 частин файлів (~6000 символів кожна) і 300 перевірок відповідей словами
.venv/bin/python -m server.manage create --note "Олена, біологія" --files 30 --checks 300 --days 14

.venv/bin/python -m server.manage list                          # хто скільки використав
.venv/bin/python -m server.manage add TG-XXXX-XXXX --files 20   # додати ліміт
.venv/bin/python -m server.manage disable TG-XXXX-XXXX          # вимкнути код
```

Одна «частина файлу» — це ~6000 символів, приблизно 2–3 сторінки. Лекція на 30 сторінок витратить ~10–13 частин. Якщо запит до Claude не вдався, частина повертається тестеру.

## 3. Як зробити сервер доступним з інтернету

### Варіант А — швидко, для 1–3 тестерів (ваш ПК має бути увімкнений)
Cloudflare Quick Tunnel дає тимчасову https-адресу без реєстрації:

```bash
# встановіть cloudflared: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/
cloudflared tunnel --url http://localhost:8000
# покаже адресу на кшталт https://random-words.trycloudflare.com
```

**Мінус:** після перезапуску адреса зміниться, і тестерам доведеться вписати нову в Settings → Tollgate server.

### Варіант Б — постійно (рекомендую для 5+ тестерів)
Підійде найдешевший VPS (Linux, 1 ГБ RAM) і домен або піддомен.

```bash
# на сервері, у скопійованій папці проєкту:
docker build -f server/Dockerfile -t tollgate-server .
docker run -d --name tollgate --restart unless-stopped -p 127.0.0.1:8000:8000 \
  -e ANTHROPIC_API_KEY="sk-ant-..." -v tollgate-data:/data tollgate-server

# HTTPS через Caddy (сертифікат отримується автоматично):
caddy reverse-proxy --from tollgate.ваш-домен.com --to localhost:8000

# коди на сервері:
docker exec tollgate python -m server.manage create --note "Андрій" --days 14
```

Без Docker теж працює: `pip install -r server/requirements.txt` і запуск `uvicorn` як у кроці 1, а для автозапуску — systemd-сервіс.

## 4. Вшити адресу сервера в програму і зібрати її

1. Відкрийте `tollgate/config.py` і впишіть адресу:
   ```python
   DEFAULT_SERVER_URL = "https://tollgate.ваш-домен.com"
   ```
   Тоді тестеру треба буде ввести тільки код.
2. Зберіть програму:
   - **Linux:** `.venv/bin/python packaging/build.py` → `dist/Tollgate-0.1.0-linux.zip`
   - **Windows:** зібрати можна лише на Windows. Найпростіше покласти проєкт на GitHub і запустити Actions → **Build Tollgate** → *Run workflow*. Готові zip для Windows і Linux з'являться в розділі *Artifacts*. Або на ПК з Windows: `python packaging\build.py`.
3. Викладіть zip туди, звідки його зручно завантажити (Google Drive, GitHub Releases) і дайте посилання тестеру разом з кодом та [TESTERS.md](TESTERS.md).

## Безпека — коротко

- **Ніколи не вписуйте ключ API в програму:** його можна витягти з файлів.
- Кожен код має ліміти, термін дії та обмеження 30 запитів на хвилину. Розмір тексту за один запит обмежено.
- Якщо щось пішло не так, вимкніть код (`disable`) або зупиніть сервер. Ключ можна відкликати в Console.
