"""System tray icon with quick actions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from . import icons

if TYPE_CHECKING:
    from ..app import Controller


class Tray(QSystemTrayIcon):
    def __init__(self, controller: "Controller"):
        super().__init__(icons.app_icon())
        self.c = controller
        self.setToolTip("Tollgate")
        menu = QMenu()
        self.open_action = QAction("Open Tollgate", menu)
        self.open_action.triggered.connect(controller.show_dashboard)
        self.ask_action = QAction("Ask me now", menu)
        self.ask_action.triggered.connect(controller.ask_now)
        self.pause_action = QAction("Pause for 1 hour", menu)
        self.pause_action.triggered.connect(controller.toggle_pause)
        quit_action = QAction("Quit", menu)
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

    def set_paused(self, paused: bool) -> None:
        self.pause_action.setText("Resume tolls" if paused else "Pause for 1 hour")

    def notify(self, title: str, message: str) -> None:
        if self.supportsMessages():
            self.showMessage(title, message, icons.app_icon(), 5000)
