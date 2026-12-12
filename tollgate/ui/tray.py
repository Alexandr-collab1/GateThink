"""System tray icon with quick actions."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from ..difficulty import MODE_NAMES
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
        self.difficulty_menu = menu.addMenu(tr("Question difficulty"))
        group = QActionGroup(menu)
        group.setExclusive(True)
        self.difficulty_actions: dict[str, QAction] = {}
        for mode, name in MODE_NAMES.items():
            action = QAction(tr(name), menu, checkable=True)
            action.triggered.connect(lambda _=False, mode=mode: controller.set_difficulty(mode))
            group.addAction(action)
            self.difficulty_menu.addAction(action)
            self.difficulty_actions[mode] = action
        self.set_difficulty(controller.settings.difficulty)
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
        self.difficulty_menu.setTitle(tr("Question difficulty"))
        for mode, action in self.difficulty_actions.items():
            action.setText(tr(MODE_NAMES[mode]))
        self.set_paused(self.c.settings.paused_until > time.time())

    def set_paused(self, paused: bool) -> None:
        self.pause_action.setText(tr("Resume tolls") if paused else tr("Pause for 1 hour"))

    def set_difficulty(self, mode: str) -> None:
        if mode in self.difficulty_actions:
            self.difficulty_actions[mode].setChecked(True)

    def notify(self, title: str, message: str) -> None:
        if self.supportsMessages():
            self.showMessage(title, message, icons.app_icon(), 5000)
