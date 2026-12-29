from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import QMimeData, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDrag, QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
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


class SyncWorker(QThread):
    finished_ok = Signal(list)
    failed = Signal(str)

    def __init__(self, client: SupabaseClient) -> None:
        super().__init__()
        self.client = client

    def run(self) -> None:
        try:
            clips = self.client.sync_clips_to_local()
            self.finished_ok.emit(clips)
        except Exception as exc:
            self.failed.emit(str(exc))


class VaultMemeCard(QFrame):
    copy_requested = Signal(object)
    delete_requested = Signal(object)

    def __init__(self, clip: CachedClip) -> None:
        super().__init__()
        self.clip = clip
        self._press_pos = None
        self.setFixedSize(220, 224)
        self.setStyleSheet(
            """
            VaultMemeCard {
                background: #161925;
                border: 1px solid #282e42;
                border-radius: 14px;
            }
            VaultMemeCard:hover {
                border-color: #7c3aed;
                background: #1c2030;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(6)

        thumb = QLabel()
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setFixedHeight(106)
        thumb.setStyleSheet("background: #0c0e15; border-radius: 10px; color: #cbd5e1; font-size: 12px; padding: 6px;")
        if clip.local_thumb_path and Path(clip.local_thumb_path).exists():
            pix = QPixmap(clip.local_thumb_path).scaled(196, 102, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            thumb.setPixmap(pix)
        elif clip.media_type in ("image", "gif") and clip.local_media_path and Path(clip.local_media_path).exists():
            pix = QPixmap(clip.local_media_path).scaled(196, 102, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            thumb.setPixmap(pix)
        elif clip.media_type == "text":
            thumb.setText((clip.text_content or clip.title)[:60])
            thumb.setWordWrap(True)
        else:
            thumb.setText(f"{clip.media_type.upper()} READY")

        badge_txt = clip.media_type.upper()
        if clip.media_type == "video" and clip.duration_ms:
            badge_txt = f"VIDEO • {clip.duration_ms / 1000:.1f}s{' 🔊' if clip.has_audio else ''}"

        badge = QLabel(badge_txt)
        badge.setStyleSheet("font-size: 10px; font-weight: 700; color: #a78bfa; border: none;")

        title = QLabel(clip.title[:26])
        title.setStyleSheet("font-size: 13px; font-weight: 700; color: #f9fafb; border: none;")

        kws = ", ".join(f"#{k}" for k in clip.keywords[:4]) or "no keywords"
        kw_lbl = QLabel(kws)
        kw_lbl.setStyleSheet("font-size: 11px; color: #9ca3af; border: none;")

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        copy_btn = QPushButton("Copy / Drag")
        copy_btn.setStyleSheet("background: #7c3aed; color: #fff; border-radius: 7px; padding: 5px 8px; font-size: 11px;")
        copy_btn.clicked.connect(lambda: self.copy_requested.emit(self.clip))

        del_btn = QPushButton("🗑")
        del_btn.setFixedWidth(32)
        del_btn.setStyleSheet("background: #3b1d24; color: #fca5a5; border-radius: 7px; padding: 5px; font-size: 11px;")
        del_btn.clicked.connect(lambda: self.delete_requested.emit(self.clip))

        btn_row.addWidget(copy_btn, 1)
        btn_row.addWidget(del_btn)

        layout.addWidget(thumb)
        layout.addWidget(badge)
        layout.addWidget(title)
        layout.addWidget(kw_lbl)
        layout.addLayout(btn_row)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (
            event.buttons() & Qt.LeftButton
            and self._press_pos is not None
            and (event.position().toPoint() - self._press_pos).manhattanLength() > 12
            and self.clip.local_media_path
            and Path(self.clip.local_media_path).exists()
        ):
            drag = QDrag(self)
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(self.clip.local_media_path)])
            drag.setMimeData(mime)
            drag.exec(Qt.CopyAction)
            self._press_pos = None
            return
        super().mouseMoveEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, client: SupabaseClient, vault: LocalVault) -> None:
        super().__init__()
        self.client = client
        self.vault = vault
        self.settings = load_settings()
        self._sync_worker: Optional[SyncWorker] = None

        username = client.session.username if client.session else "User"
        self.setWindowTitle(f"ClipKey — @{username}")
        self.setMinimumSize(980, 680)
        self.setStyleSheet(
            """
            QMainWindow { background: #0b0d14; color: #f3f4f6; font-family: 'Segoe UI'; }
            QLineEdit, QComboBox { background: #161925; border: 1px solid #2b3145; border-radius: 10px; padding: 9px 12px; color: #fff; font-size: 13px; }
            QLineEdit:focus { border-color: #8b5cf6; }
            QPushButton { background: #7c3aed; color: #fff; border: none; border-radius: 10px; padding: 9px 16px; font-weight: 600; font-size: 13px; }
            QPushButton:hover { background: #6d28d9; }
            QGroupBox { border: 1px solid #252a38; border-radius: 12px; margin-top: 10px; padding: 14px; color: #c4b5fd; font-weight: 600; }
            QTabWidget::pane { border: 1px solid #222738; border-radius: 12px; background: #10131d; padding: 12px; }
            QTabBar::tab { background: #161925; color: #9ca3af; padding: 10px 20px; border-top-left-radius: 10px; border-top-right-radius: 10px; margin-right: 4px; font-weight: 600; }
            QTabBar::tab:selected { background: #7c3aed; color: #fff; }
            QScrollArea { border: none; background: transparent; }
            """
        )

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_vault_tab(), "Meme Vault & Live Typewriter")
        self.security_panel = SecurityPanel(self.client)
        self.security_panel.signed_out.connect(self._handle_signed_out)
        self.tabs.addTab(self.security_panel, "Account & Security")
        self.setCentralWidget(self.tabs)

        self.popup = SuggestionPopupBar()
        self.popup.clip_selected.connect(self._on_clip_picked)

        self.listener = GlobalKeyboardListener(
            trigger_mode=self.settings.get("trigger_mode", "auto"),
            trigger_prefix=self.settings.get("trigger_prefix", ";"),
        )
        self.listener.query_changed.connect(self._on_typed_query)
        self.listener.dismiss_requested.connect(self.popup.hide)
        self.listener.summon_requested.connect(self._summon_picker)
        self.listener.set_config(
            self.settings.get("listener_enabled", True),
            self.settings.get("trigger_mode", "auto"),
            self.settings.get("trigger_prefix", ";"),
        )
        self.listener.start()

        self._setup_tray()
        self._refresh_grid()

        QTimer.singleShot(150, self.sync_now)
        self._sync_timer = QTimer(self)
        self._sync_timer.timeout.connect(self.sync_now)
        self._sync_timer.start(60_000)

    def _build_vault_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setSpacing(12)

        # Header & actions
        top_bar = QHBoxLayout()
        add_btn = QPushButton("+ Add Meme / Trim <=10s Video")
        add_btn.clicked.connect(self._open_add_dialog)
        sync_btn = QPushButton("↻ Sync Cloud")
        sync_btn.setStyleSheet("background: #23283a;")
        sync_btn.clicked.connect(self.sync_now)
        summon_btn = QPushButton("⚡ Quick Picker (Ctrl+Shift+M)")
        summon_btn.setStyleSheet("background: #1f2937;")
        summon_btn.clicked.connect(self._summon_picker)

        top_bar.addWidget(add_btn)
        top_bar.addWidget(sync_btn)
        top_bar.addWidget(summon_btn)
        top_bar.addStretch()
        layout.addLayout(top_bar)

        # Keyboard settings & live tester
        kb_row = QHBoxLayout()
        self.kb_enabled_chk = QCheckBox("Global Typewriter Hook ACTIVE (WhatsApp, Instagram, Discord, etc.)")
        self.kb_enabled_chk.setChecked(self.settings.get("listener_enabled", True))
        self.kb_enabled_chk.setStyleSheet("color: #34d399; font-weight: 600;")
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

        search_row = QHBoxLayout()
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("🔍 Search stored memes by keyword or title...")
        self.search_box.textChanged.connect(self._refresh_grid)

        self.test_box = QLineEdit()
        self.test_box.setPlaceholderText("⌨ Test typing a keyword here to preview popup...")
        search_row.addWidget(self.search_box, 2)
        search_row.addWidget(self.test_box, 1)
        layout.addLayout(search_row)

        # Visual Meme Card Grid
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.grid_host = QWidget()
        self.grid_layout = QGridLayout(self.grid_host)
        self.grid_layout.setSpacing(12)
        self.grid_layout.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.scroll.setWidget(self.grid_host)
        layout.addWidget(self.scroll, 1)

        self.status_lbl = QLabel("Connecting to Supabase vault...")
        self.status_lbl.setStyleSheet("color: #9ca3af; font-size: 12px;")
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
        pick_act = QAction("Show Meme Picker (Ctrl+Shift+M)", self)
        pick_act.triggered.connect(self._summon_picker)
        quit_act = QAction("Quit ClipKey", self)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(show_act)
        menu.addAction(pick_act)
        menu.addAction(quit_act)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.showNormal() if reason == QSystemTrayIcon.DoubleClick else None)
        self.tray.show()

    def _update_kb_settings(self) -> None:
        enabled = self.kb_enabled_chk.isChecked()
        self.settings["listener_enabled"] = enabled
        self.settings["trigger_mode"] = self.mode_combo.currentData()
        save_settings(self.settings)
        self.kb_enabled_chk.setStyleSheet(f"color: {'#34d399' if enabled else '#f87171'}; font-weight: 600;")
        self.listener.set_config(
            enabled,
            self.settings["trigger_mode"],
            self.settings.get("trigger_prefix", ";"),
        )

    def sync_now(self) -> None:
        if self._sync_worker and self._sync_worker.isRunning():
            return
        self.status_lbl.setText("Syncing memes from Supabase...")
        self._sync_worker = SyncWorker(self.client)
        self._sync_worker.finished_ok.connect(self._on_sync_ok)
        self._sync_worker.failed.connect(self._on_sync_fail)
        self._sync_worker.start()

    def _on_sync_ok(self, clips: List[CachedClip]) -> None:
        self.vault.replace_all(clips)
        self._refresh_grid()
        self.security_panel.refresh()
        self.status_lbl.setText(f"Synced {len(clips)} stored memes — type any keyword in WhatsApp, Instagram, or Discord!")

    def _on_sync_fail(self, err: str) -> None:
        self._refresh_grid()
        self.status_lbl.setText(f"Sync error: {err}")

    def _refresh_grid(self) -> None:
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        q = self.search_box.text().strip()
        clips = self.vault.search_keyword(q, limit=60) if q else self.vault.list_all()

        if not clips:
            empty = QLabel("No memes stored yet. Click '+ Add Meme / Trim <=10s Video' to upload your first meme!")
            empty.setStyleSheet("color: #9ca3af; font-size: 14px; padding: 32px;")
            self.grid_layout.addWidget(empty, 0, 0)
            return

        cols = 4
        for idx, clip in enumerate(clips):
            card = VaultMemeCard(clip)
            card.copy_requested.connect(self._copy_clip_manual)
            card.delete_requested.connect(self._delete_clip)
            self.grid_layout.addWidget(card, idx // cols, idx % cols)

    def _open_add_dialog(self) -> None:
        dlg = AddMediaDialog(self.client, self)
        if dlg.exec():
            self.sync_now()

    def _delete_clip(self, clip: CachedClip) -> None:
        if QMessageBox.question(self, "Delete Meme", f"Delete '{clip.title}' permanently?") == QMessageBox.Yes:
            try:
                self.client.delete_clip(clip.id, clip.storage_path, clip.thumbnail_path)
                self.sync_now()
            except Exception as exc:
                QMessageBox.warning(self, "Delete Failed", str(exc))

    def _copy_clip_manual(self, clip: CachedClip) -> None:
        send_clip_to_active_window(
            media_type=clip.media_type,
            text_content=clip.text_content or "",
            local_media_path=clip.local_media_path or "",
            auto_paste=False,
        )
        self.status_lbl.setText(f"Copied '{clip.title}' to clipboard — press Ctrl+V in WhatsApp/Telegram, or drag the card into Instagram Web!")

    def _summon_picker(self) -> None:
        clips = self.vault.list_all()[:5]
        self.popup.show_matches("", clips)

    def _on_typed_query(self, query: str) -> None:
        clean = query.strip()
        if len(clean) < 1:
            self.popup.hide()
            return
        matches = self.vault.search_keyword(clean, limit=5)
        self.popup.show_matches(clean, matches)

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
            self.tray.showMessage("ClipKey", "Running in background — type any keyword or press Ctrl+Shift+M!")
            event.ignore()
        else:
            self.listener.stop()
            event.accept()

    def _quit_app(self) -> None:
        self.listener.stop()
        self.tray.hide()
        QApplication.quit()
