import json
import math
import os
import sys
from pathlib import Path

from mutagen import File, MutagenError
from mutagen.id3 import ID3
from PySide6.QtCore import QElapsedTimer, QEvent, QSettings, QSize, QThread, QTimer, Qt, QUrl
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QSizePolicy, QSplitter, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

from artwork import RibbonBackdrop, WaveMark
from jobs import DownloadJob, ProcessJob
from library_match import AUDIO_EXTENSIONS, VIDEO_SUFFIX, find_duplicate
from music_source import Track, display_time, parse_search, search_command


USER_ROLE = Qt.ItemDataRole.UserRole
PLAIN_TEXT = Qt.TextFormat.PlainText
ICON_PATH = Path(__file__).resolve().parent / 'assets' / 'musicdesk.ico'
APP_TITLE = "SODO"

STYLE = """
QMainWindow, QWidget#root { background: qlineargradient(x1:0,y1:0,x2:1,y2:1,
    stop:0 #182364, stop:0.48 #28216a, stop:1 #702576); }
QWidget { color: #f6f2e8; font-family: 'Segoe UI'; font-size: 14px; }
QLabel#heading { font-size: 31px; font-weight: 700; color: #fff5ff; }
QLabel#playHint { font-size: 18px; font-weight: 600; color: white; }
QLabel[secondary="true"] { color: #d8ceed; }
QMessageBox { background: #292452; }
QWidget#panel { background: #242050; border: 1px solid #5b4787; border-radius: 15px; }
QLineEdit, QListWidget { background: #211d49; border: 1px solid #625491;
    border-radius: 8px; padding: 8px; selection-background-color: #524299; }
QListWidget::item { border-bottom: 1px solid #3d355e; }
QPushButton { border: 1px solid #65528e; border-radius: 8px; background: #423067;
    padding: 8px 13px; }
QPushButton:hover { background: #543b83; }
QPushButton[primary="true"] { background: #ff86b6; border-color: #ff86b6;
    color: #32102f; font-weight: 600; }
QPushButton:disabled { color: #c2b3d3; background: #393153; border-color: #55456f; }
QPushButton:focus, QLineEdit:focus, QListWidget:focus { border: 1px solid #ff9dc4; }
QTabWidget::pane { background: #292452; border: 1px solid #5c4889; border-radius: 12px; }
QTabBar::tab { background: #2a245c; padding: 8px 16px; color: #dfd9fa; }
QTabBar::tab:selected { background: #483388; color: white; border-bottom: 3px solid #ff79b5; }
QProgressBar { border: 1px solid #65528e; text-align: center; border-radius: 6px; }
QProgressBar::chunk { background: #894dbd; border-radius: 5px; }
"""


def label(text="", *, secondary=False, wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(PLAIN_TEXT)
    widget.setWordWrap(wrap)
    widget.setProperty("secondary", secondary)
    return widget


def button(text, action, *, primary=False):
    widget = QPushButton(text)
    widget.setProperty("primary", primary)
    widget.clicked.connect(action)
    return widget


def embedded_cover(path):
    try:
        audio = File(path)
        if audio is None:
            return b""
        pictures = getattr(audio, "pictures", ())
        if isinstance(audio.tags, ID3):
            pictures = audio.tags.getall("APIC")
        if pictures:
            front = next((picture for picture in pictures if picture.type == 3), pictures[0])
            return front.data
        if audio.tags:
            covers = audio.tags.get("covr")
            if covers:
                return covers[0]
    except (OSError, MutagenError, ValueError):
        pass
    return b""


class TrackRow(QWidget):
    def __init__(self, title, details="", cover=None):
        super().__init__()
        self.layout_row = QHBoxLayout(self)
        self.layout_row.setContentsMargins(8, 6, 8, 6)
        self.cover = QLabel()
        if cover is not None:
            self.cover.setFixedSize(cover.size())
            self.cover.setPixmap(cover)
            self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.layout_row.addWidget(self.cover)
        else:
            self.cover.hide()
        name = label(title)
        name.setToolTip(title)
        name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        info = QVBoxLayout()
        info.setSpacing(2)
        info.addWidget(name)
        if details:
            subtitle = label(details, secondary=True)
            subtitle.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            info.addWidget(subtitle)
        self.layout_row.addLayout(info, 1)

    def attach_to(self, view, item):
        view.addItem(item)
        view.setItemWidget(item, self)
        self.ensurePolished()
        for action in self.findChildren(QPushButton):
            action.ensurePolished()
            action.setMinimumHeight(action.sizeHint().height())
        self.layout_row.invalidate()
        size = self.sizeHint().expandedTo(self.minimumSizeHint())
        size.setHeight(max(64, size.height() + 2))
        item.setSizeHint(size)

    def set_cover(self, image):
        self.cover.setPixmap(image.scaled(self.cover.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation))


class DuplicateLookup(QThread):
    def __init__(self, track: Track, paths: list[Path], parent):
        super().__init__(parent)
        self.track = track
        self.paths = paths
        self.match = None

    def run(self):
        self.match = find_duplicate(self.track, self.paths, self.isInterruptionRequested)


class MusicWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings()
        self.online_track = None
        self.search = ProcessJob(self)
        self.download = DownloadJob(self)
        self.duplicate_lookup = None
        self.library_paths = {}
        self.library_rows = {}
        self.media = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.local_item = None
        self.media.setAudioOutput(self.audio)
        self.thumbnail_network = QNetworkAccessManager(self)
        self.result_items = {}
        self.setWindowTitle(APP_TITLE)
        self.motion_elapsed = QElapsedTimer()
        self.motion_elapsed.start()
        self.motion_timer = QTimer(self, interval=40)
        self.motion_timer.timeout.connect(self.animate_artwork)
        self.resize(1150, 720)
        self.setMinimumSize(860, 610)

        root = QWidget(objectName="root")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(12)
        heading = label(APP_TITLE)
        heading.setObjectName("heading")
        header = QHBoxLayout()
        self.brand_mark = WaveMark()
        self.brand_mark.setFixedSize(43, 43)
        icon = QIcon(str(ICON_PATH))
        if icon.isNull():
            icon = QIcon(self.brand_mark.grab())
        self.setWindowIcon(icon)
        header.addWidget(self.brand_mark)
        header.addSpacing(6)
        header.addWidget(heading)
        header.addStretch()
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self.build_search(), "بحث YouTube")
        self.tabs.addTab(self.build_library(), "مكتبتي")
        splitter = QSplitter()
        splitter.addWidget(self.tabs)
        splitter.addWidget(self.build_online_player())
        splitter.setSizes([500, 610])
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter, 1)
        self.setCentralWidget(root)
        self.media.playbackStateChanged.connect(self.local_state_changed)
        self.media.errorOccurred.connect(
            lambda _error, message: self.show_local_error(f"تعذّر التشغيل. {message}")
        )

        self.search.succeeded.connect(self.show_results)
        self.search.failed.connect(lambda message: self.finish_search(f"تعذّر البحث. {message}"))
        self.download.progress.connect(self.progress.setValue)
        self.download.status.connect(self.download_status.setText)
        self.download.completed.connect(self.download_finished)
        self.download.failed.connect(self.download_failed)
        for path in self.settings.value("library/files", [], type=list):
            self.add_library_file(path)

    def build_search(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        search_row = QHBoxLayout()
        self.query = QLineEdit(placeholderText="اسم أغنية أو فنان")
        self.query.setAccessibleName("اسم أغنية أو فنان")
        self.query.returnPressed.connect(self.run_search)
        self.search_button = button("بحث", self.run_search, primary=True)
        search_row.addWidget(self.query, 1)
        search_row.addWidget(self.search_button)
        self.cancel_button = button("إلغاء التنزيل", self.download.cancel)
        self.cancel_button.hide()
        search_row.addWidget(self.cancel_button)
        layout.addLayout(search_row)
        self.search_status = label("ابحث بالعربي أو الإنجليزي.", secondary=True, wrap=True)
        layout.addWidget(self.search_status)
        self.results = QListWidget()
        self.results.setAccessibleName("نتائج البحث")
        self.results.setIconSize(QSize(104, 58))
        placeholder = QPixmap(self.results.iconSize())
        placeholder.fill(QColor("#303639"))
        self.thumbnail_placeholder = placeholder
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.itemActivated.connect(lambda item: self.play_online(item.data(USER_ROLE)))
        layout.addWidget(self.results, 1)
        self.progress = QProgressBar()
        self.progress.hide()
        self.download_status = label(secondary=True, wrap=True)
        layout.addWidget(self.progress)
        layout.addWidget(self.download_status)
        return page

    def build_library(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        imports = QHBoxLayout()
        imports.addWidget(button("استيراد ملفات صوتية", self.import_files))
        imports.addWidget(button("استيراد مجلد", self.import_folder))
        imports.addStretch()
        layout.addLayout(imports)
        layout.addWidget(label("اختَر ملفًا من المكتبة للتشغيل بدون إنترنت.", secondary=True))
        self.library = QListWidget()
        self.library.setAccessibleName("ملفات المكتبة")
        self.library.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.library.itemActivated.connect(self.play_local)
        layout.addWidget(self.library, 1)
        self.library_error = label(secondary=True, wrap=True)
        self.library_error.hide()
        layout.addWidget(self.library_error)
        return page

    def build_online_player(self):
        panel = QWidget(objectName="panel")
        layout = QVBoxLayout(panel)
        self.online_title = label("مشغّل YouTube", wrap=True)
        layout.addWidget(self.online_title)
        self.online_pages = QStackedWidget()
        self.wave_backdrop = RibbonBackdrop()
        self.online_pages.addWidget(self.wave_backdrop)
        self.web = QWebEngineView()
        self.web.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.web.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        self.online_pages.addWidget(self.web)
        layout.addWidget(self.online_pages, 1)
        return panel

    def run_search(self):
        query = self.query.text().strip()
        if not query or self.search.busy:
            return
        self.result_items.clear()
        self.results.clear()
        self.search_status.setText("جاري البحث…")
        self.search_button.setEnabled(False)
        self.search.start(search_command(query), timeout=45_000)

    def finish_search(self, message):
        self.search_status.setText(message)
        self.search_button.setEnabled(True)

    def show_results(self, output):
        try:
            tracks = parse_search(output)
        except (UnicodeError, json.JSONDecodeError):
            self.finish_search("تعذّر قراءة نتائج البحث. جرّب مرة ثانية.")
            return
        for track in tracks:
            duration = display_time(track.duration) if track.duration is not None else ""
            details = "  •  ".join(part for part in (track.artist, duration) if part)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.AccessibleTextRole, track.title)
            item.setData(USER_ROLE, track)
            row = TrackRow(track.title, details, self.thumbnail_placeholder)
            row.layout_row.addWidget(button("تشغيل", lambda checked=False, track=track: self.play_online(track), primary=True))
            row.download_button = button("تنزيل MP3", lambda checked=False, track=track: self.start_download(track))
            row.layout_row.addWidget(row.download_button)
            self.result_items[track.video_id] = item
            row.attach_to(self.results, item)
            self.load_thumbnail(track, track.thumbnail or track.fallback_thumbnail)
        if tracks:
            self.results.setCurrentRow(0)
        self.update_actions()
        self.finish_search(f"النتائج المعروضة: {len(tracks)}" if tracks else "ما لقينا نتائج لهذا البحث.")

    def load_thumbnail(self, track: Track, url: str):
        self.request_cover(url, lambda image: self.thumbnail_finished(track, url, image))

    def request_cover(self, url, on_finished):
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(8000)
        reply = self.thumbnail_network.get(request)

        def finished():
            image = QPixmap()
            if reply.error() == QNetworkReply.NetworkError.NoError:
                image.loadFromData(reply.readAll())
            reply.deleteLater()
            on_finished(image)

        reply.finished.connect(finished)

    def thumbnail_finished(self, track: Track, url: str, image: QPixmap):
        item = self.result_items.get(track.video_id)
        if item is None or item.data(USER_ROLE) != track:
            return
        if not image.isNull():
            self.results.itemWidget(item).set_cover(image)
        elif url != track.fallback_thumbnail:
            self.load_thumbnail(track, track.fallback_thumbnail)

    def update_actions(self):
        available = not self.download.busy and self.duplicate_lookup is None
        for item in self.result_items.values():
            self.results.itemWidget(item).download_button.setEnabled(available)

    def play_online(self, track: Track):
        self.media.pause()
        self.online_track = track
        self.online_title.setText(track.title)
        self.online_pages.setCurrentWidget(self.web)
        self.web.load(QUrl(track.url))

    def stop_online(self):
        self.online_track = None
        self.web.setUrl(QUrl("about:blank"))
        self.online_pages.setCurrentIndex(0)
        self.online_title.setText("مشغّل YouTube")

    def start_download(self, track: Track):
        if self.download.busy or self.duplicate_lookup is not None:
            return
        if not self.library_paths:
            self.choose_download_folder(track)
            return
        self.duplicate_lookup = DuplicateLookup(track, list(self.library_paths.values()), self)
        self.duplicate_lookup.finished.connect(self.finish_duplicate_check)
        self.download_status.setText("جاري فحص مكتبتي بحثًا عن نسخة موجودة…")
        self.update_actions()
        self.duplicate_lookup.start()

    def finish_duplicate_check(self):
        lookup = self.duplicate_lookup
        track = lookup.track
        self.download_status.clear()
        proceed = True
        if lookup.match:
            dialog = QMessageBox(QMessageBox.Icon.Warning, "أغنية موجودة في مكتبتي", "", parent=self)
            dialog.setTextFormat(PLAIN_TEXT)
            saved_id = VIDEO_SUFFIX.search(lookup.match.stem)
            if saved_id and saved_id[1] == track.video_id:
                dialog.setText("الأغنية هاي موجودة عندك في «مكتبتي».")
            else:
                dialog.setText("لقيت أغنية في «مكتبتي» ممكن تكون نفس الأغنية.")
            dialog.setInformativeText(str(lookup.match))
            continue_button = dialog.addButton("متابعة", QMessageBox.ButtonRole.AcceptRole)
            cancel_button = dialog.addButton("إلغاء التنزيل", QMessageBox.ButtonRole.RejectRole)
            dialog.setDefaultButton(cancel_button)
            dialog.setEscapeButton(cancel_button)
            dialog.exec()
            proceed = dialog.clickedButton() == continue_button
        self.duplicate_lookup = None
        lookup.deleteLater()
        self.update_actions()
        if proceed:
            self.choose_download_folder(track)

    def choose_download_folder(self, track: Track):
        default = self.settings.value("downloads/folder", str(Path.home() / "Downloads"), type=str)
        folder = QFileDialog.getExistingDirectory(self, "وين بدّك تحفظ ملف MP3؟", default)
        if not folder:
            return
        self.settings.setValue("downloads/folder", folder)
        self.progress.setValue(0)
        self.progress.show()
        self.cancel_button.show()
        self.download.start(track, Path(folder))
        self.update_actions()

    def download_finished(self, path):
        self.add_library_file(path, refresh_cover=True)
        self.save_library()
        self.progress.hide()
        self.cancel_button.hide()
        self.update_actions()

    def download_failed(self, message):
        self.download_status.setText(message)
        self.progress.hide()
        self.cancel_button.hide()
        self.update_actions()

    def import_files(self):
        formats = " ".join(f"*{extension}" for extension in AUDIO_EXTENSIONS)
        files, _ = QFileDialog.getOpenFileNames(
            self, "استيراد ملفات صوتية", str(Path.home()),
            f"Audio ({formats})",
        )
        for path in files:
            self.add_library_file(path)
        if files:
            self.save_library()

    def import_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "اختَر مجلد أغانيك", str(Path.home()))
        if not folder:
            return
        for path in Path(folder).rglob("*"):
            if path.suffix.lower() in AUDIO_EXTENSIONS and path.is_file():
                self.add_library_file(str(path))
        self.save_library()

    def add_library_file(self, path, *, refresh_cover=False):
        normalized = os.path.normcase(os.path.normpath(path))
        if normalized in self.library_paths:
            if refresh_cover:
                self.load_library_cover(Path(path), self.library_rows[normalized])
            return
        self.library_paths[normalized] = Path(path)
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.AccessibleTextRole, Path(path).stem)
        item.setToolTip(path)
        item.setData(USER_ROLE, path)
        placeholder = QPixmap(72, 48)
        placeholder.fill(QColor("#3d355e"))
        row = TrackRow(Path(path).stem, cover=placeholder)
        self.library_rows[normalized] = row
        row.play_button = button("تشغيل", lambda: self.toggle_local(item))
        row.stop_button = button("إيقاف", self.media.stop)
        row.stop_button.setEnabled(False)
        row.layout_row.addWidget(row.play_button)
        row.layout_row.addWidget(row.stop_button)
        row.attach_to(self.library, item)
        self.load_library_cover(Path(path), row)

    def load_library_cover(self, path, row):
        image = QPixmap()
        if image.loadFromData(embedded_cover(path)):
            row.set_cover(image)
            return
        match = VIDEO_SUFFIX.search(path.stem)
        if match:
            url = f"https://i.ytimg.com/vi/{match[1]}/hqdefault.jpg"
            self.request_cover(url, lambda image: row.set_cover(image) if not image.isNull() else None)

    def save_library(self):
        self.settings.setValue("library/files", [str(path) for path in self.library_paths.values()])

    def play_local(self, item):
        if item is None:
            return
        path = Path(item.data(USER_ROLE))
        if not path.is_file():
            self.show_local_error("الملف مش موجود. تأكّد من مكانه أو وصّل الفلاشة.")
            return
        if self.online_track:
            self.stop_online()
        self.library_error.hide()
        self.media.stop()
        self.local_item = item
        self.media.setSource(QUrl.fromLocalFile(str(path)))
        self.media.play()

    def toggle_local(self, item):
        if self.local_item != item or not self.media.source().toLocalFile():
            self.play_local(item)
        elif self.media.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.media.pause()
        else:
            if self.online_track:
                self.stop_online()
            self.media.play()

    def local_state_changed(self, state):
        if self.local_item is not None:
            row = self.library.itemWidget(self.local_item)
            row.play_button.setText("إيقاف مؤقت" if state == QMediaPlayer.PlaybackState.PlayingState else "تشغيل")
            row.stop_button.setEnabled(state != QMediaPlayer.PlaybackState.StoppedState)

    def show_local_error(self, message):
        self.library_error.setText(message)
        self.library_error.show()

    def animate_artwork(self):
        phase = math.tau * (self.motion_elapsed.elapsed() % 7200) / 7200
        for artwork in (self.wave_backdrop, self.brand_mark):
            if artwork.isVisible():
                artwork.phase = phase
                artwork.update()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.isMinimized():
            self.motion_timer.start()

    def hideEvent(self, event):
        self.motion_timer.stop()
        super().hideEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and self.isVisible():
            if self.isMinimized():
                self.motion_timer.stop()
            else:
                self.motion_timer.start()

    def closeEvent(self, event):
        if self.duplicate_lookup is not None:
            self.duplicate_lookup.finished.disconnect(self.finish_duplicate_check)
            self.duplicate_lookup.requestInterruption()
            self.duplicate_lookup.wait()
        self.media.setSource(QUrl())
        if self.online_track:
            self.stop_online()
        self.search.cancel()
        self.download.cancel()
        for job in (self.search, self.download.fetch, self.download.convert):
            if job.busy:
                job.process.waitForFinished(1500)
        self.settings.sync()
        super().closeEvent(event)


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName("MusicDesk")
    app.setApplicationName("MusicDesk")
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    app.setStyleSheet(STYLE)
    window = MusicWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
