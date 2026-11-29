"""Run with:  python -m tollgate  [--toll-now] [--minimized] [--debug]"""

from __future__ import annotations

import argparse
import logging
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__
from .ui import icons, theme


def main() -> int:
    parser = argparse.ArgumentParser(prog="tollgate", description="One question from your studies before every distraction.")
    parser.add_argument("--toll-now", action="store_true", help="show a question right after start (for testing)")
    parser.add_argument("--minimized", action="store_true", help="start in the tray without opening the window")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    args = parser.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpcore", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    signal.signal(signal.SIGINT, signal.SIG_DFL)   # Ctrl+C in the terminal quits
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(icons.app_icon())
    theme.apply(app)

    from .app import Controller   # imported after QApplication exists

    controller = Controller(app)
    controller.start(show_dashboard=not args.minimized)
    if args.toll_now:
        QTimer.singleShot(600, controller.ask_now)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
