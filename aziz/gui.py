"""Desktop interface (PySide6)."""

from __future__ import annotations

import hashlib
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import (QAbstractTableModel, QModelIndex, QObject, QRect, QSize, Qt, QThread, QTimer, QTime,
                            Signal)
from PySide6.QtGui import QAction, QColor, QFont, QGuiApplication, QIcon, QKeySequence, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
                               QTreeWidget, QTreeWidgetItem,
                               QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSpinBox,
                               QSizePolicy, QSplitter, QStyle, QStyledItemDelegate, QTabWidget, QStyleOptionViewItem, QSystemTrayIcon, QTableView,
                               QTimeEdit, QToolBar, QVBoxLayout, QWidget)

from . import APP_NAME, VERSION
from . import media
from . import torrent as tor
from . import updater
from . import winintegration
from .bridge import Bridge, headers_from_extension
from .engine import Download, Status
from .manager import DownloadManager
from .utils import (CATEGORY_NAMES, category_for, human_size, human_speed, human_time, looks_like_download_url,
                    open_path, reveal_in_folder)


def resource(name: str) -> str:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return str(base / "assets" / name)


ACCENT = "#2563eb"
DARK_QSS = """
* { font-size: 13px; }
QMainWindow, QDialog, QWidget#central { background: #15171c; color: #e6e8ee; }
QDialog { padding: 6px; }
QLabel { color: #e6e8ee; }
QToolBar { background: #1b1e25; border: none; border-bottom: 1px solid #262a33; padding: 6px; spacing: 4px; }
QToolBar QToolButton { color: #e6e8ee; padding: 6px 10px; border-radius: 6px; }
QToolBar::separator { background: #2c313b; width: 1px; margin: 6px 6px; }
QToolBar QToolButton:hover { background: #262a33; }
QToolBar QToolButton:disabled { color: #5d6370; }
QListWidget { background: #1b1e25; border: none; border-right: 1px solid #262a33; color: #c9ccd4; outline: 0; padding-top: 6px; }
QListWidget::item { padding: 7px 14px; border-radius: 6px; margin: 1px 6px; }
QListWidget::item:selected { background: #24324f; color: white; }
QListWidget::item:hover:!selected { background: #22252d; }
QTableView { background: #15171c; alternate-background-color: #181a20; color: #e6e8ee; border: none;
             gridline-color: transparent; selection-background-color: #24324f; selection-color: white; outline: 0; }
QTabWidget::pane { border: 1px solid #262a33; border-radius: 6px; top: -1px; }
QTabBar::tab { background: transparent; color: #8b91a0; padding: 8px 16px; border: none; }
QTabBar::tab:selected { color: #e6e8ee; border-bottom: 2px solid #2563eb; }
QHeaderView::section { background: #1b1e25; color: #8b91a0; border: none; border-bottom: 1px solid #262a33;
                       padding: 6px 8px; font-weight: 600; }
QStatusBar { background: #1b1e25; color: #8b91a0; border-top: 1px solid #262a33; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTimeEdit { background: #0f1115; color: #e6e8ee; border: 1px solid #2c313b;
             border-radius: 6px; padding: 6px 8px; selection-background-color: #2563eb; }
QSpinBox, QDoubleSpinBox, QTimeEdit { padding: 5px 6px; }
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QTimeEdit:focus { border-color: #2563eb; }
QPushButton { background: #262a33; color: #e6e8ee; border: none; border-radius: 6px; padding: 7px 16px; }
QPushButton:hover { background: #2f3440; }
QPushButton:default { background: #2563eb; color: white; }
QPushButton:default:hover { background: #3b74f0; }
QCheckBox { color: #e6e8ee; spacing: 8px; }
QMenu { background: #1f222a; color: #e6e8ee; border: 1px solid #2c313b; padding: 4px; }
QMenu::item { padding: 6px 22px; border-radius: 4px; }
QMenu::item:selected { background: #2563eb; }
QMenu::separator { height: 1px; background: #2c313b; margin: 4px 8px; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #2f3440; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""

STATUS_COLORS = {
    Status.DOWNLOADING: "#60a5fa", Status.CONNECTING: "#a5b4fc", Status.QUEUED: "#c9ccd4",
    Status.PAUSED: "#fbbf24", Status.COMPLETED: "#34d399", Status.ERROR: "#f87171",
}

def make_icon(kind: str, color: str = "#e6e8ee") -> QIcon:
    """Small line icons drawn in code, so they look the same on every system."""
    from PySide6.QtGui import QPainterPath, QPen, QPixmap
    pm = QPixmap(40, 40)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    pen = QPen(QColor(color), 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    if kind == "add":
        p.drawLine(20, 9, 20, 31); p.drawLine(9, 20, 31, 20)
    elif kind in ("play", "playall"):
        p.setBrush(QColor(color))
        xs = (13,) if kind == "play" else (7, 20)
        for x in xs:
            path = QPainterPath(); path.moveTo(x, 10); path.lineTo(x + 15, 20); path.lineTo(x, 30); path.closeSubpath()
            p.drawPath(path)
    elif kind in ("pause", "pauseall"):
        xs = (14, 26) if kind == "pause" else (8, 16, 24, 32)
        for x in xs:
            p.drawLine(x, 11, x, 29)
    elif kind == "delete":
        p.drawLine(9, 12, 31, 12); p.drawLine(16, 12, 17, 8); p.drawLine(17, 8, 23, 8); p.drawLine(23, 8, 24, 12)
        path = QPainterPath(); path.moveTo(12, 12); path.lineTo(14, 32); path.lineTo(26, 32); path.lineTo(28, 12)
        p.drawPath(path)
    elif kind == "folder":
        path = QPainterPath(); path.moveTo(7, 30); path.lineTo(7, 10); path.lineTo(16, 10); path.lineTo(19, 14)
        path.lineTo(33, 14); path.lineTo(33, 30); path.closeSubpath()
        p.drawPath(path)
    elif kind == "magnet":
        path = QPainterPath(); path.moveTo(11, 9); path.lineTo(11, 21)
        path.arcTo(11, 13, 18, 18, 180, 180); path.lineTo(29, 9)
        p.drawPath(path)
        p.drawLine(7, 15, 15, 15); p.drawLine(25, 15, 33, 15)
    elif kind == "settings":
        for y, x in ((12, 26), (20, 14), (28, 22)):
            p.drawLine(8, y, 32, y)
            p.setBrush(QColor("#1b1e25")); p.drawEllipse(x - 4, y - 4, 8, 8); p.setBrush(Qt.NoBrush)
    p.end()
    icon = QIcon(pm)
    dim = QPixmap(pm.size()); dim.fill(Qt.transparent)
    q = QPainter(dim); q.setOpacity(0.3); q.drawPixmap(0, 0, pm); q.end()
    icon.addPixmap(dim, QIcon.Disabled)
    return icon


COLUMNS = ["Name", "Size", "Progress", "Speed", "Time left", "Status", "Added"]
COL_PROGRESS = 2


# ---------------------------------------------------------------- table model
class DownloadModel(QAbstractTableModel):
    def __init__(self, manager: DownloadManager):
        super().__init__()
        self.manager = manager
        self.rows: list[Download] = []
        self.filter = "All"
        self.search = ""

    def _matches(self, d: Download) -> bool:
        f = self.filter
        if self.search and self.search.lower() not in (d.display_name + " " + d.url).lower():
            return False
        if f == "All":
            return True
        if f == "Downloading":
            return d.status in Status.ACTIVE or d.status == Status.QUEUED
        if f == "Unfinished":
            return d.status in Status.UNFINISHED
        if f == "Completed":
            return d.status == Status.COMPLETED
        if f == "Failed":
            return d.status == Status.ERROR
        if f == "Torrents":
            return getattr(d, "kind", "") == "torrent"
        if f == "Videos":
            return getattr(d, "kind", "") == "media"
        if getattr(d, "kind", "") == "media":
            return f == ("Music" if d.quality in ("mp3", "m4a") else "Video")
        return category_for(d.final_path or d.display_name) == f

    def refresh(self) -> bool:
        """Returns True if rows were added/removed (selection must be restored)."""
        new = [d for d in self.manager.list() if self._matches(d)]
        if [d.id for d in new] != [d.id for d in self.rows]:
            self.beginResetModel()
            self.rows = new
            self.endResetModel()
            return True
        if self.rows:
            self.dataChanged.emit(self.index(0, 0), self.index(len(self.rows) - 1, len(COLUMNS) - 1))
        return False

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return COLUMNS[section]
        return None

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        d = self.rows[index.row()]
        c = index.column()
        if role == Qt.DisplayRole:
            if c == 0:
                return d.display_name
            if c == 1:
                if d.status == Status.COMPLETED or not d.size:
                    return human_size(d.size) if d.size else ("" if not d.probed else "Unknown")
                return f"{human_size(d.downloaded)} / {human_size(d.size)}"
            if c == 2:
                return d.progress
            if c == 3:
                if getattr(d, "seeding", False):
                    return "↑ " + (human_speed(d.upload_speed) or "0 B/s")
                return human_speed(d.speed)
            if c == 4:
                return human_time(d.eta) if d.status == Status.DOWNLOADING else ""
            if c == 5:
                detail = getattr(d, "status_detail", "")
                if detail and (d.status in Status.ACTIVE or getattr(d, "seeding", False)):
                    return detail
                if d.status == Status.DOWNLOADING and d.active_connections:
                    return f"Downloading ({d.active_connections} conn.)"
                return d.status
            if c == 6:
                return time.strftime("%d %b %H:%M", time.localtime(d.created))
        if role == Qt.ForegroundRole and c == 5:
            return QColor(STATUS_COLORS.get(d.status, "#e6e8ee"))
        if role == Qt.ToolTipRole:
            if d.status == Status.ERROR and d.error:
                return d.error
            note = getattr(d, "notice", "")
            return f"{note}\n{d.url}" if note else d.url
        if role == Qt.UserRole:
            return d
        if role == Qt.TextAlignmentRole and c in (1, 3, 4):
            return int(Qt.AlignRight | Qt.AlignVCenter)
        return None


class ProgressDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index):
        d: Download = index.data(Qt.UserRole)
        p = index.data(Qt.DisplayRole)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        if option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor("#24324f"))
        r = option.rect.adjusted(8, option.rect.height() // 2 - 4, -62, -(option.rect.height() // 2 - 4))
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#262a33"))
        painter.drawRoundedRect(r, 4, 4)
        color = QColor(STATUS_COLORS.get(d.status, ACCENT))
        if d.status == Status.DOWNLOADING:
            color = QColor(ACCENT)
        if p is not None and p > 0:
            fill = QRect(r.x(), r.y(), max(8, int(r.width() * p)), r.height())
            painter.setBrush(color)
            painter.drawRoundedRect(fill, 4, 4)
        painter.setPen(QColor("#c9ccd4"))
        text = f"{p * 100:.1f}%" if p is not None else ("" if d.status != Status.DOWNLOADING else "…")
        painter.drawText(option.rect.adjusted(0, 0, -6, 0), Qt.AlignRight | Qt.AlignVCenter, text)
        painter.restore()


# ---------------------------------------------------------------- dialogs
def compact(*widgets, width=130):
    for w in widgets:
        w.setFixedWidth(width)


class AddDialog(QDialog):
    def __init__(self, parent, manager: DownloadManager, url: str = "", filename: str = "", note: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Add download")
        self.setMinimumWidth(560)
        self.manager = manager
        lay = QVBoxLayout(self)
        if note:
            n = QLabel(note)
            n.setStyleSheet("color:#8b91a0")
            lay.addWidget(n)
        form = QFormLayout()
        form.setSpacing(10)
        self.url = QLineEdit(url)
        self.url.setPlaceholderText("https://example.com/file.zip")
        self.name = QLineEdit(filename)
        self.name.setPlaceholderText("Automatic (from the server)")
        folder_row = QHBoxLayout()
        self.folder = QLineEdit()
        self.folder.setPlaceholderText("Automatic (sorted into category folders)")
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        browse.clicked.connect(self._browse)
        folder_row.addWidget(self.folder)
        folder_row.addWidget(browse)
        self.conns = QSpinBox()
        self.conns.setRange(1, 32)
        self.conns.setValue(int(manager.settings["connections"]))
        compact(self.conns, width=80)
        self.start_now = QCheckBox("Start now (skip the queue)")
        self.queue_only = QCheckBox("Add paused — I'll start it later")
        self.start_now.toggled.connect(lambda v: v and self.queue_only.setChecked(False))
        self.queue_only.toggled.connect(lambda v: v and self.start_now.setChecked(False))
        self.quality = QComboBox()
        for key, label in media.QUALITIES:
            self.quality.addItem(label, key)
        self.quality.setCurrentIndex(max(0, self.quality.findData(manager.settings.get("video_quality", "1080"))))
        self.playlist = QCheckBox("Download the whole playlist (each video becomes its own download)")
        self.video_hint = QLabel("")
        self.video_hint.setWordWrap(True)
        self.video_hint.setStyleSheet("color:#60a5fa")
        form.addRow("Address", self.url)
        form.addRow("", self.video_hint)
        form.addRow("File name", self.name)
        form.addRow("Save to", folder_row)
        form.addRow("Connections", self.conns)
        form.addRow("Video quality", self.quality)
        form.addRow("", self.playlist)
        self.form = form
        lay.addLayout(form)
        self.url.textChanged.connect(self._update_kind)
        self._update_kind()
        lay.addWidget(self.start_now)
        lay.addWidget(self.queue_only)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Download")
        buttons.button(QDialogButtonBox.Ok).setDefault(True)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save to", self.folder.text() or self.manager.settings["download_dir"])
        if d:
            self.folder.setText(d)

    def _update_kind(self, *a):
        url = self.url.text().strip()
        video = bool(media.POPULAR_SITES.match(url))
        self.video_hint.setText("Video site: Aziz will save the video in the quality you choose." if video else "")
        self.video_hint.setVisible(video)
        for w in (self.name, self.conns):
            self.form.setRowVisible(w, not video)
        self.playlist.setVisible(video and media.is_playlist_url(url))
        self.adjustSize()

    def _accept(self):
        url = self.url.text().strip()
        if not url.lower().startswith(("http://", "https://")):
            QMessageBox.warning(self, APP_NAME, "Please enter an http:// or https:// address.")
            return
        self.accept()

    def values(self) -> dict:
        return {
            "url": self.url.text().strip(), "filename": self.name.text().strip() or None,
            "dest_dir": self.folder.text().strip() or None, "connections": self.conns.value(),
            "start_now": self.start_now.isChecked(), "paused": self.queue_only.isChecked(),
            "quality": self.quality.currentData(), "playlist": self.playlist.isVisible() and self.playlist.isChecked(),
        }


class FileChooser(QWidget):
    """Checkable list of the files inside a torrent."""

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["File", "Size"])
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 420)
        self.tree.setMinimumHeight(180)
        self.tree.itemChanged.connect(self._update)
        self.tree.setStyleSheet("QTreeWidget { background:#0f1115; color:#e6e8ee; border:1px solid #2c313b; border-radius:6px; }"
                                "QTreeWidget::item { padding:4px 2px; }")
        row = QHBoxLayout()
        for text, state in (("Select all", Qt.Checked), ("Select none", Qt.Unchecked)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, st=state: self._set_all(st))
            row.addWidget(b)
        row.addStretch()
        self.total = QLabel()
        self.total.setStyleSheet("color:#8b91a0")
        row.addWidget(self.total)
        lay.addWidget(self.tree)
        lay.addLayout(row)
        self.num_files = 0

    def set_files(self, num_files: int, files):
        self.num_files = num_files
        self.tree.blockSignals(True)
        self.tree.clear()
        for f in files:
            index, path, size = f[0], f[1], f[2]
            prio = f[3] if len(f) > 3 else 4
            it = QTreeWidgetItem([path.replace("\\", "/"), human_size(size)])
            it.setData(0, Qt.UserRole, (index, size))
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(0, Qt.Checked if prio else Qt.Unchecked)
            it.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
            self.tree.addTopLevelItem(it)
        self.tree.blockSignals(False)
        self._update()

    def _items(self):
        return [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]

    def _set_all(self, state):
        for it in self._items():
            it.setCheckState(0, state)

    def selected(self) -> set[int]:
        return {it.data(0, Qt.UserRole)[0] for it in self._items() if it.checkState(0) == Qt.Checked}

    def all_selected(self) -> bool:
        return all(it.checkState(0) == Qt.Checked for it in self._items())

    def _update(self, *a):
        chosen = [it.data(0, Qt.UserRole)[1] for it in self._items() if it.checkState(0) == Qt.Checked]
        self.total.setText(f"{len(chosen)} of {len(self._items())} files · {human_size(sum(chosen))}")

    def priorities(self) -> list[int]:
        return tor.priorities_for(self.num_files, self.selected())


class AddTorrentDialog(QDialog):
    def __init__(self, parent, manager: DownloadManager, source: str = "", note: str = ""):
        super().__init__(parent)
        self.setWindowTitle("Add torrent")
        self.setMinimumWidth(640)
        self.m = manager
        self.torrent_bytes: bytes | None = None
        lay = QVBoxLayout(self)
        if note:
            n = QLabel(note)
            n.setStyleSheet("color:#8b91a0")
            lay.addWidget(n)
        form = QFormLayout()
        form.setSpacing(10)
        src_row = QHBoxLayout()
        self.source = QLineEdit()
        self.source.setPlaceholderText("Paste a magnet link, or open a .torrent file")
        open_btn = QPushButton("Open .torrent…")
        open_btn.setAutoDefault(False)
        open_btn.clicked.connect(self._open_file)
        src_row.addWidget(self.source)
        src_row.addWidget(open_btn)
        form.addRow("Torrent", src_row)
        folder_row = QHBoxLayout()
        self.folder = QLineEdit()
        self.folder.setPlaceholderText(f"Automatic ({manager.resolve_torrent_dir('')})")
        b = QPushButton("Browse…")
        b.setAutoDefault(False)
        b.clicked.connect(lambda: (d := QFileDialog.getExistingDirectory(self, "Save to", manager.settings["download_dir"])) and self.folder.setText(d))
        folder_row.addWidget(self.folder)
        folder_row.addWidget(b)
        form.addRow("Save to", folder_row)
        lay.addLayout(form)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.info.setStyleSheet("color:#8b91a0")
        lay.addWidget(self.info)
        self.files = FileChooser()
        lay.addWidget(self.files)
        self.sequential = QCheckBox("Download in order (lets you start watching a video sooner)")
        self.paused = QCheckBox("Add paused — I'll start it later")
        lay.addWidget(self.sequential)
        lay.addWidget(self.paused)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Download")
        bb.button(QDialogButtonBox.Ok).setDefault(True)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.source.textChanged.connect(self._load)
        self.source.setText(source)
        self._load()

    def _open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open torrent", str(Path.home() / "Downloads"), "Torrent files (*.torrent)")
        if path:
            self.source.setText(path)

    def _load(self):
        text = self.source.text().strip().strip('"')
        self.torrent_bytes = None
        self.files.setVisible(False)
        if tor.is_magnet(text):
            self.info.setText("The file list arrives once Aziz connects to other peers. "
                              "To pick files later, right-click the torrent → Choose files.")
            return
        if text.lower().endswith(".torrent") and Path(text).is_file():
            try:
                data = Path(text).read_bytes()
                meta = tor.read_torrent_file(data)
            except (OSError, ValueError) as e:
                self.info.setText(f"<span style='color:#f87171'>{e}</span>")
                return
            self.torrent_bytes = data
            self.info.setText(f"<b style='color:#e6e8ee'>{meta['name']}</b> · {human_size(meta['size'])}")
            self.files.set_files(meta["num_files"], meta["files"])
            self.files.setVisible(True)
            self.adjustSize()
            return
        self.info.setText("")

    def _accept(self):
        if not self.torrent_bytes and not tor.is_magnet(self.source.text().strip()):
            QMessageBox.warning(self, APP_NAME, "Paste a magnet link or choose a .torrent file.")
            return
        if self.torrent_bytes and not self.files.selected():
            QMessageBox.warning(self, APP_NAME, "Select at least one file to download.")
            return
        self.accept()

    def values(self) -> dict:
        prios = None
        if self.torrent_bytes and not self.files.all_selected():
            prios = self.files.priorities()
        return {
            "magnet": "" if self.torrent_bytes else self.source.text().strip(),
            "torrent_bytes": self.torrent_bytes, "dest_dir": self.folder.text().strip() or None,
            "file_priorities": prios, "sequential": self.sequential.isChecked(), "start": not self.paused.isChecked(),
        }


class ChooseFilesDialog(QDialog):
    def __init__(self, parent, t):
        super().__init__(parent)
        self.setWindowTitle(f"Choose files — {t.display_name}")
        self.setMinimumWidth(640)
        self.t = t
        lay = QVBoxLayout(self)
        self.files = FileChooser()
        n, files = t.files()
        self.files.set_files(n, files)
        lay.addWidget(self.files)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setDefault(True)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _save(self):
        if not self.files.selected():
            QMessageBox.warning(self, APP_NAME, "Select at least one file.")
            return
        self.t.set_file_priorities(self.files.priorities())
        self.accept()


class SettingsDialog(QDialog):
    def __init__(self, parent, manager: DownloadManager):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setMinimumWidth(600)
        self.m = manager
        s = manager.settings
        self._old_tport = s["torrent_port"]
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(10)
        row = QHBoxLayout()
        self.dir = QLineEdit(s["download_dir"])
        b = QPushButton("Browse…")
        b.setAutoDefault(False)
        b.clicked.connect(lambda: (d := QFileDialog.getExistingDirectory(self, "Download folder", self.dir.text())) and self.dir.setText(d))
        row.addWidget(self.dir)
        row.addWidget(b)
        form.addRow("Download folder", row)
        self.cats = QCheckBox("Sort into Video, Music, Documents… sub-folders")
        self.cats.setChecked(s["use_categories"])
        form.addRow("", self.cats)
        self.conc = QSpinBox(); self.conc.setRange(1, 20); self.conc.setValue(s["max_concurrent"])
        form.addRow("Downloads at once", self.conc)
        self.conns = QSpinBox(); self.conns.setRange(1, 32); self.conns.setValue(s["connections"])
        form.addRow("Connections per download", self.conns)
        self.limit = QSpinBox(); self.limit.setRange(0, 10_000_000); self.limit.setSuffix(" KB/s")
        self.limit.setSpecialValueText("Unlimited"); self.limit.setValue(s["speed_limit_kbps"])
        form.addRow("Speed limit", self.limit)
        self.retries = QSpinBox(); self.retries.setRange(0, 100); self.retries.setValue(s["max_retries"])
        form.addRow("Retries per connection", self.retries)
        sched = QHBoxLayout()
        self.sched_on = QCheckBox("Start the queue daily at")
        self.sched_on.setChecked(s["schedule_enabled"])
        self.sched_time = QTimeEdit(QTime.fromString(s["schedule_time"], "HH:mm"))
        self.sched_time.setDisplayFormat("HH:mm")
        sched.addWidget(self.sched_on); sched.addWidget(self.sched_time); sched.addStretch()
        form.addRow("Scheduler", sched)
        self.clip = QCheckBox("Offer to download links I copy"); self.clip.setChecked(s["clipboard_monitor"])
        self.ask = QCheckBox("Show the Add dialog for browser downloads"); self.ask.setChecked(s["ask_browser_downloads"])
        self.tray = QCheckBox("Closing the window keeps Aziz running in the tray"); self.tray.setChecked(s["minimize_to_tray"])
        self.notify = QCheckBox("Notify me when a download finishes"); self.notify.setChecked(s["notify_on_complete"])
        for w in (self.clip, self.ask, self.tray, self.notify):
            form.addRow("", w)
        self.port = QSpinBox(); self.port.setRange(1024, 65535); self.port.setValue(s["browser_port"])
        form.addRow("Browser extension port", self.port)
        general = form
        form = QFormLayout()
        form.setSpacing(10)
        torrents = form
        self.seed = QDoubleSpinBox(); self.seed.setRange(0, 100); self.seed.setSingleStep(0.5); self.seed.setDecimals(1)
        self.seed.setSpecialValueText("Don't seed"); self.seed.setValue(float(s["seed_ratio"]))
        form.addRow("Seed after finishing until ratio", self.seed)
        self.up_limit = QSpinBox(); self.up_limit.setRange(0, 10_000_000); self.up_limit.setSuffix(" KB/s")
        self.up_limit.setSpecialValueText("Unlimited"); self.up_limit.setValue(s["upload_limit_kbps"])
        form.addRow("Upload limit", self.up_limit)
        self.tport = QSpinBox(); self.tport.setRange(1024, 65535); self.tport.setValue(s["torrent_port"])
        form.addRow("Incoming port", self.tport)
        if winintegration.supported():
            reg = QPushButton("Open magnet links and .torrent files with Aziz")
            reg.setAutoDefault(False)
            reg.clicked.connect(self._register)
            form.addRow("", reg)
        # ---- video sites
        vform = QFormLayout()
        vform.setSpacing(10)
        self.vq = QComboBox()
        for key, label in media.QUALITIES:
            self.vq.addItem(label, key)
        self.vq.setCurrentIndex(max(0, self.vq.findData(s.get("video_quality", "1080"))))
        vform.addRow("Default quality", self.vq)
        self.auto_upd = QCheckBox("Keep video-site support up to date automatically (recommended)")
        self.auto_upd.setChecked(s.get("auto_update_video_support", True))
        vform.addRow("", self.auto_upd)
        self.diag = QLabel("Checking…")
        self.diag.setTextFormat(Qt.RichText)
        self.diag.setWordWrap(True)
        vform.addRow("Status", self.diag)
        upd = QPushButton("Update video-site support now")
        upd.setAutoDefault(False)
        upd.clicked.connect(self._update_now)
        vform.addRow("", upd)
        note = QLabel("Supports YouTube and about 1,800 other sites. Only download videos you have the right to save.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#8b91a0")
        vform.addRow(note)
        QTimer.singleShot(50, self._show_diag)

        compact(self.conc, self.conns, self.retries, self.port, self.tport, width=110)
        compact(self.seed, self.up_limit, width=160)
        compact(self.limit, width=160)
        compact(self.sched_time, width=80)
        tabs = QTabWidget()
        for title, f in (("General", general), ("Torrents", torrents), ("Video sites", vform)):
            w = QWidget()
            w.setLayout(f)
            f.setContentsMargins(14, 14, 14, 14)
            tabs.addTab(w, title)
        lay.addWidget(tabs)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Save).setDefault(True)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _show_diag(self):
        rows = []
        for name, (ok, detail) in media.diagnostics().items():
            mark = "<span style='color:#34d399'>✔</span>" if ok else "<span style='color:#f87171'>✘</span>"
            rows.append(f"{mark} {name}: <span style='color:#8b91a0'>{detail}</span>")
        self.diag.setText("<br>".join(rows))

    def _update_now(self):
        self.diag.setText("Checking for an update…")
        QApplication.processEvents()
        ok, msg = updater.update(force=True)
        QMessageBox.information(self, APP_NAME, msg)
        self._show_diag()

    def _register(self):
        try:
            winintegration.register()
            QMessageBox.information(self, APP_NAME, "Done. Magnet links in your browser and .torrent files now open in Aziz.\n\n"
                                    "If Windows still opens another app for .torrent files, right-click one → Open with → "
                                    "Choose another app → Aziz, and tick “Always”.")
        except Exception as e:  # noqa: BLE001
            QMessageBox.warning(self, APP_NAME, f"Couldn't register: {e}")

    def _save(self):
        old_port = self.m.settings["browser_port"]
        self.m.update_settings(
            download_dir=self.dir.text().strip() or self.m.settings["download_dir"],
            use_categories=self.cats.isChecked(), max_concurrent=self.conc.value(),
            connections=self.conns.value(), speed_limit_kbps=self.limit.value(), max_retries=self.retries.value(),
            schedule_enabled=self.sched_on.isChecked(), schedule_time=self.sched_time.time().toString("HH:mm"),
            clipboard_monitor=self.clip.isChecked(), ask_browser_downloads=self.ask.isChecked(),
            minimize_to_tray=self.tray.isChecked(), notify_on_complete=self.notify.isChecked(),
            browser_port=self.port.value(), seed_ratio=self.seed.value(),
            upload_limit_kbps=self.up_limit.value(), torrent_port=self.tport.value(),
            video_quality=self.vq.currentData(), auto_update_video_support=self.auto_upd.isChecked(),
        )
        if self.port.value() != old_port or self.tport.value() != getattr(self, "_old_tport", self.tport.value()):
            QMessageBox.information(self, APP_NAME, "Restart Aziz for the new port to take effect (and update the port in the browser extension if you changed it).")
        self.accept()


class HashWorker(QThread):
    done = Signal(str)

    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def run(self):
        h = hashlib.sha256()
        try:
            with open(self.path, "rb") as f:
                for block in iter(lambda: f.read(1024 * 1024), b""):
                    h.update(block)
            self.done.emit(h.hexdigest())
        except OSError as e:
            self.done.emit(f"Error: {e}")


class PropertiesDialog(QDialog):
    def __init__(self, parent, d: Download):
        super().__init__(parent)
        self.setWindowTitle("Download properties")
        self.setMinimumWidth(620)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        def field(text):
            e = QLineEdit(text or "")
            e.setReadOnly(True)
            e.setCursorPosition(0)
            return e

        is_torrent = getattr(d, "kind", "") == "torrent"
        form.addRow("Name", field(d.display_name))
        form.addRow("Magnet link" if is_torrent else "Address", field(d.url))
        form.addRow("Saved to", field(d.final_path or "Decided when the download starts"))
        form.addRow("Size", field(human_size(d.size) if d.size else "Unknown"))
        form.addRow("Status", field(d.status + (f" — {d.error}" if d.error else "")))
        if is_torrent:
            form.addRow("Peers", field(f"{d.peers} connected ({d.seeds} with the full file)"))
            form.addRow("Uploaded", field(human_size(d.uploaded)))
        elif getattr(d, "kind", "") == "media":
            form.addRow("Quality", field(media.QUALITY_NAMES.get(d.quality, d.quality)))
            if d.notice:
                form.addRow("Note", field(d.notice))
        else:
            form.addRow("Resumable", field("Yes" if d.resumable else ("No (server doesn't support it)" if d.probed else "Not checked yet")))
            form.addRow("Parts", field(str(len(d.segments) or 1)))
        self.hash = field("")
        if d.status == Status.COMPLETED and d.final_path and Path(d.final_path).is_file():
            row = QHBoxLayout()
            row.addWidget(self.hash)
            btn = QPushButton("Calculate")
            btn.clicked.connect(lambda: self._hash(d.final_path, btn))
            row.addWidget(btn)
            form.addRow("SHA-256", row)
            self.compare = QLineEdit()
            self.compare.setPlaceholderText("Paste the expected checksum to compare")
            self.compare.textChanged.connect(self._compare)
            self.match = QLabel("")
            form.addRow("Verify", self.compare)
            form.addRow("", self.match)
        lay.addLayout(form)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _hash(self, path, btn):
        btn.setEnabled(False)
        self.hash.setText("Calculating…")
        self._worker = HashWorker(path)
        self._worker.done.connect(lambda h: (self.hash.setText(h), self._compare()))
        self._worker.start()

    def _compare(self):
        want = self.compare.text().strip().lower()
        have = self.hash.text().strip().lower()
        if not want or len(have) != 64:
            self.match.setText("")
        elif want == have:
            self.match.setText("<span style='color:#34d399'>✔ Checksum matches — file is intact</span>")
        else:
            self.match.setText("<span style='color:#f87171'>✘ Checksum does not match</span>")


# ---------------------------------------------------------------- main window
class Signals(QObject):
    status = Signal(str)
    browser_add = Signal(dict)
    show = Signal()
    completed = Signal(object)
    failed = Signal(object)


class MainWindow(QMainWindow):
    def __init__(self, manager: DownloadManager):
        super().__init__()
        self.m = manager
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(resource("aziz.png")))
        self.resize(1240, 660)
        self.setAcceptDrops(True)
        self._quitting = False
        self._last_clip = ""

        self.sig = Signals()
        self.sig.browser_add.connect(self._on_browser_add)
        self.sig.status.connect(lambda m: self.statusBar().showMessage(m, 20000))
        self.sig.show.connect(self.bring_to_front)
        self.sig.completed.connect(self._on_completed)
        self.sig.failed.connect(self._on_failed)
        manager.on_completed = self.sig.completed.emit
        manager.on_failed = self.sig.failed.emit

        self._build_toolbar()
        self._build_body()
        self._build_tray()
        self.status_label = QLabel()
        self.statusBar().addPermanentWidget(self.status_label)

        self.bridge = Bridge(int(manager.settings["browser_port"]), self.sig.browser_add.emit, self.sig.show.emit)
        if not self.bridge.start():
            self.statusBar().showMessage(
                f"Browser extension port {manager.settings['browser_port']} is busy — browser capture is off.", 15000)

        QGuiApplication.clipboard().dataChanged.connect(self._on_clipboard)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)
        self._ticks = 0
        self.m.schedule()
        self._refresh()
        QTimer.singleShot(1500, self.offer_type_repair)
        if self.m.settings.get("auto_update_video_support", True):
            threading.Thread(target=self._bg_update, daemon=True).start()

    # ---- layout
    def _build_toolbar(self):
        tb = QToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        tb.setIconSize(QSize(18, 18))
        self.addToolBar(tb)

        def act(text, slot, shortcut=None, tip="", icon=None):
            a = QAction(make_icon(icon), text, self) if icon else QAction(text, self)
            a.triggered.connect(slot)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.setToolTip(tip or text)
            tb.addAction(a)
            return a

        self.a_add = act("Add URL", self.add_dialog, "Ctrl+N", "Add a download (Ctrl+N)", "add")
        self.a_torrent = act("Add torrent", lambda: self.add_torrent_dialog(), "Ctrl+T", "Add a magnet link or .torrent file (Ctrl+T)", "magnet")
        tb.addSeparator()
        self.a_resume = act("Resume", self.resume_selected, "Ctrl+R", icon="play")
        self.a_pause = act("Pause", self.pause_selected, "Ctrl+P", icon="pause")
        self.a_start_all = act("Resume all", self.m.resume_all, icon="playall")
        self.a_pause_all = act("Pause all", self.m.pause_all, icon="pauseall")
        tb.addSeparator()
        self.a_delete = act("Delete", lambda: self.delete_selected(False), "Del", icon="delete")
        self.a_open = act("Open folder", self.open_folder_selected, icon="folder")
        tb.addSeparator()
        act("Settings", self.settings_dialog, "Ctrl+,", icon="settings")

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search downloads")
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(self._on_search)
        tb.addWidget(self.search)

    def _build_body(self):
        self.side = QListWidget()
        self.side.setFixedWidth(190)
        for name in ["All", "Downloading", "Unfinished", "Completed", "Failed", "Videos", "Torrents", None, *CATEGORY_NAMES]:
            if name is None:
                it = QListWidgetItem("CATEGORIES")
                it.setFlags(Qt.NoItemFlags)
                f = QFont(); f.setPointSize(8); f.setBold(True)
                it.setFont(f)
                it.setForeground(QColor("#5d6370"))
            else:
                it = QListWidgetItem(name)
                it.setData(Qt.UserRole, name)
            self.side.addItem(it)
        self.side.setCurrentRow(0)
        self.side.currentItemChanged.connect(self._on_filter)

        self.model = DownloadModel(self.m)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setItemDelegateForColumn(COL_PROGRESS, ProgressDelegate(self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setWordWrap(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setTextElideMode(Qt.ElideMiddle)
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setHighlightSections(False)
        for col, w in ((1, 150), (2, 170), (3, 90), (4, 80), (5, 165), (6, 105)):
            self.table.setColumnWidth(col, w)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.selectionModel().selectionChanged.connect(self._update_actions)

        self.empty = QLabel("No downloads yet.\nPress Add URL,  paste a link (Ctrl+V), or drop a link here.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet("color:#5d6370; font-size:14px;")
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.table)
        rl.addWidget(self.empty)
        central = QWidget()
        central.setObjectName("central")
        hl = QHBoxLayout(central)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(0)
        hl.addWidget(self.side)
        hl.addWidget(right, 1)
        self.setCentralWidget(central)

        paste = QAction(self)
        paste.setShortcut(QKeySequence.Paste)
        paste.triggered.connect(self._paste_url)
        self.addAction(paste)

    def _build_tray(self):
        self.tray = QSystemTrayIcon(QIcon(resource("aziz.png")), self)
        self.tray.setToolTip(APP_NAME)
        menu = QMenu()
        menu.addAction("Show Aziz", self.bring_to_front)
        menu.addAction("Add URL…", self.add_dialog)
        menu.addAction("Add torrent…", self.add_torrent_dialog)
        menu.addSeparator()
        menu.addAction("Resume all", self.m.resume_all)
        menu.addAction("Pause all", self.m.pause_all)
        menu.addSeparator()
        menu.addAction("Quit", self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: r == QSystemTrayIcon.Trigger and self.bring_to_front())
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

    # ---- helpers
    def selected(self) -> list[Download]:
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [self.model.rows[r] for r in rows if r < len(self.model.rows)]

    def _refresh(self):
        sel_ids = {d.id for d in self.selected()}
        if self.model.refresh() and sel_ids:
            sm = self.table.selectionModel()
            for r, d in enumerate(self.model.rows):
                if d.id in sel_ids:
                    sm.select(self.model.index(r, 0), sm.Select | sm.Rows)
        empty = not self.model.rows
        self.table.setVisible(not empty)
        self.empty.setVisible(empty)
        self._update_actions()

    def _update_actions(self, *a):
        sel = self.selected()
        self.a_resume.setEnabled(any(d.status in (Status.PAUSED, Status.ERROR, Status.QUEUED) for d in sel))
        self.a_pause.setEnabled(any(d.status in Status.ACTIVE or d.status == Status.QUEUED for d in sel))
        self.a_delete.setEnabled(bool(sel))
        self.a_open.setEnabled(len(sel) == 1)

    def _tick(self):
        try:
            self.m.poll()
        except Exception as e:  # noqa: BLE001 - never let the timer die
            self.statusBar().showMessage(f"Torrent engine: {e}", 5000)
        for d in self.m.list():
            d.sample_speed()
        self._refresh()
        active = self.m.active_count()
        queued = sum(1 for d in self.m.list() if d.status == Status.QUEUED)
        limit = self.m.settings["speed_limit_kbps"]
        text = f"↓ {human_speed(self.m.total_speed()) or '0 B/s'}    Active: {active}    Queued: {queued}"
        if limit:
            text += f"    Limit: {limit} KB/s"
        self.status_label.setText(text)
        self.tray.setToolTip(f"{APP_NAME}\n{active} downloading  {human_speed(self.m.total_speed())}")
        self._ticks += 1
        if self._ticks % 2 == 0:
            self.m.tick()

    # ---- actions
    def add_dialog(self, url: str = "", filename: str = "", headers: dict | None = None, note: str = ""):
        if not url:
            clip = QGuiApplication.clipboard().text().strip()
            if clip.lower().startswith(("http://", "https://")) and " " not in clip:
                url = clip
        self.bring_to_front()
        dlg = AddDialog(self, self.m, url, filename, note)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        existing = self.m.find_by_url(v["url"])
        if existing and QMessageBox.question(
                self, APP_NAME, f"“{existing.display_name}” is already in your list and not finished.\n\nDownload it again as a new file?") != QMessageBox.Yes:
            return
        if v["playlist"]:
            d = self.m.add_media(v["url"], v["quality"], v["dest_dir"], headers, playlist=True, start=not v["paused"])
        else:
            d = self.m.add(v["url"], v["filename"], v["dest_dir"], v["connections"], headers, start=not v["paused"],
                           quality=v["quality"])
        if v["start_now"]:
            self.m.start_now(d.id)
        self._refresh()

    def add_torrent_dialog(self, source: str = "", note: str = ""):
        if not tor.available():
            QMessageBox.warning(self, APP_NAME,
                                "Torrent support couldn't start on this computer.\n\n"
                                f"Details: {tor.LT_ERROR}\n\nInstall the libtorrent package "
                                "(pip install libtorrent) and the Microsoft Visual C++ Redistributable, then restart Aziz.")
            return
        if not source:
            clip = QGuiApplication.clipboard().text().strip()
            if tor.is_magnet(clip):
                source = clip
        self.bring_to_front()
        dlg = AddTorrentDialog(self, self.m, source, note)
        if dlg.exec() != QDialog.Accepted:
            return
        v = dlg.values()
        try:
            self.m.add_torrent(**v)
        except (ValueError, RuntimeError) as e:
            QMessageBox.information(self, APP_NAME, str(e))
        self._refresh()

    def _bg_update(self):
        time.sleep(8)  # let startup finish first
        updated, msg = updater.update()
        if updated:
            self.sig.status.emit(msg)

    def offer_type_repair(self):
        broken = self.m.files_missing_type()
        if not broken:
            return
        names = "\n".join(f"• {d.display_name}  →  .{ext}" for d, ext in broken[:8]) + ("\n…" if len(broken) > 8 else "")
        if QMessageBox.question(
                self, APP_NAME,
                f"{len(broken)} downloaded file(s) were saved without a file type, so Windows can't open them:\n\n"
                f"{names}\n\nAdd the right extension now?") != QMessageBox.Yes:
            return
        self.repair_types(broken)

    def repair_types(self, items):
        fixed, pages, failed = 0, [], []
        for d, ext in items:
            if self.m.fix_file_type(d, ext) is None:
                failed.append(d.display_name)
            elif ext == "html":
                pages.append(d.display_name)
            else:
                fixed += 1
        msg = f"Fixed {fixed} file(s)." if fixed else ""
        if pages:
            msg += ("\n\nThese turned out to be web pages, not the actual file. The link had probably expired "
                    "or needed you to be signed in, so download them again from your browser:\n" +
                    "\n".join("• " + n for n in pages))
        if failed:
            msg += "\n\nCouldn't rename (is the file open in another program?):\n" + "\n".join("• " + n for n in failed)
        QMessageBox.information(self, APP_NAME, msg.strip())
        self._refresh()

    def change_address(self, d):
        from PySide6.QtWidgets import QInputDialog
        url, ok = QInputDialog.getText(
            self, "Change address",
            "Paste a fresh link for this download (for example, copy it again from the website).\n"
            "Downloaded parts are kept if it's the same file.", text=d.url)
        if ok and url.strip().lower().startswith(("http://", "https://")):
            self.m.change_address(d.id, url.strip())
            self.m.resume(d.id)

    def open_target(self, target: str, note: str = ""):
        """Route a pasted / dropped / captured link or file to the right dialog."""
        target = target.strip().strip('"')
        if tor.is_magnet(target) or (target.lower().endswith(".torrent") and Path(target).is_file()):
            self.add_torrent_dialog(target, note)
        elif target.lower().startswith(("http://", "https://")):
            self.add_dialog(target, note=note)

    def _paste_url(self):
        if self.search.hasFocus():
            self.search.paste()
            return
        self.open_target(QGuiApplication.clipboard().text())

    def resume_selected(self):
        for d in self.selected():
            self.m.resume(d.id) if d.status != Status.QUEUED else self.m.start_now(d.id)

    def pause_selected(self):
        for d in self.selected():
            self.m.pause(d.id)

    def delete_selected(self, with_file: bool):
        sel = self.selected()
        if not sel:
            return
        names = "\n".join("• " + d.display_name for d in sel[:8]) + ("\n…" if len(sel) > 8 else "")
        box = QMessageBox(self)
        box.setWindowTitle("Delete downloads")
        box.setText(f"Remove {len(sel)} download(s) from the list?\n\n{names}")
        has_files = any(d.status == Status.COMPLETED for d in sel)
        if any(getattr(d, "kind", "") == "torrent" and d.status != Status.COMPLETED for d in sel):
            box.setInformativeText("Partly downloaded torrent data will be deleted.")
        cb = QCheckBox("Also delete the downloaded file(s) from disk")
        cb.setChecked(with_file)
        if has_files:
            box.setCheckBox(cb)
        box.setStandardButtons(QMessageBox.Yes | QMessageBox.Cancel)
        if box.exec() != QMessageBox.Yes:
            return
        for d in sel:
            self.m.remove(d.id, delete_file=has_files and cb.isChecked())
        self._refresh()

    def open_folder_selected(self):
        sel = self.selected()
        if sel:
            d = sel[0]
            if d.final_path and Path(d.final_path).exists():
                reveal_in_folder(Path(d.final_path))
            elif d.final_path:
                open_path(Path(d.final_path).parent)
            else:
                open_path(Path(d.dest_dir or self.m.settings["download_dir"]))

    def settings_dialog(self):
        SettingsDialog(self, self.m).exec()

    def _context_menu(self, pos):
        sel = self.selected()
        if not sel:
            return
        d = sel[0]
        menu = QMenu(self)
        if d.status == Status.COMPLETED:
            menu.addAction("Open", lambda: open_path(Path(d.final_path)))
            broken = [x for x in self.m.files_missing_type() if x[0] in sel]
            if broken:
                menu.addAction("Fix file type (add .mp4, .mp3…)", lambda: self.repair_types(broken))
        menu.addAction("Show in folder", self.open_folder_selected)
        menu.addSeparator()
        if any(x.status in (Status.PAUSED, Status.ERROR) for x in sel):
            menu.addAction("Resume", self.resume_selected)
        if any(x.status in (Status.PAUSED, Status.ERROR, Status.QUEUED) for x in sel):
            menu.addAction("Start now (skip queue)", lambda: [self.m.start_now(x.id) for x in sel])
        if any(x.status in Status.ACTIVE or x.status == Status.QUEUED for x in sel):
            menu.addAction("Pause", self.pause_selected)
        is_torrent = getattr(d, "kind", "") == "torrent"
        if not is_torrent and d.status in (Status.PAUSED, Status.ERROR):
            menu.addAction("Change address…", lambda: self.change_address(d))
        if is_torrent:
            files_act = menu.addAction("Choose files…", lambda: ChooseFilesDialog(self, d).exec())
            files_act.setEnabled(d.has_metadata)
            seq = menu.addAction("Download in order")
            seq.setCheckable(True)
            seq.setChecked(d.sequential)
            seq.toggled.connect(d.set_sequential)
        elif d.status == Status.COMPLETED or d.status == Status.ERROR:
            menu.addAction("Download again", lambda: self.m.redownload(d.id))
        menu.addSeparator()
        menu.addAction("Move up in queue", lambda: self.m.move(d.id, -1))
        menu.addAction("Move down in queue", lambda: self.m.move(d.id, 1))
        menu.addSeparator()
        menu.addAction("Copy magnet link" if is_torrent else "Copy address",
                       lambda: QGuiApplication.clipboard().setText(d.url))
        menu.addAction("Properties…", lambda: PropertiesDialog(self, d).exec())
        menu.addSeparator()
        menu.addAction("Delete", lambda: self.delete_selected(False))
        if any(x.status == Status.COMPLETED for x in sel):
            menu.addAction("Delete with file", lambda: self.delete_selected(True))
        menu.addAction("Clear all completed", self.m.clear_completed)
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _on_double_click(self, index):
        d = self.model.rows[index.row()]
        if d.status == Status.COMPLETED and d.final_path and Path(d.final_path).exists():
            open_path(Path(d.final_path))
        else:
            PropertiesDialog(self, d).exec()

    def _on_filter(self, item):
        if item and item.data(Qt.UserRole):
            self.model.filter = item.data(Qt.UserRole)
            self._refresh()

    def _on_search(self, text):
        self.model.search = text.strip()
        self._refresh()

    # ---- events from other threads / OS
    def _on_browser_add(self, data: dict):
        if data.get("torrent_file"):
            self.add_torrent_dialog(data["torrent_file"], note="Opened from Windows")
            return
        if tor.is_magnet(data.get("url", "")):
            self.add_torrent_dialog(data["url"], note="Magnet link from your browser")
            return
        headers = headers_from_extension(data)
        url = data["url"]
        name = data.get("filename") or ""
        if data.get("media"):
            if self.m.settings["ask_browser_downloads"]:
                self.add_dialog(url, "", headers, note="Video from your browser")
            else:
                self.m.add_media(url, None, None, headers, playlist=False)
                self.tray.showMessage(APP_NAME, f"Added video: {data.get('title') or url}", QSystemTrayIcon.Information, 3000)
            return
        if self.m.settings["ask_browser_downloads"]:
            self.add_dialog(url, name, headers, note="Captured from your browser")
        else:
            self.m.add(url, name or None, None, None, headers)
            self.tray.showMessage(APP_NAME, f"Added: {name or url}", QSystemTrayIcon.Information, 3000)

    def _on_clipboard(self):
        if not self.m.settings["clipboard_monitor"]:
            return
        text = QGuiApplication.clipboard().text().strip()
        if text == self._last_clip:
            return
        self._last_clip = text
        if not self.isActiveWindow():
            if tor.is_magnet(text):
                self.add_torrent_dialog(text, note="Copied to your clipboard")
            elif looks_like_download_url(text) or media.POPULAR_SITES.match(text):
                self.add_dialog(text, note="Copied to your clipboard")

    def _on_completed(self, d: Download):
        if self.m.settings["notify_on_complete"]:
            self.tray.showMessage("Download complete", d.display_name, QSystemTrayIcon.Information, 4000)
        if getattr(d, "kind", "") != "torrent" and d.final_path and d.final_path.lower().endswith(".torrent"):
            # a .torrent file was downloaded (e.g. captured from the browser): offer to start it
            self.add_torrent_dialog(d.final_path, note="You downloaded a .torrent file — start the torrent?")

    def _on_failed(self, d: Download):
        if self.m.settings["notify_on_complete"]:
            self.tray.showMessage("Download failed", f"{d.display_name}\n{d.error}", QSystemTrayIcon.Warning, 5000)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() or e.mimeData().hasText():
            e.acceptProposedAction()

    def dropEvent(self, e):
        md = e.mimeData()
        if md.hasUrls():
            u = md.urls()[0]
            self.open_target(u.toLocalFile() if u.isLocalFile() else u.toString())
        else:
            self.open_target(md.text())

    def bring_to_front(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, e):
        if not self._quitting and self.m.settings["minimize_to_tray"] and self.tray.isVisible():
            e.ignore()
            self.hide()
            if not getattr(self, "_tray_hint_shown", False):
                self.tray.showMessage(APP_NAME, "Still running in the tray. Right-click the icon to quit.",
                                      QSystemTrayIcon.Information, 3000)
                self._tray_hint_shown = True
            return
        self._shutdown()
        e.accept()
        QApplication.quit()

    def quit_app(self):
        self._quitting = True
        self.close()

    def _shutdown(self):
        self.timer.stop()
        self.bridge.stop()
        self.tray.hide()
        self.m.shutdown()


def run() -> int:
    from .bridge import other_instance_running

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    app.setStyleSheet(DARK_QSS)
    app.setWindowIcon(QIcon(resource("aziz.png")))

    target = next((a for a in sys.argv[1:] if tor.is_magnet(a) or a.lower().endswith(".torrent")
                   or a.lower().startswith(("http://", "https://"))), "")
    manager = DownloadManager()
    if other_instance_running(int(manager.settings["browser_port"]), target):
        return 0
    win = MainWindow(manager)
    start_hidden = "--tray" in sys.argv[1:] and QSystemTrayIcon.isSystemTrayAvailable() and not target
    if not start_hidden:
        win.show()
    if target:
        QTimer.singleShot(300, lambda: win.open_target(target, note="Opened from Windows"))
    return app.exec()
