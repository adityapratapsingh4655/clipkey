from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from clipkey.auth_store import clear_session, load_settings, save_settings
from clipkey.clipboard_sender import send_clip_to_active_window
from clipkey.keyboard_hook import GlobalKeyboardListener
from clipkey.local_vault import CachedClip, LocalVault
from clipkey.supabase_client import SupabaseClient
from clipkey.ui.popup_bar import SuggestionPopupBar
from clipkey.ui.security_panel import SecurityPanel
from clipkey.ui.trimmer_dialog import AddMediaDialog


class MainWindow(QMainWindow):
    def __init__(self, client: SupabaseClient, vault: LocalVault) -> None:
        super().__init__()
        self.client = client
        self.vault = vault
        self.settings = load_settings()

        username = client.session.username if client.session else "User"
        self.setWindowTitle(f"ClipKey — @{username}")
        self.setMinimumSize(860, 620)
        self.setStyleSheet(
            """
            QMainWindow { background: #0f1117; color: #f3f4f6; font-family: 'Segoe UI'; }
            QLineEdit, QComboBox { background: #1a1d27; border: 1px solid #2e3446; border-radius: 8px; padding: 8px; color: #fff; }
            QListWidget { background: #141720; border: 1px solid #252a38; border-radius: 10px; color: #e5e7eb; }
            QPushButton { background: #7c3aed; color: #fff; border: none; border-radius: 8px; padding: 8px 14px; font-weight: 600; }
            QPushButton:hover { background: #6d28d9; }
            QGroupBox { border: 1px solid #252a38; border-radius: 10px; margin-top: 10px; padding: 12px; color: #c4b5fd; font-weight: 600; }
            QTabWidget::pane { border: 1px solid #252a38; border-radius: 10px; background: #141720; padding: 10px; }
            QTabBar::tab { background: #1a1d27; color: #9ca3af; padding: 8px 18px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
            QTabBar::tab:selected { background: #7c3aed; color: #fff; }
            """
        )

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_vault_tab(), "Meme Vault & Keyboard")
        self.security_panel = SecurityPanel(self.client)
        self.security_panel.signed_out.connect(self._handle_signed_out)
        self.tabs.addTab(self.security_panel, "Account & Security")
        self.setCentralWidget(self.tabs)

        # Popup + global keyboard hook
        self.popup = SuggestionPopupBar()
        self.popup.clip_selected.connect(self._on_clip_picked)

        self.listener = GlobalKeyboardListener(
            trigger_mode=self.settings.get("trigger_mode", "auto"),
            trigger_prefix=self.settings.get("trigger_prefix", ";"),
        )
        self.listener.query_changed.connect(self._on_typed_query)
        self.listener.dismiss_requested.connect(self.popup.hide)
        self.listener.set_config(
            self.settings.get("listener_enabled", True),
            self.settings.get("trigger_mode", "auto"),
            self.settings.get("trigger_prefix", ";"),
        )
        self.listener.start()

        self._setup_tray()

        # Sync on startup & every 60s
        QTimer.singleShot(250, self.sync_now)
        self._sync_timer = QTimer(self)
        self._sync_timer.timeout.connect(self.sync_now)
        self._sync_timer.start(60_000)

    def _build_vault_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        top_bar = QHBoxLayout()
        add_btn = QPushButton("+ Add Meme / Trim <=10s Clip")
        add_btn.clicked.connect(self._open_add_dialog)
        sync_btn = QPushButton("Sync Cloud")
        sync_btn.setStyleSheet("background: #252a38;")
        sync_btn.clicked.connect(self.sync_now)
        del_btn = QPushButton("Delete Selected")
        del_btn.setStyleSheet("background: #7f1d1d;")
        del_btn.clicked.connect(self._delete_selected)

        top_bar.addWidget(add_btn)
        top_bar.addWidget(sync_btn)
        top_bar.addWidget(del_btn)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        # Keyboard settings row
        kb_row = QHBoxLayout()
        self.kb_enabled_chk = QCheckBox("Global Keyboard Suggestions ON")
        self.kb_enabled_chk.setChecked(self.settings.get("listener_enabled", True))
        self.kb_enabled_chk.toggled.connect(self._update_kb_settings)

        self.mode_combo = QComboBox()
        self.mode_combo.addItem("Auto-match typed keywords", "auto")
        self.mode_combo.addItem("Prefix trigger (;keyword)", "prefix")
        idx = 0 if self.settings.get("trigger_mode", "auto") == "auto" else 1
        self.mode_combo.setCurrentIndex(idx)
        self.mode_combo.currentIndexChanged.connect(self._update_kb_settings)

        kb_row.addWidget(self.kb_enabled_chk)
        kb_row.addWidget(self.mode_combo)
        kb_row.addStretch()
        layout.addLayout(kb_row)

        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Filter vault by keyword or title...")
        self.search_box.textChanged.connect(self._refresh_list)
        layout.addWidget(self.search_box)

        self.vault_list = QListWidget()
        self.vault_list.itemDoubleClicked.connect(self._test_send_item)
        layout.addWidget(self.vault_list, 1)

        self.status_lbl = QLabel("Ready — type any saved keyword in WhatsApp, Instagram, Discord, etc.")
        self.status_lbl.setStyleSheet("color: #9ca3af;")
        layout.addWidget(self.status_lbl)
        return w

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        pix = QPixmap(32, 32)
        pix.fill(Qt.magenta)
        self.tray.setIcon(QIcon(pix))
        menu = QMenu()
        show_act = QAction("Open ClipKey Studio", self)
        show_act.triggered.connect(self.showNormal)
        quit_act = QAction("Quit ClipKey", self)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(show_act)
        menu.addAction(quit_act)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.showNormal() if reason == QSystemTrayIcon.DoubleClick else None)
        self.tray.show()

    def _update_kb_settings(self) -> None:
        self.settings["listener_enabled"] = self.kb_enabled_chk.isChecked()
        self.settings["trigger_mode"] = self.mode_combo.currentData()
        save_settings(self.settings)
        self.listener.set_config(
            self.settings["listener_enabled"],
            self.settings["trigger_mode"],
            self.settings.get("trigger_prefix", ";"),
        )

    def sync_now(self) -> None:
        try:
            clips = self.client.sync_clips_to_local()
            self.vault.replace_all(clips)
            self._refresh_list()
            self.security_panel.refresh()
            self.status_lbl.setText(f"Synced {len(clips)} clips to local cache.")
        except Exception as exc:
            self.status_lbl.setText(f"Offline/Sync warning: {exc}")
            self._refresh_list()

    def _refresh_list(self) -> None:
        q = self.search_box.text().strip()
        clips = self.vault.search_keyword(q, limit=50) if q else self.vault.list_all()
        self.vault_list.clear()
        for c in clips:
            kws = ", ".join(c.keywords)
            dur = f" ({c.duration_ms/1000:.1f}s{' 🔊' if c.has_audio else ''})" if c.duration_ms else ""
            item = QListWidgetItem(f"[{c.media_type.upper()}{dur}] {c.title}  —  keywords: {kws}")
            item.setData(Qt.UserRole, c)
            self.vault_list.addItem(item)

    def _open_add_dialog(self) -> None:
        dlg = AddMediaDialog(self.client, self)
        if dlg.exec():
            self.sync_now()

    def _delete_selected(self) -> None:
        item = self.vault_list.currentItem()
        if not item:
            return
        clip: CachedClip = item.data(Qt.UserRole)
        if QMessageBox.question(self, "Delete Clip", f"Delete '{clip.title}' permanently?") == QMessageBox.Yes:
            self.client.delete_clip(clip.id, clip.storage_path, clip.thumbnail_path)
            self.sync_now()

    def _test_send_item(self, item: QListWidgetItem) -> None:
        clip: CachedClip = item.data(Qt.UserRole)
        send_clip_to_active_window(
            media_type=clip.media_type,
            text_content=clip.text_content or "",
            local_media_path=clip.local_media_path or "",
            auto_paste=False,
        )
        self.status_lbl.setText(f"Copied '{clip.title}' to clipboard — press Ctrl+V in your chatbox!")

    def _on_typed_query(self, query: str) -> None:
        if len(query.strip()) < 2:
            self.popup.hide()
            return
        matches = self.vault.search_keyword(query, limit=5)
        self.popup.show_matches(query, matches)

    def _on_clip_picked(self, clip: CachedClip) -> None:
        self.listener.tracker.reset()
        send_clip_to_active_window(
            media_type=clip.media_type,
            text_content=clip.text_content or "",
            local_media_path=clip.local_media_path or "",
            auto_paste=self.settings.get("auto_paste", True),
        )

    def _handle_signed_out(self) -> None:
        clear_session()
        self.vault.clear()
        self.listener.stop()
        self.close()
        QApplication.quit()

    def closeEvent(self, event) -> None:
        if self.tray.isVisible():
            self.hide()
            self.tray.showMessage("ClipKey", "Running in background — type any keyword to summon memes!")
            event.ignore()
        else:
            self.listener.stop()
            event.accept()

    def _quit_app(self) -> None:
        self.listener.stop()
        self.tray.hide()
        QApplication.quit()
