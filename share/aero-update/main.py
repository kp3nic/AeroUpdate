#!/usr/bin/env python3
"""Aero Update: a Windows 7 themed Linux updater (PyQt6, KDE Plasma)."""

import os
import platform
import re
import shutil
import signal
import sys

from PyQt6.QtCore import (QEasingCurve, QProcess, QRect, QRectF, Qt, QTimer, QUrl,
                          QVariantAnimation)
from PyQt6.QtGui import QColor, QFont, QFontDatabase, QFontInfo, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PyQt6.QtWidgets import QAbstractButton, QApplication, QWidget

BASE_DIR = os.path.expanduser("/usr/share/aero-update")
VIDEO_PATH = os.path.join(BASE_DIR, "video", "windows-vista-aero.mp4")
LOGO_PATH = os.path.join(BASE_DIR, "image", "windows-vista.png")
MUSIC_PATH = os.path.join(BASE_DIR, "audio", "WindowsUpdate.mp3")
APP_ICO = os.path.join(BASE_DIR, "icon", "win7update.png")

SIZE = 600
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


# Windows 7 uses Segoe UI; similar fonts are tried in order if it is missing.
FONT_FAMILIES = ["Segoe UI", "Selawik", "Open Sans", "Noto Sans"]


def apply_windows7_font(app):
    # If not installed system-wide, load it from the user's font folder.
    if "Segoe UI" not in QFontDatabase.families():
        folder = os.path.expanduser("~/.local/share/fonts")
        for root, _dirs, files in os.walk(folder):
            for name in files:
                if name.lower().startswith(("segoeui", "selawk")):
                    QFontDatabase.addApplicationFont(os.path.join(root, name))
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPointSize(10)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    app.setFont(font)
    print(f"Font in use: {QFontInfo(font).family()}", file=sys.stderr)


def detect_distro():
    try:
        info = platform.freedesktop_os_release()
    except OSError:
        info = {}
    distro_id = info.get("ID", "").lower()
    names = [distro_id] + info.get("ID_LIKE", "").lower().split()
    # CachyOS is Arch-based, so check it first.
    if "cachyos" in distro_id or "cachyos" in info.get("NAME", "").lower():
        return "cachyos"
    for name in ("fedora", "debian", "ubuntu", "arch", "opensuse", "gentoo"):
        if any(n == name or n.startswith(name + "-") for n in names):
            return "debian" if name == "ubuntu" else name
    return "arch" if shutil.which("pacman") else None


def build_update_steps(distro):
    """Return a list of (label, argv, needs_root) tuples."""
    steps = []
    if distro == "debian":
        steps.append(("Debian", ["sh", "-c",
            "export DEBIAN_FRONTEND=noninteractive; apt-get update && "
            "apt-get -y -o Dpkg::Options::=--force-confdef "
            "-o Dpkg::Options::=--force-confold upgrade"], True))
    elif distro == "fedora":
        steps.append(("Fedora", ["dnf", "-y", "upgrade"], True))
    elif distro in ("arch", "cachyos"):
        label = "CachyOS" if distro == "cachyos" else "Arch Linux"
        steps.append((label, ["pacman", "-Syu", "--noconfirm"], True))
    elif distro == "opensuse":
        try:
            os_id = platform.freedesktop_os_release().get("ID", "")
        except OSError:
            os_id = ""
        # Tumbleweed/Slowroll require "dup" instead of "update".
        action = "dup" if ("tumbleweed" in os_id or "slowroll" in os_id) else "update"
        steps.append(("openSUSE", ["sh", "-c",
            f"zypper --non-interactive refresh && zypper --non-interactive {action}"], True))
    elif distro == "gentoo":
        steps.append(("Gentoo", ["sh", "-c", "emaint -a sync && emerge -u @world"], True))

    if shutil.which("flatpak"):
        steps.append(("Flatpak", ["flatpak", "update", "-y", "--noninteractive"], False))
    if shutil.which("snap"):
        steps.append(("Snap", ["snap", "refresh"], True))
    return steps


def draw_glass(p, window, rect, state="normal", dark=False):
    """Draw Aero glass over a blurred copy of the video frame behind it."""
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    local = QRectF(rect)
    path = QPainterPath()
    path.addRoundedRect(local.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
    p.setClipPath(path)

    if window.blurred is not None:
        # rect is relative to the painted widget; the source area is relative to the window.
        device = p.device()
        origin = device.pos() if isinstance(device, QWidget) and device is not window else None
        src = QRectF(local.translated(origin.x(), origin.y()) if origin else local)
        k = window.blurred.width() / SIZE
        p.drawPixmap(local, window.blurred,
                     QRectF(src.x() * k, src.y() * k, src.width() * k, src.height() * k))

    if dark:
        colors = [(9, 25, 40, 215), (13, 36, 56, 205), (20, 58, 88, 215)]
    elif state == "pressed":
        colors = [(14, 66, 102, 170), (28, 122, 168, 140), (86, 198, 232, 160)]
    elif state == "hover":
        colors = [(130, 196, 230, 170), (60, 160, 210, 140), (150, 232, 255, 175)]
    else:
        colors = [(100, 156, 196, 150), (40, 120, 168, 130), (110, 200, 232, 145)]
    grad = QLinearGradient(local.topLeft(), local.bottomLeft())
    for stop, rgba in zip((0.0, 0.55, 1.0), colors):
        grad.setColorAt(stop, QColor(*rgba))
    p.fillRect(local, grad)
    gloss = 20 if dark else (30 if state == "pressed" else 75 if state == "hover" else 55)
    p.fillRect(QRectF(local.x(), local.y(), local.width(), local.height() * 0.5),
               QColor(255, 255, 255, gloss))

    p.setClipping(False)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(200, 240, 255, 235 if state == "hover" else 190), 1))
    p.drawPath(path)
    p.restore()


def draw_text(p, rect, text, size, bold=False, color="#ffffff", shadow=True, wrap=False):
    font = QFont(p.font())
    font.setPointSize(size)
    font.setBold(bold)
    p.setFont(font)
    flags = Qt.AlignmentFlag.AlignCenter.value
    if wrap:
        flags |= Qt.TextFlag.TextWordWrap.value
        rect = rect.adjusted(8, 0, -8, 0)
    else:
        text = p.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, rect.width() - 16)
    if shadow:
        p.setPen(QColor("#071824"))
        p.drawText(rect.translated(0, 1), flags, text)
    p.setPen(QColor(color))
    p.drawText(rect, flags, text)


class AeroButton(QAbstractButton):
    def __init__(self, text, window, cx, cy, w, h):
        super().__init__(window)
        self.window_ref = window
        self.opacity = 1.0
        self.setText(text)
        self.setGeometry(cx - w // 2, cy - h // 2, w, h)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setOpacity(self.opacity)
        state = "pressed" if self.isDown() else "hover" if self.underMouse() else "normal"
        draw_glass(p, self.window_ref, self.rect(), state)
        offset = 1 if self.isDown() else 0
        draw_text(p, self.rect().translated(0, offset), self.text(), 11)


class UpdateWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Aero Update")
        self.setFixedSize(SIZE, SIZE)

        self.frame = None
        self.blurred = None
        self.title = "Welcome to Aero Update."
        self.status = ""
        self.toast = ""
        self.prompt = False
        self.logo_opacity = 0.0
        self.title_opacity = 0.0
        self.proc = None
        self.steps = []
        self.label = ""
        self.ok, self.failed = [], []
        self.buffer = b""

        logo = QPixmap(LOGO_PATH)
        self.logo = QPixmap()
        if not logo.isNull():
            self.setWindowIcon(QIcon(APP_ICO))
            self.logo = logo.scaled(130, 130, Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)

        self.start_btn = AeroButton("Start update", self, 300, 375, 210, 44)
        self.start_btn.opacity = 0.0
        self.start_btn.setEnabled(False)
        self.start_btn.clicked.connect(self.start_update)
        self.yes_btn = AeroButton("Yes, close", self, 225, 534, 134, 32)
        self.no_btn = AeroButton("No, keep open", self, 375, 534, 134, 32)
        self.yes_btn.clicked.connect(self.close)
        self.no_btn.clicked.connect(lambda: self.show_prompt(False))
        self.show_prompt(False)

        self.toast_timer = QTimer(self, singleShot=True)
        self.toast_timer.timeout.connect(lambda: self.set_toast(""))

        self.init_media()
        QTimer.singleShot(400, self.intro_logo)

    # ---------- Video and music (files are only read) ----------
    def init_media(self):
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.on_frame)
        self.video = QMediaPlayer(self)
        self.video.setVideoSink(self.sink)
        self.video.setLoops(QMediaPlayer.Loops.Infinite.value)
        self.music = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.music.setAudioOutput(self.audio)
        for player, path in ((self.video, VIDEO_PATH), (self.music, MUSIC_PATH)):
            player.errorOccurred.connect(
                lambda _e, msg, path=path: print(f"Media error in {path}: {msg}", file=sys.stderr))
            if os.path.isfile(path):
                player.setSource(QUrl.fromLocalFile(path))
                player.play()
            else:
                print(f"File not found: {path}", file=sys.stderr)

    def on_frame(self, video_frame):
        image = video_frame.toImage()
        if image.isNull():
            return
        image = image.scaled(SIZE, SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                             Qt.TransformationMode.SmoothTransformation)
        image = image.copy((image.width() - SIZE) // 2, (image.height() - SIZE) // 2, SIZE, SIZE)
        self.frame = QPixmap.fromImage(image)
        # Downscaling and upscaling gives a cheap, smooth blur.
        self.blurred = self.frame.scaled(50, 50, Qt.AspectRatioMode.IgnoreAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation)
        self.update()

    # ---------- Intro animation ----------
    def animate(self, setter, done=None, ms=950):
        anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=ms)
        anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        anim.valueChanged.connect(setter)
        if done:
            anim.finished.connect(done)
        anim.start(QVariantAnimation.DeletionPolicy.DeleteWhenStopped)

    def intro_logo(self):
        def set_logo(v):
            self.logo_opacity = v
            self.update()

        def set_title(v):
            self.title_opacity = v
            self.update()

        def set_button(v):
            self.start_btn.opacity = v
            self.start_btn.update()

        self.animate(set_logo, lambda: self.animate(set_title, lambda: self.animate(
            set_button, lambda: self.start_btn.setEnabled(True))))

    # ---------- Painting ----------
    def paintEvent(self, _event):
        p = QPainter(self)
        if self.frame is None:
            p.fillRect(self.rect(), QColor(20, 35, 32))
        else:
            p.drawPixmap(0, 0, self.frame)

        p.setOpacity(self.logo_opacity)
        if not self.logo.isNull():
            p.drawPixmap(300 - self.logo.width() // 2, 175 - self.logo.height() // 2, self.logo)
        p.setOpacity(self.title_opacity)
        draw_text(p, QRect(20, 300, 560, 30), self.title, 16)
        p.setOpacity(1.0)

        if self.status:
            rect = QRect(40, 417, 520, 30)
            draw_glass(p, self, rect, dark=True)
            draw_text(p, rect, self.status, 10)
        if self.toast:
            rect = QRect(70, 28, 460, 56)
            draw_glass(p, self, rect)
            draw_text(p, rect, self.toast, 10, wrap=True)
        if self.prompt:
            draw_glass(p, self, QRect(90, 458, 420, 108))
            draw_text(p, QRect(90, 472, 420, 28), "Close Aero Update?", 10)

    def set_status(self, text):
        self.status = text
        self.update()

    def set_toast(self, text):
        self.toast = text
        self.update()

    def show_prompt(self, visible):
        self.prompt = visible
        self.yes_btn.setVisible(visible)
        self.no_btn.setVisible(visible)
        self.update()

    # ---------- Update ----------
    def start_update(self):
        self.show_prompt(False)
        self.set_toast("")
        self.steps = build_update_steps(detect_distro())
        self.ok, self.failed = [], []
        if not self.steps:
            self.title = "Unsupported Linux distribution."
            self.set_status("Supported: Fedora, Debian, Ubuntu, Arch, CachyOS, openSUSE, Gentoo")
            return
        self.start_btn.setEnabled(False)
        self.start_btn.setText("Updating...")
        self.next_step()

    def next_step(self):
        if not self.steps:
            self.finish_update()
            return
        self.label, cmd, needs_root = self.steps.pop(0)
        self.title = f"Updating {self.label}..."
        self.set_status(f"Running {self.label} update...")

        if needs_root and os.geteuid() != 0:
            if not shutil.which("pkexec"):
                self.failed.append(f"{self.label} (pkexec was not found)")
                self.next_step()
                return
            cmd = ["pkexec"] + cmd

        self.used_pkexec = cmd[0] == "pkexec"
        self.buffer = b""
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read_output)
        self.proc.finished.connect(self.step_finished)
        self.proc.errorOccurred.connect(self.step_error)
        self.proc.start(cmd[0], cmd[1:])
        if self.proc is not None:
            self.proc.closeWriteChannel()  # Do not hang if a command waits for input.

    def read_output(self):
        self.buffer += bytes(self.proc.readAllStandardOutput())
        # Progress bars use \r instead of newlines.
        *lines, self.buffer = re.split(rb"[\r\n]", self.buffer)
        for raw in reversed(lines):
            text = ANSI.sub("", raw.decode("utf-8", "replace")).strip()
            if text:
                self.set_status(f"[{self.label}] {text}")
                break

    def step_finished(self, code, exit_status):
        normal = exit_status == QProcess.ExitStatus.NormalExit
        if normal and code == 0:
            self.ok.append(self.label)
        elif normal and self.used_pkexec and code in (126, 127):
            # Authorization refused: cancel all remaining steps.
            self.cancel_update()
            return
        else:
            self.failed.append(f"{self.label} (exit code {code})")
        self.release_process()

    def cancel_update(self):
        self.steps.clear()
        self.proc.deleteLater()
        self.proc = None
        self.title = "Update cancelled."
        self.set_status("Authorization denied. Update cancelled.")
        self.start_btn.setText("Start update")
        self.start_btn.setEnabled(True)

    def step_error(self, error):
        # "finished" is not emitted if the process fails to start.
        if error == QProcess.ProcessError.FailedToStart:
            self.failed.append(f"{self.label} (could not start)")
            self.release_process()

    def release_process(self):
        self.proc.deleteLater()
        self.proc = None
        QTimer.singleShot(0, self.next_step)

    def finish_update(self):
        if not self.failed:
            msg = f"Updated: {', '.join(self.ok)}."
            self.title = "Update complete."
        elif self.ok:
            msg = f"Updated: {', '.join(self.ok)} | Failed: {', '.join(self.failed)}"
            self.title = "Update finished with warnings."
        else:
            msg = f"Update failed: {', '.join(self.failed)}"
            self.title = "Update failed."
        self.set_status(msg)
        if shutil.which("notify-send"):
            QProcess.startDetached("notify-send", ["-a", "Aero Update", "Aero Update", msg])
        self.set_toast(msg)
        self.toast_timer.start(6000)
        self.start_btn.setText("Start update")
        self.start_btn.setEnabled(True)
        self.show_prompt(True)

    def closeEvent(self, event):
        # Interrupting a package transaction can break the system.
        if self.proc is not None or self.steps:
            self.set_toast("Update in progress. Please wait until it finishes.")
            self.toast_timer.start(4000)
            event.ignore()
            return
        self.video.stop()
        self.music.stop()
        event.accept()


def main():
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Do not let Ctrl+C interrupt an update.
    app = QApplication(sys.argv)
    app.setApplicationName("Aero Update")
    app.setDesktopFileName("windows7-update")
    apply_windows7_font(app)
    window = UpdateWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
