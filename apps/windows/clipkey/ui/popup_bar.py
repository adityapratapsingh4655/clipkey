from pathlib import Path
from typing import List

from PySide6.QtCore import QMimeData, Qt, QUrl, Signal
from PySide6.QtGui import QCursor, QDrag, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from clipkey.keyboard_hook import get_caret_or_window_anchor
from clipkey.local_vault import CachedClip


class DraggableClipCard(QFrame):
    clicked = Signal(object)

    def __init__(self, clip: CachedClip, index: int) -> None:
        super().__init__()
        self.clip = clip
        self._press_pos = None
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(134, 128)
        self.setStyleSheet(
            """
            DraggableClipCard {
                background: #1b1f2e;
                border: 1px solid #31384f;
                border-radius: 12px;
            }
            DraggableClipCard:hover {
                border-color: #8b5cf6;
                background: #252b40;
            }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 7, 7, 7)
        layout.setSpacing(4)

        thumb = QLabel()
        thumb.setAlignment(Qt.AlignCenter)
        thumb.setFixedHeight(68)
        thumb.setStyleSheet("background: #0d1018; border-radius: 8px; color: #cbd5e1; font-size: 11px;")
        if clip.local_thumb_path and Path(clip.local_thumb_path).exists():
            pix = QPixmap(clip.local_thumb_path).scaled(118, 66, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            thumb.setPixmap(pix)
        elif clip.media_type in ("image", "gif") and clip.local_media_path and Path(clip.local_media_path).exists():
            pix = QPixmap(clip.local_media_path).scaled(118, 66, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            thumb.setPixmap(pix)
        elif clip.media_type == "text":
            thumb.setText((clip.text_content or clip.title)[:34])
            thumb.setWordWrap(True)
        else:
            thumb.setText(clip.media_type.upper())

        if clip.media_type == "video" and clip.duration_ms:
            secs = round(clip.duration_ms / 1000.0, 1)
            audio = " 🔊" if clip.has_audio else ""
            badge = f"VIDEO {secs}s{audio}"
        else:
            badge = clip.media_type.upper()

        meta = QLabel(f"[{index + 1}] {badge}")
        meta.setStyleSheet("font-size: 10px; color: #a78bfa; font-weight: 700; border: none;")
        title = QLabel(clip.title[:18])
        title.setStyleSheet("font-size: 11px; color: #f3f4f6; font-weight: 600; border: none;")

        layout.addWidget(thumb)
        layout.addWidget(meta)
        layout.addWidget(title)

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

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._press_pos is not None:
            self.clicked.emit(self.clip)
        self._press_pos = None
        super().mouseReleaseEvent(event)


class SuggestionPopupBar(QWidget):
    clip_selected = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setStyleSheet(
            "background: #0d1018; border: 1px solid #7c3aed; border-radius: 14px;"
        )

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 8, 10, 10)
        outer.setSpacing(6)

        top = QHBoxLayout()
        self.header_lbl = QLabel("ClipKey Suggestions")
        self.header_lbl.setStyleSheet("font-size: 11px; color: #c4b5fd; font-weight: 600; border: none;")
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(22, 22)
        close_btn.setStyleSheet("background: #1f2433; color: #cbd5e1; border-radius: 11px; border: none;")
        close_btn.clicked.connect(self.hide)
        top.addWidget(self.header_lbl)
        top.addStretch()
        top.addWidget(close_btn)
        outer.addLayout(top)

        self.cards_row = QHBoxLayout()
        self.cards_row.setSpacing(8)
        outer.addLayout(self.cards_row)

    def show_matches(self, query: str, clips: List[CachedClip]) -> None:
        while self.cards_row.count():
            item = self.cards_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not clips:
            self.hide()
            return

        label_txt = f'Matches for "{query}" — click to paste or drag into chat' if query else "Quick Meme Picker — click to paste or drag"
        self.header_lbl.setText(label_txt)
        for idx, clip in enumerate(clips[:5]):
            card = DraggableClipCard(clip, idx)
            card.clicked.connect(self._on_pick)
            self.cards_row.addWidget(card)

        self.adjustSize()
        anchor = get_caret_or_window_anchor()
        if anchor is not None:
            ax, ay = anchor
            self.move(max(12, ax), max(12, ay))
        else:
            pos = QCursor.pos()
            self.move(max(12, pos.x() - 40), max(12, pos.y() + 24))
        self.show()

    def _on_pick(self, clip: CachedClip) -> None:
        self.hide()
        self.clip_selected.emit(clip)
