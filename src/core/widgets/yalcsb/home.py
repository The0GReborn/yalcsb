import logging
import os
import shutil
import subprocess
from collections.abc import Callable

from PyQt6.QtCore import QFileInfo, QSize, Qt
from PyQt6.QtGui import QIcon, QMouseEvent, QPixmap
from PyQt6.QtWidgets import QFileIconProvider, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from core.utils.shell_utils import shell_open
from core.utils.utilities import PopupWidget
from core.validation.widgets.yalcsb.home import HomeConfig, MenuItemConfig
from core.widgets.base import BaseWidget
from core.widgets.services.power_menu.power_commands import PowerOperations


class HomeWidget(BaseWidget):
    validation_schema = HomeConfig

    def __init__(self, config: HomeConfig):
        super().__init__(class_name="home-widget")
        self.config = config
        self.power_operations = PowerOperations()
        self._init_container()
        self.build_widget_label(self.config.label, None)

        self.register_callback("toggle_menu", self._toggle_menu)
        self.callback_left = self.config.callbacks.on_left
        self.callback_middle = self.config.callbacks.on_middle
        self.callback_right = self.config.callbacks.on_right

    def create_menu_action(self, menu_item: MenuItemConfig) -> Callable[[], object]:
        action_keys = [key for key in ("command", "uri", "path") if getattr(menu_item, key, None)]
        if len(action_keys) > 1:
            return lambda: logging.error("Home menu item must define only one of: 'path', 'uri', or 'command'.")
        if len(action_keys) == 0:
            return lambda: logging.error("Home menu item missing 'path', 'uri', or 'command'.")

        if menu_item.command:
            command = menu_item.command
            if not command:
                return lambda: logging.error("Home menu item missing 'command'.")

            args = menu_item.args
            shell = menu_item.shell
            show_window = menu_item.show_window or False
            if args is not None:
                cmd = [command, *args]
                if shell is None:
                    shell = False
            else:
                cmd = command
                if shell is None:
                    shell = True

            creation_flags = subprocess.CREATE_NEW_CONSOLE if show_window else subprocess.CREATE_NO_WINDOW
            return lambda: subprocess.Popen(cmd, shell=shell, creationflags=creation_flags)

        if menu_item.uri:
            uri = menu_item.uri
            if not uri:
                return lambda: logging.error("Home menu item missing 'uri'.")
            return lambda: os.startfile(uri)

        if menu_item.path:
            path = menu_item.path
            if not path:
                return lambda: logging.error("Home menu item missing 'path'.")
            path = os.path.expanduser(path)
            return lambda: (
                os.startfile(path)
                if os.path.exists(path)
                else logging.error("The system cannot find the file specified: '%s'", path)
            )

        return lambda: logging.error("Home menu item missing 'path', 'uri', or 'command'.")

    def _icon_for_path(self, path: str) -> QIcon | None:
        """Load custom images or retrieve Windows shell icons for files and folders."""
        path = os.path.expandvars(os.path.expanduser(path.strip().strip('"')))

        if not os.path.exists(path):
            return None

        # Load custom image icons directly
        image_extensions = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".ico", ".svg"}

        if os.path.isfile(path) and os.path.splitext(path)[1].lower() in image_extensions:
            icon = QIcon(path)
            return icon if not icon.isNull() else None

        # Retrieve native Windows icons (folders, EXEs, shortcuts, etc.)
        icon = QFileIconProvider().icon(QFileInfo(path))

        if not icon.isNull():
            return icon

        return None

    def _resolve_menu_icon(self, menu_item: MenuItemConfig) -> QIcon | None:
        """Prefer an optional custom icon; otherwise use the launch target's Windows icon."""
        if menu_item.icon:
            custom_icon = self._icon_for_path(menu_item.icon)
            if custom_icon is not None:
                return custom_icon

        target = None
        if menu_item.path:
            target = os.path.expandvars(os.path.expanduser(menu_item.path.strip().strip('"')))
        elif menu_item.command:
            first = menu_item.command.strip()
            if first.startswith('"') and first.count('"') >= 2:
                first = first.split('"')[1]
            else:
                first = first.split(" ")[0]
            target = shutil.which(first) or (first if os.path.exists(first) else None)

        return self._icon_for_path(target) if target else None

    def _create_menu(self):
        self._menu = PopupWidget(
            self,
            self.config.blur,
            self.config.round_corners,
            self.config.round_corners_type,
            self.config.border_color,
        )
        self._menu.setProperty("class", "home-menu")

        # Create main vertical layout for the popup
        main_layout = QVBoxLayout(self._menu)
        main_layout.setSpacing(0)
        main_layout.setContentsMargins(0, 0, 0, 0)

        if self.config.system_menu:
            # System menu items
            self._add_menu_item(
                main_layout,
                self.config.menu_labels.about,
                lambda: shell_open("winver"),
            )

            self._menu.add_separator(main_layout)

            self._add_menu_item(main_layout, self.config.menu_labels.system, lambda: os.startfile("ms-settings:"))

            self._add_menu_item(
                main_layout,
                self.config.menu_labels.task_manager,
                lambda: shell_open("taskmgr"),
            )

            self._menu.add_separator(main_layout)

        # Custom menu items
        if isinstance(self.config.menu_list, list):
            for menu_item in self.config.menu_list:
                if menu_item.separator:
                    self._menu.add_separator(main_layout)
                    continue
                if menu_item.title:
                    self._add_menu_item(
                        main_layout,
                        menu_item.title,
                        self.create_menu_action(menu_item),
                        self._resolve_menu_icon(menu_item) if self.config.icons else None,
                    )
        if self.config.menu_list is not None and len(self.config.menu_list) > 0 and self.config.power_menu:
            self._menu.add_separator(main_layout)

        if self.config.power_menu:
            self._add_menu_item(
                main_layout,
                self.config.menu_labels.hibernate,
                lambda: self.power_operations.hibernate(),
            )
            self._add_menu_item(main_layout, self.config.menu_labels.sleep, lambda: self.power_operations.sleep())
            self._add_menu_item(main_layout, self.config.menu_labels.restart, lambda: self.power_operations.restart())
            self._add_menu_item(main_layout, self.config.menu_labels.shutdown, lambda: self.power_operations.shutdown())

            self._menu.add_separator(main_layout)

            self._add_menu_item(main_layout, self.config.menu_labels.lock, lambda: self.power_operations.lock())
            self._add_menu_item(main_layout, self.config.menu_labels.logout, lambda: self.power_operations.signout())

        self._menu.adjustSize()
        self._menu.setPosition(
            alignment=self.config.alignment,
            direction=self.config.direction,
            offset_left=self.config.offset_left,
            offset_top=self.config.offset_top,
        )
        self._menu.show()

    def _add_menu_item(
        self, layout: QVBoxLayout, text: str, triggered_func: Callable[[], object], icon: QIcon | None = None
    ) -> QWidget:
        # Create widget container
        item = QWidget()
        item_layout = QHBoxLayout(item)
        item_layout.setContentsMargins(0, 0, 0, 0)

        # Optional icon column (kept as a blank spacer when an item has no icon, so text stays aligned)
        if self.config.icons:
            size = self.config.icon_size
            icon_label = QLabel()
            icon_label.setProperty("class", "menu-icon")
            icon_label.setFixedSize(size + 16, size)
            icon_label.setContentsMargins(16, 0, 0, 0)
            icon_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            if icon is not None:
                pixmap: QPixmap = icon.pixmap(QSize(size, size))
                icon_label.setPixmap(
                    pixmap.scaled(
                        size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                    )
                )
            item_layout.addWidget(icon_label)
            item_layout.setSpacing(0)

        # Create label
        label = QLabel(text)
        label.setProperty("class", "menu-item")
        label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

        # Add label to layout
        item_layout.addWidget(label)

        # Add click event
        def mouse_press_handler(a0: QMouseEvent | None) -> None:
            if a0 is not None and a0.button() == Qt.MouseButton.LeftButton:
                self._menu.hide()
                triggered_func()

        item.mousePressEvent = mouse_press_handler
        layout.addWidget(item)

        return item

    def _toggle_menu(self):
        self._create_menu()
