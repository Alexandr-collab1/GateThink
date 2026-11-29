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
2. In Tollgate open **Settings** and click **Download model**. The download is about 2 GB, and its progress appears under the button.
3. When you see "✓ Local AI is ready", you are done.

You need about 2 GB of free disk space, and 8 GB of RAM is recommended. It works without a graphics card, just more slowly.

## 3. Add your study files

1. Open **Materials → Open folder**. This opens your study folder (`Study` in your home folder).
2. Make a folder for each subject and put your files inside, e.g. `Study/Biology/lecture-4.pdf`.
3. Wait 1–3 minutes. In **Materials** the file should show *ready* and the number of questions.

## 4. Try it

- Click **Ask me now** for an instant question, or just open YouTube in your browser.
- **Tests:** click an option or press A–D.
- **Typed answers:** type a word or a short phrase and press Enter. Small typos count.
- In a hurry? **Skip** costs a few XP, but it always works.
- **Home** shows your level, streak and how well you know each subject.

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

Delete the `Tollgate` folder. To also delete your progress, remove `%APPDATA%\tollgate` (Windows) or `~/.local/share/tollgate` (Linux). Remove the model with `ollama rm qwen3.5:2b-q4_K_M` or by uninstalling Ollama.

## Known limitations

- Linux with Wayland: the app cannot see which site is open. Use **Ask me now** instead.
- Scanned PDFs (pictures of pages, no selectable text) cannot be read yet.
