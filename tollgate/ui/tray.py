"""System tray icon with quick actions."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..i18n import tr
from . import icons

if TYPE_CHECKING:
    from ..app import Controller


class Tray(QSystemTrayIcon):
    def __init__(self, controller: "Controller"):
        super().__init__(icons.app_icon())
        self.c = controller
        self.setToolTip("Tollgate")
        menu = QMenu()
        self.open_action = QAction(tr("Open Tollgate"), menu)
        self.open_action.triggered.connect(controller.show_dashboard)
        self.ask_action = QAction(tr("Ask me now"), menu)
        self.ask_action.triggered.connect(controller.ask_now)
        self.pause_action = QAction(tr("Pause for 1 hour"), menu)
        self.pause_action.triggered.connect(controller.toggle_pause)
        self.quit_action = quit_action = QAction(tr("Quit"), menu)
        quit_action.triggered.connect(controller.quit)
        for action in (self.open_action, self.ask_action, self.pause_action):
            menu.addAction(action)
        menu.addSeparator()
        menu.addAction(quit_action)
        self.setContextMenu(menu)
        self._menu = menu
        self.activated.connect(self._activated)

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.c.show_dashboard()

    def retranslate(self) -> None:
        self.open_action.setText(tr("Open Tollgate"))
        self.ask_action.setText(tr("Ask me now"))
        self.quit_action.setText(tr("Quit"))
        self.set_paused(self.c.settings.paused_until > time.time())

    def set_paused(self, paused: bool) -> None:
        self.pause_action.setText(tr("Resume tolls") if paused else tr("Pause for 1 hour"))

    def notify(self, title: str, message: str) -> None:
        if self.supportsMessages():
            self.showMessage(title, message, icons.app_icon(), 5000)
