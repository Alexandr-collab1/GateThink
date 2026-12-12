# Testing Tollgate — a quick guide

Thanks for helping! **Tollgate** turns your own study files into short questions. When you open a distracting site like YouTube or Reddit, it first asks you one question about what you are learning. Answer it (a quick test or a typed answer) and the site is yours for a while.

**It is free, needs no account, and your files never leave your computer.**

Testing takes about 15 minutes. You will need:
- a Windows 10/11 or Linux computer (macOS is not supported yet);
- 1–3 files you study from: PDF, PowerPoint (PPTX), Word (DOCX), TXT or MD.

## 1. Install Tollgate

**Windows**
1. Download the zip and unzip it (right-click → *Extract All*).
2. Open the `Tollgate` folder and double-click **Tollgate.exe**.
3. If Windows says *"Windows protected your PC"*, click **More info → Run anyway**. The app is not code-signed yet, which is normal for a test version.

**Linux**
1. Unzip and run `Tollgate/Tollgate`.
2. If it does not start and mentions `xcb`, run `sudo apt install libxcb-cursor0` and try again.

Tollgate keeps running in the system tray (the green square icon) when you close its window. Use *Quit* in the tray menu to stop it.

## 2. Smarter questions with Ollama (recommended, also free)

Tollgate works without this step, but the questions are simpler. For better ones, turn on the free AI that runs on your own computer:

1. Install **Ollama** from [ollama.com](https://ollama.com/download). It is a normal installer and needs no account.
2. In Tollgate open **Settings** and click **Download model**. Tollgate picks the model for your RAM: about 3.1 GB (12 GB of RAM or more) or 1.8 GB (8 GB). The progress appears under the button.
3. When you see "✓ Local AI is ready", you are done.

You need 2–3.5 GB of free disk space and at least 8 GB of RAM (with 4 GB Tollgate makes questions without the AI). It works without a graphics card, just more slowly: on a Ryzen 3 laptop one set of notes takes a few minutes to become questions. On battery a laptop makes no new AI questions; the files wait for the charger (Settings → Laptop changes this).

## 3. Add your study files

1. Open **Materials → Open folder**. This opens your study folder (`Study` in your home folder).
2. Make a folder for each subject and put your files inside, e.g. `Study/Biology/lecture-4.pdf`.
3. Wait 1–3 minutes. In **Materials** the file should show *ready* and the number of questions.

## 4. Try it

- Click **Ask me now** for an instant question, or just open YouTube in your browser.
- **Tests:** click an option or press A–D.
- **Typed answers:** type a word or a short phrase and press Enter. Small typos count.
- **Difficulty** (●○○ / ●●○ / ●●● above the question) is part of the question itself: an easy one asks a fact with the words of your notes, a medium one asks it in other words, a hard one connects two facts. Switch it on the **Home** screen (Adaptive / Easy only / Medium only / Hard only) or in the tray menu. In Adaptive mode 3 correct answers in a row bring harder questions and 2 mistakes bring easier ones.
- **XP counts both ways:** a correct answer earns XP (more for harder questions); a wrong answer, *I don't know* and a skip cost XP. Your level adds free minutes after every correct answer, and a skip needs enough XP to pay for it.
- **Don't want questions from some file?** Untick it in **Materials** (or select several and press *Turn off selected*). Nothing is deleted; tick it again to get its questions back.
- In a hurry? **Skip** costs a few XP, as long as you have them.
- **Home** shows your level and its bonus, your streak and how well you know each subject.

## 5. Tell us what you think

Please send your answers to **[YOUR CONTACT — email, Telegram or form link]**, with screenshots if you can:
1. Were the questions about the important parts of your material? Was any question wrong or confusing?
2. Was a typed answer marked wrong when it was actually right?
3. Did the questions come too often, too rarely, or just right?
4. Anything that broke, looked strange or annoyed you?
5. Would you keep using it? What would make you pay for it?

## Privacy

Tollgate sends nothing anywhere. Your files, questions, answers and progress stay on your computer, and Ollama runs locally too. You only need the internet once, to download the app and the model.

## Removing the app

Delete the `Tollgate` folder. To also delete your progress, remove `%APPDATA%\tollgate` (Windows) or `~/.local/share/tollgate` (Linux). Remove the model with `ollama rm qwen3.5:4b` (or `qwen3.5:2b-q4_K_M`) or by uninstalling Ollama.

## Known limitations

- Linux with Wayland: the app cannot see which site is open. Use **Ask me now** instead.
- Scanned PDFs (pictures of pages, no selectable text) cannot be read yet.
