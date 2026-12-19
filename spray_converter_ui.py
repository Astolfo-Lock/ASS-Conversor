"""PyQt6 interface for the A.S.S. video converter."""
import ass_language
from ass_language import tr
from dataclasses import replace
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from PyQt6.QtCore import QProcess, QRectF, QSignalBlocker, QThread, QTimer, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoFrame, QVideoSink
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSlider, QSpinBox,
    QStackedWidget, QVBoxLayout, QWidget,
)

from build_clip import (
    MAX_GAIN_DB, TEXTURE_SIZES, ClipOptions, SquareCrop, automatic_dimensions, estimated_package_bytes,
    scale_filter, source_aspect, volume_filter,
)
from spray_converter import EXPORTS, create_spray, download_ffmpeg, find_ffmpeg, find_game


VIDEO_TYPES = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".mpeg", ".mpg"}
CONVERTER_VERSION = "31.1"
ACCENT = "#ff3c3c"

STYLE = """
QWidget { color: #f0eeee; font-family: "Segoe UI"; font-size: 13px; }
QWidget#shell { background: rgba(17, 17, 17, 244); border: 1px solid #414141; border-radius: 20px; }
QMessageBox, QFileDialog, QColorDialog { background: #171717; }
QLabel { background: transparent; }
QLabel[role="muted"] { color: #b3b0b0; }
QLabel[role="caption"] { color: #e2dddd; font-size: 12px; font-weight: 700; }
QLabel[role="heading"] { color: #f5f0f0; font-family: "Arial"; font-size: 23px; font-weight: 900; }
QLabel#wordmark { color: @ACCENT@; font-family: "Arial"; font-size: 20px; font-weight: 900; }
QFrame#rule { background: #383636; min-height: 1px; max-height: 1px; }
QFrame#drop { background: #222; border: 1px dashed #626262; border-radius: 7px; }
QFrame#drop[active="true"] { background: #302323; border-color: @ACCENT@; }
QFrame#sidebar { border-right: 1px solid #383636; }
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background: #222; border: 1px solid #4c4949; border-radius: 4px; color: #f5f0f0;
    min-height: 32px; padding: 0 9px; selection-background-color: #5d3535;
}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: @ACCENT@; }
QComboBox QAbstractItemView { background: #222; selection-background-color: #502828; }
QPushButton {
    background: #272525; border: 1px solid #494646; border-radius: 4px; color: #f0eeee;
    padding: 0 11px; min-height: 32px; font-weight: 700;
}
QPushButton:hover { background: #353030; color: white; }
QPushButton:pressed { background: #462b2b; }
QPushButton:focus { border-color: @ACCENT@; }
QPushButton#primary { background: @ACCENT@; border-color: @ACCENT@; color: @INK@; }
QPushButton#primary:focus, QPushButton#primary:hover { border-color: #f9eeee; }
QPushButton#primary:disabled, QPushButton:disabled { background: #242323; color: #929090; border-color: #333; }
QPushButton[role="nav"] {
    background: transparent; color: @ACCENT@; border: 1px solid transparent;
    border-left: 2px solid transparent; text-align: left; font-family: "Arial";
}
QPushButton[role="nav"]:hover { color: white; }
QPushButton[role="nav"]:checked { background: #2b2222; border-left-color: @ACCENT@; color: #fff; }
QPushButton[role="nav"]:focus { border-bottom-color: @ACCENT@; }
QPushButton#close { background: transparent; border-color: transparent; font-size: 22px; padding: 0; }
QPushButton#close:hover, QPushButton#close:focus { background: #462525; border-color: @ACCENT@; }
QLabel#preview { background: #000; color: #b3b0b0; font-weight: 700; }
QFrame#mount { background: #202020; border: 1px solid #545050; border-radius: 5px; }
QProgressBar { border: none; background: #393536; min-height: 3px; max-height: 3px; }
QProgressBar::chunk { background: @ACCENT@; }
"""


def stylesheet(accent):
    value = QColor(accent)
    ink = "#101010" if max(value.red(), value.green(), value.blue()) > 180 and value.lightness() > 115 else "#fff"
    return STYLE.replace("@ACCENT@", value.name()).replace("@INK@", ink)


def caption(text, role="caption"):
    label = QLabel(text)
    label.setProperty("role", role)
    return label


def button(text, action=None, name=None):
    control = QPushButton(text)
    if name:
        control.setObjectName(name)
    control.setCursor(Qt.CursorShape.PointingHandCursor)
    if action is not None:
        control.clicked.connect(action)
    return control


class TitleBar(QWidget):
    def mousePressEvent(self, event):
        handle = self.window().windowHandle()
        if event.button() == Qt.MouseButton.LeftButton and handle and handle.startSystemMove():
            event.accept()
            return
        super().mousePressEvent(event)


class CropImage(QLabel):
    def __init__(self):
        super().__init__(tr("SIN VIDEO", "NO VIDEO"))
        self.selection = SquareCrop()
        self.editing = False
        self.drag = None

    def set_editing(self, editing):
        self.editing = editing
        self.drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor if editing else Qt.CursorShape.ArrowCursor)
        self.setToolTip(tr("Arrastra el marco para elegir qué parte del video se exportará.", "Drag the frame to choose which part of the video to export.") if editing else "")
        self.update()

    def picture(self):
        pixmap = self.pixmap()
        if not self.editing or pixmap is None or pixmap.isNull():
            return QRectF()
        return QRectF((self.width() - pixmap.width()) // 2, (self.height() - pixmap.height()) // 2,
                      pixmap.width(), pixmap.height())

    def selection_rect(self, picture):
        x, y, width, height = self.selection.bounds(picture.width(), picture.height())
        return QRectF(picture.x() + x, picture.y() + y, width, height)

    def paintEvent(self, event):
        super().paintEvent(event)
        picture = self.picture()
        if picture.isEmpty():
            return
        square = self.selection_rect(picture)
        shade = QPainterPath()
        shade.addRect(picture)
        shade.addRect(square)
        with QPainter(self) as painter:
            painter.fillPath(shade, QColor(0, 0, 0, 165))
            painter.setPen(QPen(QColor("#f5eee4"), 1))
            painter.drawRect(square.adjusted(0.5, 0.5, -0.5, -0.5))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.selection_rect(self.picture()).contains(event.position()):
            self.drag = (event.position(), self.selection)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag is None:
            super().mouseMoveEvent(event)
            return
        origin, initial = self.drag
        offset = event.position() - origin
        picture = self.picture()
        edge = self.selection_rect(picture).width()
        free_x, free_y = picture.width() - edge, picture.height() - edge
        x = initial.x + offset.x() / free_x if free_x else initial.x
        y = initial.y + offset.y() / free_y if free_y else initial.y
        self.selection = replace(self.selection, x=max(0, min(1, x)), y=max(0, min(1, y)))
        self.update()
        event.accept()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.drag is not None:
            self.drag = None
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)


class SprayPreview(QWidget):
    aspect_changed = pyqtSignal()
    duration_found = pyqtSignal(float)
    position_changed = pyqtSignal(int)

    def __init__(self):
        super().__init__()
        self.source = None
        self.pending = None
        self.poster = QPixmap()
        self.aspect = None
        self.crop = False
        self.square = False
        self.editing_crop = True
        self.current_frame = QPixmap()
        self.playing_video = False
        self.preparing_audio = False
        self.preview_audio = None
        self.preview_file = None
        self.gain_db = 0
        self.silent = False
        self.range_start = 0
        self.range_end = None
        self.source_seconds = 0
        self.pending_seek = None
        self.pending_frame = None
        self.seek_timer = QTimer(self)
        self.seek_timer.setSingleShot(True)
        self.seek_timer.timeout.connect(self.apply_seek)
        self.frame_timer = QTimer(self)
        self.frame_timer.setSingleShot(True)
        self.frame_timer.setInterval(33)
        self.frame_timer.timeout.connect(self.render_video_frame)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        mount = QFrame()
        mount.setObjectName("mount")
        photo = QVBoxLayout(mount)
        photo.setContentsMargins(8, 8, 8, 8)
        self.image = CropImage()
        self.image.setObjectName("preview")
        self.image.setFixedSize(248, 248)
        self.image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.image.setWordWrap(True)
        photo.addWidget(self.image)
        layout.addWidget(mount, alignment=Qt.AlignmentFlag.AlignLeft)
        self.dimensions = caption("", "muted")
        layout.addWidget(self.dimensions)
        actions = QHBoxLayout()
        self.play_button = button(tr("Reproducir", "Play"), self.toggle_playback, "previewPlay")
        self.stop_button = button(tr("Detener", "Stop"), self.stop_playback, "previewStop")
        self.crop_button = button(tr("Ver recorte", "Show crop"), self.toggle_crop_editor)
        actions.addWidget(self.play_button)
        actions.addWidget(self.stop_button)
        actions.addWidget(self.crop_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.crop_controls = QWidget()
        controls = QHBoxLayout(self.crop_controls)
        controls.setContentsMargins(0, 0, 0, 0)
        self.crop_size = QSlider(Qt.Orientation.Horizontal)
        self.crop_size.setRange(25, 100)
        self.crop_size.setValue(100)
        self.crop_size.valueChanged.connect(self.resize_crop)
        self.crop_label = caption(tr("Recorte 100 %", "Crop 100 %"), "muted")
        self.crop_label.setBuddy(self.crop_size)
        self.crop_size.setAccessibleName(tr("Tamaño del recorte", "Crop size"))
        controls.addWidget(self.crop_label)
        controls.addWidget(self.crop_size, 1)
        controls.addWidget(button(tr("Restablecer", "Reset"), self.reset_crop))
        layout.addWidget(self.crop_controls)
        self.crop_controls.hide()
        self.crop_button.hide()
        layout.addStretch()

        self.process = QProcess(self)
        self.process.finished.connect(self.finish)
        self.process.errorOccurred.connect(self.process_error)

        self.mux = QProcess(self)
        self.mux.finished.connect(self.audio_ready)
        self.mux.errorOccurred.connect(self.audio_error)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(0.7079)
        self.sink = QVideoSink(self)
        self.player.setAudioOutput(self.audio)
        self.player.setVideoSink(self.sink)
        self.player.playbackStateChanged.connect(self.update_buttons)
        queued = Qt.ConnectionType.QueuedConnection
        self.player.mediaStatusChanged.connect(self.media_status_changed, queued)
        self.player.durationChanged.connect(self.report_duration)
        self.player.positionChanged.connect(self.check_position, queued)
        self.player.seekableChanged.connect(self.seek_when_ready)
        self.player.errorOccurred.connect(self.playback_error, queued)
        self.sink.videoFrameChanged.connect(self.show_frame)
        self.update_buttons()

    def update_source(self, ffmpeg, video, audio=""):
        source = (ffmpeg, video, audio)
        if source == self.source:
            return
        same_video = self.source and source[:2] == self.source[:2]
        same_file = self.source and video == self.source[1]
        self.release_playback()
        self.source = source
        if same_video:
            self.update_buttons()
            return
        self.poster = QPixmap()
        if not same_file:
            self.reset_crop()
            self.source_seconds = 0
        self.aspect = None
        self.aspect_changed.emit()
        self.pending = (ffmpeg, video)
        self.image.setText(tr("CARGANDO…", "LOADING…") if ffmpeg else tr("VISTA PREVIA SIN FFMPEG", "PREVIEW WITHOUT FFMPEG"))
        if self.process.state() == QProcess.ProcessState.NotRunning:
            self.start()
        else:
            self.process.kill()
        self.update_buttons()

    def start(self):
        ffmpeg, video = self.pending
        self.pending = None
        if ffmpeg:
            self.process.start(ffmpeg, [
                "-nostdin", "-hide_banner", "-v", "info", "-i", video, "-map", "0:v:0",
                "-frames:v", "1", "-vf", f"showinfo,{scale_filter(512, 512)}",
                "-c:v", "png", "-f", "image2pipe", "pipe:1",
            ])

    def finish(self, exit_code, exit_status):
        data = self.process.readAllStandardOutput()
        log = bytes(self.process.readAllStandardError())
        if self.pending:
            self.start()
            return
        pixmap = QPixmap()
        if exit_code == 0 and pixmap.loadFromData(data, "PNG"):
            self.poster = pixmap
            self.aspect = source_aspect(log) or pixmap.width() / pixmap.height()
            self.aspect_changed.emit()
            duration = re.search(rb"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", log)
            if duration:
                hours, minutes, seconds = map(float, duration.groups())
                self.report_duration(round((hours * 3600 + minutes * 60 + seconds) * 1000))
            if not self.playing_video and not self.preparing_audio:
                self.display(pixmap)
        elif not self.playing_video and not self.preparing_audio:
            self.image.setText(tr("FOTOGRAMA NO DISPONIBLE", "FRAME UNAVAILABLE"))

    def process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.finish(1, QProcess.ExitStatus.CrashExit)

    def update_buttons(self):
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        mux_busy = self.mux.state() != QProcess.ProcessState.NotRunning
        self.play_button.setText(tr("Pausar", "Pause") if playing else tr("Reproducir", "Play"))
        self.play_button.setEnabled(bool(self.source) and not (self.preparing_audio or mux_busy))
        self.stop_button.setEnabled(self.playing_video or self.preparing_audio)

    def toggle_playback(self):
        if not self.source or self.mux.state() != QProcess.ProcessState.NotRunning:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
            return
        ffmpeg, video, audio = self.source
        if not self.silent and (audio or self.gain_db) and self.preview_file is None:
            self.prepare_audio(ffmpeg, video, audio)
            return
        self.play_file(self.preview_file or video)

    def play_file(self, path):
        self.playing_video = True
        self.audio.setVolume(1.0 if path == self.preview_file else 0.7079)
        url = QUrl.fromLocalFile(str(Path(path).resolve()))
        position = self.player.position()
        if url != self.player.source():
            self.pending_seek = max(position, self.range_start)
            self.player.setSource(url)
        if position < self.range_start or (self.range_end is not None and position >= self.range_end):
            self.pending_seek = self.range_start
        self.seek_when_ready(self.player.isSeekable())
        self.player.play()
        self.update_buttons()

    def report_duration(self, duration):
        if duration > 0 and self.source_seconds == 0:
            self.source_seconds = duration / 1000
            self.duration_found.emit(self.source_seconds)

    def set_range(self, start, end, silent):
        self.range_start = round(start * 1000)
        self.range_end = round(end * 1000) if end is not None else None
        if self.silent != silent:
            self.silent = silent
            # Muting the export only changes preview audio. Keep the decoder and playhead.
            self.audio.setMuted(self.silent)
            if not silent:
                QTimer.singleShot(0, self.resume_configured_audio)

    def resume_configured_audio(self):
        if (self.silent or not self.source or self.preview_file
                or self.mux.state() != QProcess.ProcessState.NotRunning
                or self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState):
            return
        ffmpeg, video, audio = self.source
        if ffmpeg and (audio or self.gain_db):
            self.player.pause()
            self.prepare_audio(ffmpeg, video, audio)

    def seek_when_ready(self, seekable):
        if seekable and self.pending_seek is not None and not self.seek_timer.isActive():
            self.seek_timer.start(0)

    def request_seek(self, position):
        if self.playing_video:
            self.pending_seek = position
            self.seek_timer.start(60)

    def apply_seek(self):
        if self.playing_video and self.player.isSeekable() and self.pending_seek is not None:
            position, self.pending_seek = self.pending_seek, None
            self.player.setPosition(position)

    def check_position(self, position):
        if position != self.player.position() or self.pending_seek is not None:
            return
        self.position_changed.emit(position)
        if self.playing_video and self.range_end is not None and position >= self.range_end:
            if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self.player.pause()

    def set_gain(self, gain_db):
        if gain_db != self.gain_db:
            self.release_playback()
            self.gain_db = gain_db

    def prepare_audio(self, ffmpeg, video, audio):
        if not ffmpeg:
            self.image.setText(tr("ELIGE FFMPEG EN RUTAS", "SELECT FFMPEG IN PATHS"))
            return
        try:
            self.preview_audio = TemporaryDirectory(prefix="ass-preview-", ignore_cleanup_errors=True)
        except OSError:
            self.image.setText(tr("NO SE PUDO PREPARAR LA VISTA PREVIA", "COULD NOT PREPARE PREVIEW"))
            return
        self.preview_file = Path(self.preview_audio.name) / "preview.mp4"
        self.preparing_audio = True
        self.image.setText(tr("PREPARANDO AUDIO…", "PREPARING AUDIO…"))
        self.update_buttons()
        inputs = ["-i", video]
        if audio:
            inputs.extend(("-i", audio))
        self.mux.start(ffmpeg, ["-nostdin", "-v", "error", *inputs,
            "-map", "0:v:0", "-map", "1:a:0" if audio else "0:a:0?", "-vf",
            scale_filter(512, 512, multiple=2),
            "-af", volume_filter(self.gain_db),
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(self.preview_file),
        ])

    def audio_ready(self, exit_code, _exit_status):
        self.mux.readAllStandardError()
        if not self.preparing_audio:
            self.clear_preview_audio()
            self.update_buttons()
            return
        self.preparing_audio = False
        if exit_code == 0:
            self.play_file(self.preview_file)
        else:
            self.clear_preview_audio()
            self.image.setText(tr("NO SE PUDO PREPARAR EL AUDIO", "COULD NOT PREPARE AUDIO"))
        self.update_buttons()

    def audio_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.audio_ready(1, QProcess.ExitStatus.CrashExit)

    def show_frame(self, frame):
        if not self.playing_video or not frame.isValid():
            return
        # The sink's signal argument can expire before the timer fires.
        self.pending_frame = QVideoFrame(frame)
        if not self.frame_timer.isActive():
            self.frame_timer.start()

    def render_video_frame(self):
        frame, self.pending_frame = self.pending_frame, None
        if not self.playing_video or frame is None:
            return
        image = frame.toImage()
        if not image.isNull():
            self.current_frame = QPixmap.fromImage(image)
            self.display(self.current_frame)

    def set_framing(self, size, crop, square):
        width, height = size
        edge = max(size)
        preview_size = (round(248 * width / edge), round(248 * height / edge))
        if square != self.square:
            self.square = square
            self.editing_crop = True
            self.update_crop_editor()
        changed = (self.image.width(), self.image.height()) != preview_size or crop != self.crop
        if changed:
            self.crop = crop
            self.image.setFixedSize(*preview_size)
            self.render_current()

    def update_crop_editor(self):
        editing = self.square and self.editing_crop
        self.image.set_editing(editing)
        self.crop_button.setVisible(self.square)
        self.crop_button.setText(tr("Ver recorte", "Show crop") if editing else tr("Editar recorte", "Edit crop"))
        self.crop_controls.setVisible(editing)
        self.render_current()

    def toggle_crop_editor(self):
        self.editing_crop = not self.editing_crop
        self.update_crop_editor()

    def resize_crop(self, percent):
        self.image.selection = replace(self.image.selection, fraction=percent / 100)
        self.crop_label.setText(tr(f"Recorte {percent} %", f"Crop {percent} %"))
        self.render_current()

    def reset_crop(self):
        self.image.selection = SquareCrop()
        self.crop_size.setValue(100)
        self.render_current()

    def render_current(self):
        if not self.preparing_audio:
            frame = self.current_frame if not self.current_frame.isNull() else self.poster
            if not frame.isNull():
                self.display(frame)

    def display(self, pixmap):
        if self.square and not self.editing_crop:
            x, y, edge, _ = self.image.selection.bounds(pixmap.width(), pixmap.height())
            pixels = max(1, round(edge))
            left = min(round(x), pixmap.width() - pixels)
            top = min(round(y), pixmap.height() - pixels)
            pixmap = pixmap.copy(left, top, pixels, pixels)
        width, height = self.image.width(), self.image.height()
        mode = (Qt.AspectRatioMode.KeepAspectRatioByExpanding if self.crop
                else Qt.AspectRatioMode.KeepAspectRatio)
        scaled = pixmap.scaled(self.image.size(), mode, Qt.TransformationMode.SmoothTransformation)
        if self.crop:
            scaled = scaled.copy((scaled.width() - width) // 2, (scaled.height() - height) // 2,
                                 width, height)
        self.image.setPixmap(scaled)

    def media_status_changed(self, status):
        if self.playing_video and status == self.player.mediaStatus() == QMediaPlayer.MediaStatus.EndOfMedia:
            self.stop_playback()

    def playback_error(self, error, detail):
        if self.playing_video and error == self.player.error():
            self.stop_playback()
            self.image.setText(tr("NO SE PUDO REPRODUCIR EL VIDEO", "COULD NOT PLAY VIDEO"))
            self.image.setToolTip(detail)

    def clear_preview_audio(self):
        if self.preview_audio and self.mux.state() == QProcess.ProcessState.NotRunning:
            self.preview_audio.cleanup()
            self.preview_audio = None
            self.preview_file = None

    def stop_playback(self):
        self.playing_video = False
        self.pending_seek = None
        self.seek_timer.stop()
        self.pending_frame = None
        self.frame_timer.stop()
        self.current_frame = QPixmap()
        if self.preparing_audio:
            self.preparing_audio = False
            if self.mux.state() != QProcess.ProcessState.NotRunning:
                self.mux.kill()
            self.clear_preview_audio()
        self.player.stop()
        if not self.poster.isNull():
            self.display(self.poster)
        elif self.source:
            self.image.setText(tr("FOTOGRAMA NO DISPONIBLE", "FRAME UNAVAILABLE"))
        self.update_buttons()

    def suspend(self):
        if self.preparing_audio:
            self.stop_playback()
        elif self.playing_video:
            self.player.pause()

    def release_playback(self):
        self.pending_seek = None
        self.stop_playback()
        self.player.setSource(QUrl())
        self.clear_preview_audio()
        self.image.setToolTip("")

    def stop(self):
        self.release_playback()
        self.pending = None
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.kill()
            self.process.waitForFinished(1000)


class DropZone(QFrame):
    picked = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setObjectName("drop")
        self.setAcceptDrops(True)
        self.setMinimumHeight(76)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 15, 16, 15)
        labels = QVBoxLayout()
        labels.setSpacing(4)
        labels.addWidget(caption(tr("ARRASTRA UN VIDEO", "DROP A VIDEO")))
        self.filename = caption(tr("MP4, MKV, MOV, WEBM o AVI", "MP4, MKV, MOV, WEBM or AVI"), "muted")
        self.filename.setMinimumWidth(0)
        labels.addWidget(self.filename)
        layout.addLayout(labels, 1)
        self.choose_button = button(tr("ELEGIR VIDEO", "CHOOSE VIDEO"), self.select)
        layout.addWidget(self.choose_button)
        self.path = ""

    def select(self):
        path, _ = QFileDialog.getOpenFileName(
            self, tr("Elegir video", "Choose video"), "", tr("Video (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.mpeg *.mpg);;Todos (*)", "Video (*.mp4 *.mkv *.mov *.webm *.avi *.m4v *.mpeg *.mpg);;All files (*)"))
        if path:
            self.picked.emit(path)

    def show_file(self, path):
        self.path = path
        self.filename.setToolTip(path)
        self.update_name()

    def update_name(self):
        if self.path:
            text = Path(self.path).name
            self.filename.setText(self.filename.fontMetrics().elidedText(
                text, Qt.TextElideMode.ElideMiddle, max(110, self.filename.width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_name()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if (len(urls) == 1 and urls[0].isLocalFile() and
                Path(urls[0].toLocalFile()).suffix.lower() in VIDEO_TYPES):
            self.highlight(True)
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.highlight(False)

    def highlight(self, active):
        self.setProperty("active", active)
        self.style().unpolish(self)
        self.style().polish(self)

    def dropEvent(self, event):
        self.highlight(False)
        self.picked.emit(event.mimeData().urls()[0].toLocalFile())
        event.acceptProposedAction()


class ConversionJob(QThread):
    progress = pyqtSignal(str)
    ffmpeg_ready = pyqtSignal(str)
    done = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, arguments, ffmpeg, install, parent, *, automatic=False, crop=False,
                 square_crop=None, gain_db=0, clip=ClipOptions()):
        super().__init__(parent)
        self.arguments = arguments
        self.ffmpeg = ffmpeg
        self.install = install
        self.automatic = automatic
        self.crop = crop
        self.square_crop = square_crop
        self.gain_db = gain_db
        self.clip = clip

    def run(self):
        try:
            ffmpeg = Path(self.ffmpeg) if self.ffmpeg else download_ffmpeg()
            if not self.ffmpeg:
                self.ffmpeg_ready.emit(str(ffmpeg))
            package = create_spray(*self.arguments, ffmpeg, self.install, self.progress.emit,
                                   automatic=self.automatic, crop=self.crop,
                                   square_crop=self.square_crop, gain_db=self.gain_db, clip=self.clip)
            prefix = tr("Spray instalado", "Spray installed") if self.install else tr("VPK creado", "VPK created")
            self.done.emit(f"{prefix} · {package.name}")
        except (OSError, ValueError, subprocess.CalledProcessError) as error:
            self.failed.emit(str(error))


class Converter(QMainWindow):
    def __init__(self, initial_video=""):
        super().__init__()
        self.job = None
        self.accent = ACCENT
        self.setWindowTitle(tr(f"A.S.S. v{CONVERTER_VERSION} · Conversor", f"A.S.S. v{CONVERTER_VERSION} · Converter"))
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(870, 590)

        root = QWidget()
        root.setObjectName("shell")
        self.setCentralWidget(root)
        shell = QVBoxLayout(root)
        shell.setContentsMargins(22, 13, 22, 19)
        shell.setSpacing(13)
        shell.addWidget(self.title_bar())

        content = QHBoxLayout()
        content.setSpacing(22)
        shell.addLayout(content, 1)
        self.pages = QStackedWidget()
        self.preview = SprayPreview()
        self.pages.addWidget(self.general_page())
        self.visual = self.visual_page()
        self.pages.addWidget(self.visual)
        self.pages.addWidget(self.routes_page())
        self.pages.addWidget(self.social_page())
        content.addWidget(self.side_menu())
        content.addWidget(self.pages, 1)
        self.pages.currentChanged.connect(self.page_changed)
        self.preview.aspect_changed.connect(self.update_dimensions)
        self.preview.duration_found.connect(self.set_duration)
        self.preview.position_changed.connect(self.update_playhead)
        self.update_dimensions()
        shell.addWidget(self.footer())
        if initial_video:
            self.set_video(initial_video)
            self.name.setFocus()
        else:
            self.drop.choose_button.setFocus()

    def title_bar(self):
        bar = TitleBar()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        brand = QLabel("A.S.S.")
        brand.setObjectName("wordmark")
        title = caption(tr(f"Conversor A.S.S. v{CONVERTER_VERSION}", f"A.S.S. Converter v{CONVERTER_VERSION}"), "heading")
        for label in (brand, title):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(label)
        row.addStretch()
        self.language_picker = QComboBox()
        self.language_picker.addItem("Español", "es")
        self.language_picker.addItem("English", "en")
        self.language_picker.setCurrentIndex(self.language_picker.findData(ass_language.language))
        self.language_picker.setFixedWidth(105)
        self.language_picker.currentIndexChanged.connect(
            lambda _: ass_language.change_language(self, self.language_picker.currentData()))
        row.addWidget(self.language_picker)
        close = button("×", self.close, "close")
        close.setAccessibleName(tr("Cerrar", "Close"))
        close.setToolTip(tr("Cerrar", "Close"))
        close.setFixedSize(38, 36)
        row.addWidget(close)
        return bar

    def side_menu(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(145)
        menu = QVBoxLayout(sidebar)
        menu.setContentsMargins(0, 11, 15, 0)
        menu.setSpacing(15)
        self.navigation = QButtonGroup(self)
        for index, title in enumerate(("GENERAL", tr("VISTA PREVIA", "PREVIEW"), tr("RUTAS", "PATHS"), tr("REDES", "LINKS"))):
            control = button(title)
            control.setProperty("role", "nav")
            control.setCheckable(True)
            self.navigation.addButton(control, index)
            menu.addWidget(control)
        self.navigation.button(0).setChecked(True)
        self.navigation.idClicked.connect(self.pages.setCurrentIndex)
        menu.addStretch()
        return sidebar

    def general_page(self):
        page = QWidget()
        fields = QVBoxLayout(page)
        fields.setContentsMargins(0, 10, 2, 0)
        fields.setSpacing(14)
        self.drop = DropZone()
        self.drop.picked.connect(self.set_video)
        fields.addWidget(self.drop)

        self.name = QLineEdit()
        self.name.setPlaceholderText(tr("Nombre en la Biblioteca", "Name in the library"))
        caption_name = caption(tr("NOMBRE DEL SPRAY", "SPRAY NAME"))
        caption_name.setBuddy(self.name)
        fields.addWidget(self.stack(caption_name, self.name))

        volume = QHBoxLayout()
        volume_label = caption(tr("VOLUMEN DEL SPRAY", "SPRAY VOLUME"))
        self.gain = QSlider(Qt.Orientation.Horizontal)
        self.gain.setRange(0, MAX_GAIN_DB)
        self.gain.setPageStep(6)
        volume_label.setBuddy(self.gain)
        self.gain.setAccessibleName(tr("Aumento de volumen del spray en dB", "Spray volume boost in dB"))
        self.gain_value = caption("+0 dB", "muted")
        self.gain_value.setMinimumWidth(48)
        self.gain.valueChanged.connect(self.update_gain)
        volume.addWidget(volume_label)
        volume.addWidget(self.gain, 1)
        volume.addWidget(self.gain_value)
        fields.addLayout(volume)

        options = QHBoxLayout()
        options.setSpacing(14)
        self.resolution = QComboBox()
        self.resolution.addItem(tr("Automático", "Automatic"), True)
        self.resolution.addItem("Manual", False)
        self.width_choice = QComboBox()
        self.height_choice = QComboBox()
        for control in (self.width_choice, self.height_choice):
            for size in TEXTURE_SIZES:
                control.addItem(str(size), size)
            control.setCurrentIndex(1)
        self.framing = QComboBox()
        self.framing.addItem(tr("Encajar", "Fit"), "fit")
        self.framing.addItem(tr("Llenar (recortar)", "Fill (crop)"), "fill")
        self.framing.addItem(tr("Recorte cuadrado", "Square crop"), "square")
        self.fps = QSpinBox()
        self.fps.setRange(1, 60)
        self.fps.setValue(30)
        self.fps.setFixedWidth(64)
        for control in (self.resolution, self.width_choice, self.height_choice, self.framing):
            control.currentIndexChanged.connect(self.update_dimensions)
        self.fps.valueChanged.connect(self.update_dimensions)
        self.width_label = caption(tr("LADO MAYOR", "LONG EDGE"))
        for label, control in ((caption(tr("FORMATO", "FORMAT")), self.resolution), (self.width_label, self.width_choice),
                               (caption(tr("ALTO", "HEIGHT")), self.height_choice), (caption(tr("AJUSTE", "FRAMING")), self.framing),
                               (caption("FPS"), self.fps)):
            label.setBuddy(control)
            field = self.stack(label, control)
            if control is self.height_choice:
                self.height_field = field
            options.addWidget(field, int(control is not self.fps))
        fields.addLayout(options)
        self.output_dimensions = caption("", "muted")
        fields.addWidget(self.output_dimensions)
        self.open_crop = button(tr("Encuadrar en Vista previa", "Adjust framing in Preview"), self.open_crop_editor)
        fields.addWidget(self.open_crop, alignment=Qt.AlignmentFlag.AlignLeft)
        fields.addStretch()
        return page

    def visual_page(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(0, 10, 2, 0)
        layout.setSpacing(16)
        layout.addWidget(self.preview)
        edit = QVBoxLayout()
        edit.setSpacing(8)
        edit.addWidget(caption(tr("TRAMO DEL VIDEO", "VIDEO RANGE")))
        times = QHBoxLayout()
        self.clip_start = self.time_field()
        self.clip_end = self.time_field()
        self.clip_end.setSpecialValueText(tr("Final del video", "End of video"))
        for control, name, action in ((self.clip_start, tr("INICIO", "START"), tr("Marcar inicio", "Mark start")),
                                      (self.clip_end, tr("FIN", "END"), tr("Marcar fin", "Mark end"))):
            label = caption(name)
            label.setBuddy(control)
            column = QVBoxLayout()
            column.setSpacing(4)
            column.addWidget(label)
            column.addWidget(control)
            column.addWidget(button(action, lambda _, field=control: self.mark_time(field)))
            times.addLayout(column, 1)
        edit.addLayout(times)

        self.scrub = QSlider(Qt.Orientation.Horizontal)
        self.scrub.setAccessibleName(tr("Posición de reproducción", "Playback position"))
        self.scrub.setRange(0, 0)
        self.scrub.setEnabled(False)
        self.scrub.setTracking(False)
        self.scrub.valueChanged.connect(self.preview.request_seek)
        self.scrub.sliderMoved.connect(self.show_playhead_time)
        self.preview.player.seekableChanged.connect(self.scrub.setEnabled)
        self.playhead = caption("0.00 s", "muted")
        timeline = QHBoxLayout()
        timeline.addWidget(self.scrub, 1)
        timeline.addWidget(self.playhead)
        edit.addLayout(timeline)

        self.cover_time = self.time_field()
        self.cover_time.setMinimum(-0.01)
        self.cover_time.setSpecialValueText(tr("Primer fotograma", "First frame"))
        self.cover_time.setValue(-0.01)
        cover_label = caption(tr("MINIATURA", "THUMBNAIL"))
        cover_label.setBuddy(self.cover_time)
        edit.addWidget(cover_label)
        cover = QHBoxLayout()
        cover.addWidget(self.cover_time, 1)
        cover.addWidget(button(tr("Usar fotograma actual", "Use current frame"), lambda: self.mark_time(self.cover_time)))
        edit.addLayout(cover)

        self.mode = QComboBox()
        self.mode.addItem(tr("Una vez y quitar el spray", "Play once and remove spray"), "once")
        self.mode.addItem(tr("Una vez y dejar el último fotograma", "Play once and keep last frame"), "keep")
        self.mode.addItem(tr("Repetir en bucle", "Loop"), "loop")
        mode_label = caption(tr("REPRODUCCIÓN PREDETERMINADA", "DEFAULT PLAYBACK MODE"))
        self.mode.setToolTip(tr("Se puede cambiar en la biblioteca del juego. Los tres modos se incluyen en el VPK.", "Change this in the in-game library. All three modes are supported."))
        mode_label.setBuddy(self.mode)
        edit.addWidget(self.stack(mode_label, self.mode))
        options = QHBoxLayout()
        self.silent = QCheckBox(tr("Exportar sin audio", "Export without audio"))
        self.compress = QCheckBox(tr("Comprimir VTF", "Compress VTF"))
        self.compress.setChecked(True)
        self.compress.setToolTip(tr("Comprime las animaciones de 256 y 512 px. Desmarca para usar RGBA8888.", "Compress animations at 256 and 512 px. Uncheck to use RGBA8888."))
        options.addWidget(self.silent)
        options.addWidget(self.compress)
        edit.addLayout(options)

        swatch_row = QHBoxLayout()
        swatch_row.addWidget(button(tr("Cambiar color", "Change color"), self.select_color))
        self.swatch = QLabel()
        self.swatch.setFixedSize(30, 30)
        self.swatch.setStyleSheet(f"background: {self.accent}; border: 1px solid #666;")
        swatch_row.addWidget(self.swatch)
        swatch_row.addStretch()
        edit.addLayout(swatch_row)
        edit.addStretch()
        for control in (self.clip_start, self.clip_end, self.cover_time):
            control.valueChanged.connect(self.update_clip)
        self.silent.toggled.connect(self.update_clip)
        self.compress.toggled.connect(self.update_dimensions)
        self.mode.currentIndexChanged.connect(self.update_clip)
        layout.addLayout(edit, 1)
        return page

    def time_field(self):
        field = QDoubleSpinBox()
        field.setDecimals(2)
        field.setRange(0, 86400)
        field.setSingleStep(0.1)
        field.setSuffix(" s")
        return field

    def mark_time(self, field):
        if not self.preview.playing_video:
            self.status.setText(tr("Reproduce el video y elige un momento de la vista previa.", "Play the video and choose a point in the preview."))
            return
        pending = self.preview.pending_seek
        position = (pending if pending is not None else self.preview.player.position()) / 1000
        if field is self.cover_time:
            end = self.clip_end_time()
            if end is not None:
                position = min(position, max(self.clip_start.value(), end - 0.01))
        field.setValue(position)

    def set_duration(self, seconds):
        limit = max(0.01, seconds)
        for control in (self.clip_start, self.clip_end, self.cover_time):
            with QSignalBlocker(control):
                control.setMaximum(limit)
        with QSignalBlocker(self.scrub):
            self.scrub.setMaximum(round(seconds * 1000))
        self.update_clip()

    def update_playhead(self, milliseconds):
        if self.scrub.isSliderDown():
            return
        with QSignalBlocker(self.scrub):
            self.scrub.setValue(milliseconds)
        self.show_playhead_time(milliseconds)

    def show_playhead_time(self, milliseconds):
        self.playhead.setText(f"{milliseconds / 1000:.2f} s")

    def clip_end_time(self):
        return self.clip_end.value() or self.preview.source_seconds or None

    def update_clip(self, *_):
        start, end = self.clip_start.value(), self.clip_end_time()
        self.preview.set_range(start, end if end is None or end > start else None,
                               self.silent.isChecked())
        self.update_dimensions()

    def select_color(self):
        color = QColorDialog.getColor(QColor(self.accent), self, tr("Color de la interfaz", "Interface color"))
        if color.isValid():
            self.accent = color.name()
            self.swatch.setStyleSheet(f"background: {self.accent}; border: 1px solid #666;")
            QApplication.instance().setStyleSheet(stylesheet(self.accent))

    def routes_page(self):
        page = QWidget()
        fields = QVBoxLayout(page)
        fields.setContentsMargins(0, 10, 2, 0)
        fields.setSpacing(14)
        self.audio = self.path_field(fields, tr("AUDIO EXTERNO", "EXTERNAL AUDIO"), "", tr("Usar el audio del video", "Use video audio"),
                                     lambda: self.select_file(tr("Elegir audio", "Choose audio"), tr("Audio (*.wav *.mp3 *.ogg *.m4a *.flac);;Todos (*)", "Audio (*.wav *.mp3 *.ogg *.m4a *.flac);;All files (*)")))
        game = find_game()
        self.game = self.path_field(fields, "LEFT 4 DEAD 2", str(game) if game else "", tr("Carpeta del juego", "Game folder"),
                                    lambda: QFileDialog.getExistingDirectory(self, tr("Carpeta de Left 4 Dead 2", "Left 4 Dead 2 folder")))
        ffmpeg = find_ffmpeg()
        self.ffmpeg = self.path_field(fields, "FFMPEG", str(ffmpeg) if ffmpeg else "", tr("Detectar o descargar", "Detect or download"),
                                      lambda: self.select_file(tr("Elegir FFmpeg", "Choose FFmpeg"), tr("Ejecutable (*.exe)", "Executable (*.exe)")))
        refresh_preview = QTimer(self)
        refresh_preview.setSingleShot(True)
        refresh_preview.setInterval(350)
        refresh_preview.timeout.connect(self.update_preview)
        self.ffmpeg.textChanged.connect(lambda _: refresh_preview.start())
        self.audio.textChanged.connect(lambda _: refresh_preview.start())
        fields.addStretch()
        return page

    def social_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 10, 2, 0)
        layout.setSpacing(14)
        layout.addWidget(caption(tr("Enlaces de Astolfo-Lock", "Astolfo-Lock links"), "heading"))
        links = QHBoxLayout()
        links.setSpacing(8)
        for label, address in (
            ("Steam", "https://steamcommunity.com/profiles/76561198980284670/"),
            ("YouTube", "https://www.youtube.com/@Astolfo-Lock"),
            ("GitHub", "https://github.com/Astolfo-Lock"),
        ):
            url = QUrl(address)
            control = button(label, lambda _, target=url: QDesktopServices.openUrl(target))
            control.setToolTip(address)
            links.addWidget(control)
        links.addStretch()
        layout.addLayout(links)
        layout.addStretch()
        return page

    def footer(self):
        footer = QWidget()
        bottom = QVBoxLayout(footer)
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(8)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        bottom.addWidget(self.progress)
        self.status = caption(tr("Listo para convertir", "Ready to convert"), "muted")
        self.status.setWordWrap(True)
        bottom.addWidget(self.status)
        actions = QHBoxLayout()
        actions.setSpacing(8)
        actions.addWidget(button(tr("Carpeta de sprays", "Spray folder"), self.open_exports))
        actions.addStretch()
        self.export = button(tr("Crear VPK", "Create VPK"), lambda: self.start(False))
        self.install = button(tr("Crear e instalar", "Create and install"), lambda: self.start(True), "primary")
        actions.addWidget(self.export)
        actions.addWidget(self.install)
        bottom.addLayout(actions)
        return footer

    @staticmethod
    def stack(label, widget):
        wrapper = QWidget()
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        layout.addWidget(label)
        layout.addWidget(widget)
        return wrapper

    def select_file(self, title, filters):
        return QFileDialog.getOpenFileName(self, title, "", filters)[0]

    def path_field(self, layout, label, value, placeholder, browse):
        row = QWidget()
        controls = QHBoxLayout(row)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(7)
        entry = QLineEdit(value)
        entry.setPlaceholderText(placeholder)
        controls.addWidget(entry, 1)

        def choose():
            if value := browse():
                entry.setText(value)

        controls.addWidget(button(tr("ELEGIR", "BROWSE"), choose))
        name = caption(label)
        name.setBuddy(entry)
        layout.addWidget(self.stack(name, row))
        return entry

    def set_video(self, path):
        previous = Path(self.drop.path).stem
        if path != self.drop.path:
            for control, value in ((self.clip_start, 0), (self.clip_end, 0), (self.cover_time, -0.01)):
                with QSignalBlocker(control):
                    control.setMaximum(86400)
                    control.setValue(value)
            with QSignalBlocker(self.scrub):
                self.scrub.setRange(0, 0)
        if not self.name.text().strip() or self.name.text() == previous:
            self.name.setText(Path(path).stem)
            self.name.setCursorPosition(0)
        self.drop.show_file(path)
        self.update_preview()
        self.update_clip()

    def update_preview(self):
        if self.drop.path:
            self.preview.update_source(self.ffmpeg.text().strip(), self.drop.path,
                                       self.audio.text().strip())

    def page_changed(self, index):
        if self.pages.widget(index) is self.visual:
            self.update_preview()
        else:
            self.preview.suspend()

    def update_dimensions(self):
        automatic = self.resolution.currentData()
        width = self.width_choice.currentData()
        framing = self.framing.currentData()
        square = framing == "square"
        self.height_field.setVisible(not automatic and not square)
        self.resolution.setEnabled(not square)
        self.open_crop.setVisible(square)
        if square:
            self.width_label.setText(tr("TAMAÑO", "SIZE"))
            size = (width, width)
            description = f"{width} × {width} px"
        elif automatic and self.preview.aspect is None:
            self.width_label.setText(tr("LADO MAYOR", "LONG EDGE"))
            size = (width, width)
            description = tr(f"lado mayor de {width} px (automático)", f"long edge of {width} px (automatic)")
        else:
            self.width_label.setText(tr("LADO MAYOR", "LONG EDGE") if automatic else tr("ANCHO", "WIDTH"))
            size = (automatic_dimensions(width, self.preview.aspect) if automatic
                    else (width, self.height_choice.currentData()))
            description = f"{size[0]} × {size[1]} px"
        summary = tr(f"Salida · {description} · {self.fps.value()} FPS", f"Output · {description} · {self.fps.value()} FPS")
        end, start = self.clip_end_time(), self.clip_start.value()
        if end is not None and end > start and (not automatic or square or self.preview.aspect is not None):
            weight = estimated_package_bytes(size, self.fps.value(), end - start,
                                             self.silent.isChecked(), self.mode.currentData(),
                                             compress=self.compress.isChecked())
            summary += f" · ≈ {weight / 1024**2:.1f} MiB"
        self.output_dimensions.setText(summary)
        self.preview.dimensions.setText(summary)
        self.preview.set_framing(size, framing == "fill", square)

    def open_crop_editor(self):
        self.preview.editing_crop = True
        self.preview.update_crop_editor()
        self.navigation.button(1).setChecked(True)
        self.pages.setCurrentWidget(self.visual)

    def update_gain(self, gain_db):
        self.gain_value.setText(f"+{gain_db} dB")
        self.preview.set_gain(gain_db)

    def open_exports(self):
        try:
            EXPORTS.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(EXPORTS)))
        except OSError as error:
            QMessageBox.warning(self, tr("Carpeta de sprays", "Spray folder"), str(error))

    def start(self, install):
        video, label = self.drop.path, self.name.text().strip()
        if not video or not label:
            self.status.setText(tr("Elige un video y escribe el nombre del spray.", "Choose a video and enter a spray name."))
            return
        ffmpeg = self.ffmpeg.text().strip()
        if not ffmpeg and QMessageBox.question(
                self, tr("Preparar FFmpeg", "Set up FFmpeg"), tr("¿Descargar FFmpeg a la carpeta del conversor?", "Download FFmpeg to the converter folder?")) != QMessageBox.StandardButton.Yes:
            return
        audio = self.audio.text().strip()
        cover = self.cover_time.value()
        try:
            clip = ClipOptions(start=self.clip_start.value(), end=self.clip_end_time(),
                               cover=cover if cover >= 0 else None, silent=self.silent.isChecked(),
                               mode=self.mode.currentData(), compress=self.compress.isChecked())
        except ValueError as error:
            self.status.setText(str(error))
            return
        framing = self.framing.currentData()
        square_crop = self.preview.image.selection if framing == "square" else None
        automatic = self.resolution.currentData() and square_crop is None
        width = self.width_choice.currentData()
        size = width if automatic or square_crop is not None else (width, self.height_choice.currentData())
        arguments = (Path(video), Path(audio) if audio else None, label, size,
                     self.fps.value(), Path(self.game.text().strip()))
        job = ConversionJob(arguments, ffmpeg, install, self, automatic=automatic,
                            crop=framing == "fill", square_crop=square_crop, gain_db=self.gain.value(),
                            clip=clip)
        self.start_job(job, tr("Preparando la conversión…", "Preparing conversion…") if ffmpeg else tr("Descargando FFmpeg…", "Downloading FFmpeg…"))

    def start_job(self, job, status):
        self.preview.suspend()
        self.pages.setEnabled(False)
        self.language_picker.setEnabled(False)
        self.export.setEnabled(False)
        self.install.setEnabled(False)
        self.progress.setRange(0, 0)
        self.status.setText(status)
        self.job = job
        self.job.progress.connect(self.status.setText)
        self.job.ffmpeg_ready.connect(self.ffmpeg.setText)
        self.job.done.connect(self.status.setText)
        self.job.failed.connect(self.show_error)
        self.job.finished.connect(self.job_finished)
        self.job.start()

    def show_error(self, message):
        self.status.setText(tr("La operación quedó pendiente.", "The operation could not be completed."))
        QMessageBox.warning(self, tr("Conversor A.S.S.", "A.S.S. Converter"), message)

    def job_finished(self):
        self.pages.setEnabled(True)
        self.language_picker.setEnabled(True)
        self.export.setEnabled(True)
        self.install.setEnabled(True)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.job.deleteLater()
        self.job = None

    def closeEvent(self, event):
        if self.job and self.job.isRunning():
            self.status.setText(tr("Espera a que termine la conversión antes de cerrar.", "Wait for conversion to finish before closing."))
            event.ignore()
            return
        self.preview.stop()
        super().closeEvent(event)


def create_application():
    app = QApplication(sys.argv[:1])
    app.setStyle("Fusion")
    palette = app.palette()
    for role, color in {
        QPalette.ColorRole.Window: "#191919", QPalette.ColorRole.WindowText: "#f0eeee",
        QPalette.ColorRole.Base: "#222", QPalette.ColorRole.Text: "#f0eeee",
        QPalette.ColorRole.Button: "#272525", QPalette.ColorRole.ButtonText: "#f0eeee",
        QPalette.ColorRole.Highlight: "#5d3535", QPalette.ColorRole.HighlightedText: "#fff",
    }.items():
        palette.setColor(role, QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(stylesheet(ACCENT))
    return app


def main():
    app = create_application()
    window = Converter(sys.argv[1] if len(sys.argv) > 1 else "")
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
