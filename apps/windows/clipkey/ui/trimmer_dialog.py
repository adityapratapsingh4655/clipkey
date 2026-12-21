import tempfile
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QUrl
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSlider,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from clipkey.config import MAX_CLIP_DURATION_SEC
from clipkey.media_processor import (
    download_url_for_trimming,
    inspect_media_url,
    make_image_thumbnail,
    probe_media,
    trim_video_to_mp4,
    validate_trim_window,
)
from clipkey.supabase_client import SupabaseClient


class AddMediaDialog(QDialog):
    def __init__(self, client: SupabaseClient, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.client = client
        self.setWindowTitle("Add Meme / Clip (Max 10s Video w/ Audio)")
        self.setMinimumSize(640, 620)
        self._tmp_dir = Path(tempfile.mkdtemp(prefix="clipkey_trim_"))
        self._video_source_path: Optional[Path] = None
        self._source_platform = "upload"
        self._source_url: Optional[str] = None
        self._total_duration_sec = 0.0
        self._image_source_path: Optional[Path] = None

        self.setStyleSheet(
            """
            QDialog { background: #0f1117; color: #f3f4f6; font-family: 'Segoe UI'; }
            QLineEdit, QTextEdit, QDoubleSpinBox { background: #1a1d27; border: 1px solid #2e3446; border-radius: 8px; padding: 7px; color: #fff; }
            QPushButton { background: #7c3aed; color: #fff; border: none; border-radius: 8px; padding: 8px 14px; font-weight: 600; }
            QPushButton:hover { background: #6d28d9; }
            QTabWidget::pane { border: 1px solid #252a38; border-radius: 10px; background: #141720; padding: 10px; }
            QTabBar::tab { background: #1a1d27; color: #9ca3af; padding: 8px 14px; border-top-left-radius: 8px; border-top-right-radius: 8px; }
            QTabBar::tab:selected { background: #7c3aed; color: #fff; }
            """
        )

        root = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_video_tab(), "Video / Reel / YouTube (<=10s)")
        self.tabs.addTab(self._build_image_tab(), "Image / GIF")
        self.tabs.addTab(self._build_text_tab(), "Text Meme")
        root.addWidget(self.tabs)

    def _build_video_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        src_row = QHBoxLayout()
        pick_btn = QPushButton("Choose Local Video")
        pick_btn.clicked.connect(self._pick_local_video)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Or paste YouTube / Instagram Reel URL...")
        fetch_btn = QPushButton("Fetch URL")
        fetch_btn.clicked.connect(self._fetch_url_video)
        src_row.addWidget(pick_btn)
        src_row.addWidget(self.url_input, 1)
        src_row.addWidget(fetch_btn)
        layout.addLayout(src_row)

        self.video_widget = QVideoWidget()
        self.video_widget.setMinimumHeight(210)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.9)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoOutput(self.video_widget)
        layout.addWidget(self.video_widget)

        play_row = QHBoxLayout()
        self.play_btn = QPushButton("Play Preview")
        self.play_btn.clicked.connect(self._toggle_play)
        self.vid_info_lbl = QLabel("No video loaded")
        self.vid_info_lbl.setStyleSheet("color: #9ca3af;")
        play_row.addWidget(self.play_btn)
        play_row.addWidget(self.vid_info_lbl, 1)
        layout.addLayout(play_row)

        trim_row = QHBoxLayout()
        self.start_spin = QDoubleSpinBox()
        self.start_spin.setDecimals(1)
        self.start_spin.setSingleStep(0.5)
        self.start_spin.setSuffix(" s")
        self.start_spin.valueChanged.connect(self._enforce_10s_from_start)

        self.end_spin = QDoubleSpinBox()
        self.end_spin.setDecimals(1)
        self.end_spin.setSingleStep(0.5)
        self.end_spin.setSuffix(" s")
        self.end_spin.valueChanged.connect(self._enforce_10s_from_end)

        self.span_lbl = QLabel("Selected: 0.0s / 10.0s max")
        self.span_lbl.setStyleSheet("color: #a78bfa; font-weight: 600;")

        trim_row.addWidget(QLabel("Start:"))
        trim_row.addWidget(self.start_spin)
        trim_row.addWidget(QLabel("End:"))
        trim_row.addWidget(self.end_spin)
        trim_row.addWidget(self.span_lbl, 1)
        layout.addLayout(trim_row)

        form = QFormLayout()
        self.vid_title = QLineEdit()
        self.vid_title.setPlaceholderText("e.g., Confused Cat")
        self.vid_keywords = QLineEdit()
        self.vid_keywords.setPlaceholderText("Comma-separated trigger keywords: bruh, waitwhat, cat")
        form.addRow("Title *", self.vid_title)
        form.addRow("Keywords *", self.vid_keywords)
        layout.addLayout(form)

        save_btn = QPushButton("Trim (<=10s w/ Audio) & Save to Vault")
        save_btn.clicked.connect(self._save_video)
        layout.addWidget(save_btn)
        return w

    def _build_image_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        pick_btn = QPushButton("Choose Image / GIF (PNG, JPG, GIF, WebP)")
        pick_btn.clicked.connect(self._pick_image)
        self.img_lbl = QLabel("No image selected")
        self.img_lbl.setStyleSheet("color: #9ca3af;")

        form = QFormLayout()
        self.img_title = QLineEdit()
        self.img_keywords = QLineEdit()
        self.img_keywords.setPlaceholderText("Comma-separated keywords: sus, sideeye")
        form.addRow("Title *", self.img_title)
        form.addRow("Keywords *", self.img_keywords)

        save_btn = QPushButton("Upload Image & Save")
        save_btn.clicked.connect(self._save_image)

        layout.addWidget(pick_btn)
        layout.addWidget(self.img_lbl)
        layout.addLayout(form)
        layout.addStretch()
        layout.addWidget(save_btn)
        return w

    def _build_text_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QFormLayout()
        self.txt_title = QLineEdit()
        self.txt_keywords = QLineEdit()
        self.txt_keywords.setPlaceholderText("Comma-separated keywords: shrug, copypasta")
        self.txt_body = QTextEdit()
        self.txt_body.setPlaceholderText("Enter meme text or copypasta...")
        form.addRow("Title *", self.txt_title)
        form.addRow("Keywords *", self.txt_keywords)
        form.addRow("Text *", self.txt_body)
        save_btn = QPushButton("Save Text Meme")
        save_btn.clicked.connect(self._save_text)
        layout.addLayout(form)
        layout.addWidget(save_btn)
        return w

    def _load_video_into_player(self, path: Path, title_hint: str = "") -> None:
        probe = probe_media(path)
        self._video_source_path = path
        self._total_duration_sec = max(0.5, probe.duration_sec or 10.0)
        self.start_spin.blockSignals(True)
        self.end_spin.blockSignals(True)
        self.start_spin.setRange(0.0, max(0.0, self._total_duration_sec - 0.5))
        self.end_spin.setRange(0.5, self._total_duration_sec)
        self.start_spin.setValue(0.0)
        self.end_spin.setValue(min(MAX_CLIP_DURATION_SEC, self._total_duration_sec))
        self.start_spin.blockSignals(False)
        self.end_spin.blockSignals(False)
        self._update_span_label()

        if title_hint and not self.vid_title.text().strip():
            self.vid_title.setText(title_hint)

        audio_txt = "Audio detected 🔊" if probe.has_audio else "No audio track"
        self.vid_info_lbl.setText(f"{path.name} — {self._total_duration_sec:.1f}s ({audio_txt})")
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.play()

    def _pick_local_video(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Video", "", "Videos (*.mp4 *.mov *.webm *.mkv *.avi)"
        )
        if not file_path:
            return
        self._source_platform = "upload"
        self._source_url = None
        p = Path(file_path)
        self._load_video_into_player(p, p.stem[:40])

    def _fetch_url_video(self) -> None:
        url = self.url_input.text().strip()
        if not url:
            return
        try:
            self.vid_info_lbl.setText("Inspecting URL...")
            info = inspect_media_url(url)
            self._source_platform = info.platform
            self._source_url = info.webpage_url
            self.vid_info_lbl.setText(f"Downloading '{info.title}' for trimming...")
            downloaded = download_url_for_trimming(url, self._tmp_dir)
            self._load_video_into_player(downloaded, info.title[:40])
        except Exception as exc:
            QMessageBox.warning(
                self,
                "URL Import Failed",
                f"Could not extract video from URL (Instagram/YouTube may require login or block scraping):\n{exc}\n\nTip: Download the video file and use 'Choose Local Video'.",
            )

    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlayingState:
            self.player.pause()
        else:
            self.player.setPosition(int(self.start_spin.value() * 1000))
            self.player.play()

    def _enforce_10s_from_start(self) -> None:
        s = self.start_spin.value()
        e = self.end_spin.value()
        if e <= s:
            e = min(self._total_duration_sec, s + 1.0)
        if e - s > MAX_CLIP_DURATION_SEC:
            e = min(self._total_duration_sec, s + MAX_CLIP_DURATION_SEC)
        self.end_spin.blockSignals(True)
        self.end_spin.setValue(e)
        self.end_spin.blockSignals(False)
        self._update_span_label()

    def _enforce_10s_from_end(self) -> None:
        s = self.start_spin.value()
        e = self.end_spin.value()
        if e <= s:
            s = max(0.0, e - 1.0)
        if e - s > MAX_CLIP_DURATION_SEC:
            s = max(0.0, e - MAX_CLIP_DURATION_SEC)
        self.start_spin.blockSignals(True)
        self.start_spin.setValue(s)
        self.start_spin.blockSignals(False)
        self._update_span_label()

    def _update_span_label(self) -> None:
        span = max(0.0, self.end_spin.value() - self.start_spin.value())
        self.span_lbl.setText(f"Selected: {span:.1f}s / {MAX_CLIP_DURATION_SEC:.0f}s max")

    def _save_video(self) -> None:
        if not self._video_source_path or not self._video_source_path.exists():
            QMessageBox.warning(self, "Missing Video", "Please select a video or fetch a URL first.")
            return
        title = self.vid_title.text().strip()
        kws = [k.strip() for k in self.vid_keywords.text().split(",") if k.strip()]
        if not title or not kws:
            QMessageBox.warning(self, "Missing Fields", "Please enter a title and at least one keyword.")
            return
        try:
            start = self.start_spin.value()
            end = self.end_spin.value()
            validate_trim_window(start, end)
            out_mp4 = self._tmp_dir / "trimmed.mp4"
            out_thumb = self._tmp_dir / "thumb.jpg"
            probe = trim_video_to_mp4(self._video_source_path, start, end, out_mp4, out_thumb)
            self.player.stop()
            self.client.create_clip(
                title=title,
                media_type="video",
                keywords=kws,
                media_file=out_mp4,
                thumb_file=out_thumb if out_thumb.exists() else None,
                mime_type="video/mp4",
                duration_ms=int(round((end - start) * 1000)),
                has_audio=probe.has_audio,
                source_platform=self._source_platform,
                source_url=self._source_url,
                trim_start_ms=int(round(start * 1000)),
                trim_end_ms=int(round(end * 1000)),
            )
            self.accept()
        except Exception as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))

    def _pick_image(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Select Image / GIF", "", "Images (*.png *.jpg *.jpeg *.gif *.webp)"
        )
        if not file_path:
            return
        self._image_source_path = Path(file_path)
        self.img_lbl.setText(self._image_source_path.name)
        if not self.img_title.text().strip():
            self.img_title.setText(self._image_source_path.stem[:40])

    def _save_image(self) -> None:
        if not self._image_source_path or not self._image_source_path.exists():
            QMessageBox.warning(self, "Missing Image", "Please choose an image or GIF.")
            return
        title = self.img_title.text().strip()
        kws = [k.strip() for k in self.img_keywords.text().split(",") if k.strip()]
        if not title or not kws:
            QMessageBox.warning(self, "Missing Fields", "Please enter a title and at least one keyword.")
            return
        try:
            ext = self._image_source_path.suffix.lower()
            mtype = "gif" if ext == ".gif" else "image"
            out_thumb = self._tmp_dir / "img_thumb.jpg"
            make_image_thumbnail(self._image_source_path, out_thumb)
            self.client.create_clip(
                title=title,
                media_type=mtype,
                keywords=kws,
                media_file=self._image_source_path,
                thumb_file=out_thumb if out_thumb.exists() else None,
                source_platform="upload",
            )
            self.accept()
        except Exception as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))

    def _save_text(self) -> None:
        title = self.txt_title.text().strip()
        body = self.txt_body.toPlainText().strip()
        kws = [k.strip() for k in self.txt_keywords.text().split(",") if k.strip()]
        if not title or not body or not kws:
            QMessageBox.warning(self, "Missing Fields", "Title, text body, and at least one keyword are required.")
            return
        try:
            self.client.create_clip(
                title=title,
                media_type="text",
                keywords=kws,
                text_content=body,
                mime_type="text/plain",
                source_platform="text",
            )
            self.accept()
        except Exception as exc:
            QMessageBox.critical(self, "Save Failed", str(exc))
