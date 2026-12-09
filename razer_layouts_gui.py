#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Trent Hardesty
# SPDX-License-Identifier: GPL-3.0-or-later

"""Razer Layouts — clickable per-key layout picker for Razer 6x16 matrix keyboards.

Single-file PyQt6 app. Layout definitions, animation metadata and the paint
helper are imported from razer_layouts.py so there is exactly one source of truth.
"""
import importlib.machinery
import importlib.util
import os
import shutil
import sys
import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap, QCursor, QPalette
from PyQt6.QtWidgets import (QApplication, QCheckBox, QFrame, QGridLayout, QHBoxLayout,
                             QLabel, QMainWindow, QMenu, QPushButton, QScrollArea,
                             QSlider, QSystemTrayIcon, QVBoxLayout, QWidget)

def polychromatic_running():
    """Polychromatic re-applies its own effects, so it fights us for the mouse."""
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            with open(f"/proc/{pid}/comm") as fh:
                if "polychromatic" in fh.read():
                    return True
        except OSError:
            continue
    return False


def _find_engine():
    """Locate razer_layouts.py: sibling of this file first, then PATH/install dir."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "razer_layouts.py"),
                 os.path.expanduser("~/.local/bin/razer-layouts"),
                 shutil.which("razer-layouts")):
        if cand and os.path.exists(cand):
            return cand
    sys.exit("razer_layouts.py not found next to the GUI -- reinstall or run from the repo")


SCRIPT = _find_engine()
# One animator per session. Two copies means two processes writing frames to the
# same 96-LED framebuffer and fighting over it, so a second launch hands off to
# the first instead of starting another.
#
# The path must be ABSOLUTE: QLocalServer resolves a bare name against $TMPDIR,
# so two processes with different TMPDIR values (a tool wrapper, a container, a
# scratch dir) would each listen in a different place and neither would see the
# other. XDG_RUNTIME_DIR is per-user and stable for the whole session.
RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
SOCKET = os.path.join(RUNTIME_DIR, f"razer-layouts-gui-{os.getuid()}")

ANIM_MS = 100      # frame interval for previews and the keyboard
HOVER_MS = 45      # faster interval while a card is hovered
HOVER_SPEED = 6.0  # how much hovering fast-forwards a preview


def load_layouts_module():
    loader = importlib.machinery.SourceFileLoader("razer_layouts", SCRIPT)
    spec = importlib.util.spec_from_loader("razer_layouts", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


RL = load_layouts_module()
ROWS, COLS = RL.ROWS, RL.COLS


def preview_pixmap(fn, t=0.0, cell=11, gap=2):
    """Render one 6x16 frame. QPainter rather than per-pixel writes so it stays
    cheap enough to redraw every animated card at 10 fps."""
    w = COLS * cell + (COLS - 1) * gap
    h = ROWS * cell + (ROWS - 1) * gap
    img = QImage(w, h, QImage.Format.Format_RGB32)
    img.fill(QColor(0, 0, 0))
    p = QPainter(img)
    p.setPen(Qt.PenStyle.NoPen)
    for r in range(ROWS):
        y = r * (cell + gap)
        for c in range(COLS):
            col = fn(r, c, t)
            p.setBrush(QColor(*[max(0, min(255, int(v))) for v in col]))
            p.drawRect(c * (cell + gap), y, cell, cell)
    p.end()
    return QPixmap.fromImage(img)


def accent_colors(widget):
    """Accent + a translucent version of it, from the active palette."""
    c = widget.palette().color(QPalette.ColorRole.Highlight)
    return (f"rgb({c.red()},{c.green()},{c.blue()})",
            f"rgba({c.red()},{c.green()},{c.blue()},48)")


class Card(QFrame):
    """A clickable layout preview with its own animate switch."""

    W, H = 204, 202

    def __init__(self, key, name, desc, fn, animated, always, on_pick, on_anim,
                 on_hover, parent=None):
        super().__init__(parent)
        self.key, self.fn = key, fn
        self.on_pick, self.on_anim, self.on_hover = on_pick, on_anim, on_hover
        self.animated = animated
        self.always = always            # animates whenever active, no switch
        self.selected = False
        self.anim_on = False
        self.hover = False
        self.speed = 1.0
        self.base = 0.0        # animation phase accumulated so far
        self.t0 = time.time()
        self.hover_t0 = time.time()

        self.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
        self.setFixedSize(self.W, self.H)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 9)
        lay.setSpacing(6)

        self.shot = QLabel()
        self.shot.setPixmap(preview_pixmap(fn))
        self.shot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.shot)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self.title = QLabel(name)
        self.title.setStyleSheet("font-size:12.5px; font-weight:600;")
        title_row.addWidget(self.title)
        title_row.addStretch(1)
        self.badge = QLabel("ACTIVE")
        self.badge.setFixedSize(50, 16)
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setStyleSheet(
            "font-size:8.5px; font-weight:700; letter-spacing:.6px; border-radius:8px;"
            " background:palette(highlight); color:palette(highlighted-text);")
        self.badge.setVisible(False)
        title_row.addWidget(self.badge)
        lay.addLayout(title_row)

        sub = QLabel(desc)
        sub.setWordWrap(True)
        sub.setStyleSheet("font-size:10.5px; color:palette(mid);")
        lay.addWidget(sub)
        lay.addStretch(1)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        if animated and not always:
            self.switch = QPushButton("Animate")
            self.switch.setCheckable(True)
            self.switch.setFixedHeight(21)
            self.switch.setCursor(QCursor(Qt.CursorShape.PointingHandCursor))
            self.switch.setStyleSheet("font-size:10.5px; padding:0 8px;")
            self.switch.toggled.connect(self._toggled)
            foot.addWidget(self.switch)
        elif animated and always:
            self.switch = None
            hint = QLabel("always animated")
            hint.setStyleSheet(
                f"font-size:10px; font-weight:600; color:{accent_colors(self)[0]};")
            foot.addWidget(hint)
        else:
            self.switch = None
            hint = QLabel("static only")
            hint.setStyleSheet("font-size:10px; color:palette(mid);")
            foot.addWidget(hint)
        foot.addStretch(1)
        lay.addLayout(foot)

        self._restyle()

    # ------------------------------------------------------------ painting
    def _restyle(self):
        accent, tint = accent_colors(self)
        if self.selected:
            self.setStyleSheet(
                f"Card {{ border:2px solid {accent}; border-radius:9px;"
                f" background:{tint}; }}")
        else:
            self.setStyleSheet(
                "Card { border:1px solid palette(mid); border-radius:9px;"
                " background:palette(base); }"
                f"Card:hover {{ border:1px solid {accent}; }}")

    def set_selected(self, on):
        self.selected = on
        self.badge.setVisible(on)
        self.title.setStyleSheet(
            f"font-size:12.5px; font-weight:700; color:{accent_colors(self)[0]};" if on
            else "font-size:12.5px; font-weight:600;")
        self._restyle()

    def set_anim(self, on):
        self.anim_on = on
        if self.switch is not None and self.switch.isChecked() != on:
            self.switch.blockSignals(True)
            self.switch.setChecked(on)
            self.switch.blockSignals(False)
        self.refresh()
        self.on_anim(self.key, on)

    def anim_active(self):
        """True when this layout should be moving (always-on, or switched on)."""
        return bool(self.animated and (self.always or self.anim_on))

    def rebase(self, now, speed):
        """Freeze the current phase so a speed change continues smoothly."""
        self.base += (now - self.t0) * speed
        self.t0 = now
        self.hover_t0 = now

    def phase(self, now):
        if self.hover:                     # hovering fast-forwards the sequence
            return self.base + (now - self.hover_t0) * self.speed * HOVER_SPEED
        return self.base + (now - self.t0) * self.speed

    def refresh(self):
        if self.anim_active() or self.hover:
            self.shot.setPixmap(preview_pixmap(self.fn, self.phase(time.time())))
        else:
            self.shot.setPixmap(preview_pixmap(self.fn, 0.0))

    def enterEvent(self, ev):
        self.hover = True
        self.hover_t0 = time.time()
        self.on_hover(self.key, True)

    def leaveEvent(self, ev):
        self.hover = False
        self.base = self.phase(time.time())
        self.t0 = time.time()
        self.on_hover(self.key, False)

    def _toggled(self, on):
        self.t0 = time.time()
        self.set_anim(on)

    def mousePressEvent(self, ev):
        # The click that focuses an inactive window must not also apply a layout:
        # otherwise opening the app silently changes the keyboard.
        if not self.isActiveWindow():
            self.window().activateWindow()
            return
        self.on_pick(self.key)


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Razer Layouts — Blade 14 (2023)")
        self.cards = {}
        self.current = None
        self.hovered = set()
        self.kb_t0 = time.time()
        self.kb_base = 0.0      # keyboard animation phase accumulated so far
        self.speed = 1.0
        self.paused = False
        self.paused_at = 0.0
        self.mouse_t = 0.0      # last time the mouse was updated (throttle)
        self.quitting = False
        self.tray_hinted = False
        self.tray = None

        self.timer = QTimer(self)
        self.timer.setInterval(ANIM_MS)
        self.timer.timeout.connect(self._tick)

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(14, 12, 14, 10)
        outer.setSpacing(9)

        # ---- device
        self.dev_label = QLabel("connecting…")
        self.dev_label.setStyleSheet("font-size:11.5px; color:palette(mid);")
        outer.addWidget(self.dev_label)
        try:
            self.dev = RL.device()
            self.dev_label.setText(
                f"{self.dev.name}   ·   fw {self.dev.firmware_version}   ·   matrix {ROWS}×{COLS}")
        except SystemExit as exc:
            self.dev = None
            self.dev_label.setText(f"no device: {exc}")

        # ---- active-layout banner
        banner = QFrame()
        banner.setObjectName("banner")
        banner.setStyleSheet(
            "#banner { border:1px solid palette(mid); border-radius:10px;"
            " background:palette(alternate-base); }")
        brow = QHBoxLayout(banner)
        brow.setContentsMargins(12, 8, 12, 8)
        brow.setSpacing(11)
        self.swatch = QLabel()
        self.swatch.setFixedSize(80, 30)
        brow.addWidget(self.swatch)
        col = QVBoxLayout()
        col.setSpacing(0)
        cap = QLabel("ACTIVE LAYOUT")
        cap.setStyleSheet("font-size:9px; font-weight:700; letter-spacing:1px;"
                          " color:palette(mid);")
        col.addWidget(cap)
        self.active_name = QLabel("none")
        self.active_name.setStyleSheet("font-size:16px; font-weight:700;")
        col.addWidget(self.active_name)
        brow.addLayout(col)
        brow.addStretch(1)
        self.active_meta = QLabel("")
        self.active_meta.setStyleSheet("font-size:11px; color:palette(mid);")
        brow.addWidget(self.active_meta)
        outer.addWidget(banner)

        # ---- controls
        ctl = QHBoxLayout()
        ctl.setSpacing(10)
        ctl.addWidget(QLabel("Brightness"))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setFixedWidth(190)
        if self.dev:
            self.slider.setValue(int(self.dev.brightness))
        self.slider.valueChanged.connect(self._brightness)
        ctl.addWidget(self.slider)
        self.pct = QLabel(f"{self.slider.value()}%")
        self.pct.setFixedWidth(38)
        ctl.addWidget(self.pct)
        ctl.addSpacing(14)
        ctl.addWidget(QLabel("Speed"))
        self.speed_slider = QSlider(Qt.Orientation.Horizontal)
        self.speed_slider.setRange(5, 300)          # 5% .. 300%
        self.speed_slider.setValue(100)
        self.speed_slider.setFixedWidth(150)
        self.speed_slider.setToolTip("Animation speed — 100% is real time")
        self.speed_slider.valueChanged.connect(self._speed_changed)
        ctl.addWidget(self.speed_slider)
        self.speed_pct = QLabel("100%")
        self.speed_pct.setFixedWidth(40)
        ctl.addWidget(self.speed_pct)

        ctl.addStretch(1)
        off = QPushButton("Lights off")
        off.clicked.connect(self._off)
        ctl.addWidget(off)
        outer.addLayout(ctl)

        # ---- mouse row: one static colour, taken from the active layout
        try:
            self.mouse = RL.mouse_device()
        except SystemExit:
            self.mouse = None
        mrow = QHBoxLayout()
        mrow.setSpacing(10)
        mrow.addWidget(QLabel("Mouse"))
        self.mouse_cb = QCheckBox("Sync to layout colour")
        self.mouse_cb.toggled.connect(self._mouse_changed)
        mrow.addWidget(self.mouse_cb)
        self.mouse_follow = QCheckBox("same brightness")
        self.mouse_follow.setChecked(True)
        self.mouse_follow.toggled.connect(self._mouse_changed)
        mrow.addWidget(self.mouse_follow)
        self.mouse_slider = QSlider(Qt.Orientation.Horizontal)
        self.mouse_slider.setRange(0, 100)
        self.mouse_slider.setFixedWidth(120)
        self.mouse_slider.setValue(50)
        self.mouse_slider.valueChanged.connect(self._mouse_changed)
        mrow.addWidget(self.mouse_slider)
        self.mouse_pct = QLabel("50%")
        self.mouse_pct.setFixedWidth(38)
        mrow.addWidget(self.mouse_pct)
        self.mouse_swatch = QLabel()
        self.mouse_swatch.setFixedSize(20, 16)
        mrow.addWidget(self.mouse_swatch)
        self.mouse_hex = QLabel("—")
        self.mouse_hex.setStyleSheet("font-size:10.5px; color:palette(mid);")
        mrow.addWidget(self.mouse_hex)
        mrow.addStretch(1)
        outer.addLayout(mrow)

        if self.mouse is None:
            for w in (self.mouse_cb, self.mouse_follow, self.mouse_slider):
                w.setEnabled(False)
            self.mouse_hex.setText("no Razer mouse detected")
        else:
            self.mouse_hex.setText(self.mouse.name)
            self.mouse_follow.setChecked(True)
            self._mouse_lock()

        # ---- cards
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(0, 2, 0, 2)
        grid.setSpacing(9)
        for i, (key, (fn, desc)) in enumerate(RL.LAYOUTS.items()):
            card = Card(key, key.replace("-", " ").title(), desc, fn,
                        key in RL.ANIMATED, key in RL.ALWAYS_ANIMATED,
                        self.pick, self._anim_changed, self._hover_changed)
            self.cards[key] = card
            grid.addWidget(card, i // 4, i % 4)
        grid.setRowStretch(grid.rowCount(), 1)
        scroll.setWidget(holder)
        outer.addWidget(scroll, 1)

        self.status = QLabel("")
        self.status.setStyleSheet("font-size:10.5px; color:palette(mid);")
        outer.addWidget(self.status)

        self._restore()
        if polychromatic_running():
            self.status.setText(
                "Polychromatic is running — it will fight this app for the mouse. "
                "Quit it (or leave the mouse alone in it) while syncing.")
        self._sync_timer()
        self._build_ipc()
        self._build_tray()
        self.resize(900, 720)

    # ---------------------------------------------------------------- state
    def _restore(self):
        """Pick up whatever was last applied (CLI or GUI) so the banner is truthful."""
        st = RL.load_state()

        try:
            sp = float(st.get("speed", 1.0))
        except (TypeError, ValueError):
            sp = 1.0
        self.speed = sp
        self.speed_slider.blockSignals(True)
        self.speed_slider.setValue(int(round(sp * 100)))
        self.speed_slider.blockSignals(False)
        self.speed_pct.setText(f"{int(round(sp * 100))}%")
        for c in self.cards.values():
            c.speed = sp

        if self.mouse is not None:
            mstate = RL.get_mouse()
            for w in (self.mouse_cb, self.mouse_follow, self.mouse_slider):
                w.blockSignals(True)
            self.mouse_cb.setChecked(mstate["enabled"])
            self.mouse_follow.setChecked(mstate["follow"])
            if mstate["brightness"] is not None:
                self.mouse_slider.setValue(int(round(mstate["brightness"])))
            for w in (self.mouse_cb, self.mouse_follow, self.mouse_slider):
                w.blockSignals(False)
            self._mouse_lock()

        key = st.get("layout")
        if key not in self.cards:
            return
        card = self.cards[key]
        for k, c in self.cards.items():
            c.set_selected(k == key)
        self.current = key
        self.kb_t0 = time.time()
        if st.get("animated") and card.animated and card.switch is not None:
            card.set_anim(True)
        else:
            self._update_banner()

    def _active_animating(self):
        card = self.cards.get(self.current)
        return bool(card and card.anim_active())

    def _sync_timer(self):
        busy = (not self.paused
                and any(c.anim_active() or c.hover for c in self.cards.values()))
        self.timer.setInterval(HOVER_MS if self.hovered else ANIM_MS)
        if busy and not self.timer.isActive():
            self.timer.start()
        elif not busy and self.timer.isActive():
            self.timer.stop()

    def _hover_changed(self, key, on):
        if on:
            self.hovered.add(key)
        else:
            self.hovered.discard(key)
        self._sync_timer()

    def _speed_changed(self, v):
        """Change the time scale without letting the animation jump."""
        new = max(0.05, v / 100.0)
        now = time.time()
        old = self.speed
        self.kb_base += (now - self.kb_t0) * old
        self.kb_t0 = now
        for card in self.cards.values():
            card.rebase(now, old)
            card.speed = new
        self.speed = new
        self.speed_pct.setText(f"{v}%")
        RL.save_speed(new)
        self._update_banner()

    def _anim_changed(self, key, on):
        self._sync_timer()
        if key == self.current:
            self.kb_base = 0.0
            self.kb_t0 = time.time()
            self._paint()
            RL.save_state(key, on)
        self._update_banner()

    def _tick(self):
        # with the window hidden in the tray, only the keyboard needs painting
        if self.isVisible():
            for card in self.cards.values():
                if card.anim_active() or card.hover:
                    card.refresh()
        if not self.paused and self._active_animating():
            self._paint()
        self._sync_mouse()

    # ---------------------------------------------------------------- actions
    def _brightness(self, v):
        self.pct.setText(f"{v}%")
        if self.dev:
            self.dev.brightness = float(v)
        self._update_banner()
        self._mouse_lock()
        self._sync_mouse(force=True)

    def pick(self, key):
        for k, card in self.cards.items():
            card.set_selected(k == key)
        self.current = key
        self.kb_base = 0.0
        self.kb_t0 = time.time()
        self._paint()
        RL.save_state(key, self.cards[key].anim_active())
        self._sync_timer()
        self._update_banner()
        self._sync_mouse(force=True)
        self.status.setText("")

    def _paint(self):
        if not self.dev or not self.current:
            return
        fn = RL.LAYOUTS[self.current][0]
        t = (self.kb_base + (time.time() - self.kb_t0) * self.speed
             if self._active_animating() else 0.0)
        RL.paint(self.dev, lambda r, c: fn(r, c, t))

    def _update_banner(self):
        if not self.current:
            self.swatch.clear()
            self.active_name.setText("none")
            self.active_meta.setText("")
            self._tray_sync()
            return
        card = self.cards[self.current]
        self.swatch.setPixmap(preview_pixmap(card.fn, 0.0, cell=4, gap=1))
        self.active_name.setText(card.title.text())
        bits = ["animated" if self._active_animating() else "static"]
        if self._active_animating():
            bits.append(f"{int(round(self.speed * 100))}% speed")
        bits.append(f"{int(self.slider.value())}% brightness")
        self.active_meta.setText("  ·  ".join(bits))
        self._tray_sync()

    def _off(self):
        if self.dev:
            self.dev.fx.none()
            if self.mouse and self.mouse_cb.isChecked():
                try:
                    self.mouse.fx.none()
                except Exception:
                    pass
            for card in self.cards.values():
                card.set_selected(False)
            self.current = None
            RL.save_state(None)
            self._update_banner()
            self.status.setText("Lights off — pick a layout to turn them back on.")


    # ---------------------------------------------------------------- mouse
    def _mouse_lock(self):
        """The slider only means anything when not following the keyboard."""
        follow = self.mouse_follow.isChecked()
        self.mouse_slider.setEnabled(not follow)
        if follow:                      # mirror the keyboard so the row reads true
            self.mouse_slider.blockSignals(True)
            self.mouse_slider.setValue(self.slider.value())
            self.mouse_slider.blockSignals(False)
        self.mouse_pct.setText(f"{self.mouse_slider.value()}%")

    def _mouse_changed(self, *_):
        self._mouse_lock()
        if not self.mouse:
            return
        RL.save_mouse(enabled=self.mouse_cb.isChecked(),
                      brightness=None if self.mouse_follow.isChecked()
                      else self.mouse_slider.value(),
                      follow=self.mouse_follow.isChecked())
        if self.mouse_cb.isChecked():
            self._sync_mouse(force=True)
        else:
            self.mouse_swatch.setStyleSheet("")
            self.mouse_hex.setText(self.mouse.name)

    def _sync_mouse(self, force=False):
        """Push the layout's dominant colour to the mouse (~2 Hz is plenty)."""
        if not (self.mouse and self.mouse_cb.isChecked() and self.current):
            return
        now = time.time()
        if not force and now - self.mouse_t < 0.45:
            return
        self.mouse_t = now
        fn = RL.LAYOUTS[self.current][0]
        t = (self.kb_base + (now - self.kb_t0) * self.speed
             if self._active_animating() else 0.0)
        rgb = RL.dominant_colour(fn, t)
        bright = (self.slider.value() if self.mouse_follow.isChecked()
                  else self.mouse_slider.value())
        try:
            self.mouse.brightness = float(bright)
            self.mouse.fx.static(*rgb)
        except Exception as exc:                      # unplugged mid-session, etc.
            self.mouse_hex.setText(f"mouse error: {exc}")
            return
        self.mouse_swatch.setStyleSheet(
            f"background: rgb{rgb}; border-radius:4px; border:1px solid palette(mid);")
        self.mouse_hex.setText(f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}  @ {bright}%")

    # ---------------------------------------------------------------- single instance
    def _build_ipc(self):
        self.server = QLocalServer(self)
        if not self.server.listen(SOCKET):
            # a socket left behind by a crash: clear it and retry once
            QLocalServer.removeServer(SOCKET)
            self.server.listen(SOCKET)
        self.server.newConnection.connect(self._ipc_connection)

    def _ipc_connection(self):
        conn = self.server.nextPendingConnection()
        if conn is None:
            return
        conn.readyRead.connect(conn.deleteLater)
        conn.disconnected.connect(conn.deleteLater)
        self._show_window()

    # ---------------------------------------------------------------- tray
    def _tray_icon(self):
        """Tiny render of the active layout, so the tray shows what is on."""
        card = self.cards.get(self.current)
        if card is None:
            pm = QPixmap(32, 32)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setBrush(QColor(*RL.RAZER_GREEN))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(2, 9, 28, 14, 3, 3)
            p.end()
            return QIcon(pm)
        pm = preview_pixmap(card.fn, 0.0, cell=3, gap=1)
        return QIcon(pm.scaled(32, 32, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation))

    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        menu = QMenu(self)
        menu.addAction("Show window").triggered.connect(self._show_window)
        menu.addSeparator()
        self.act_pause = menu.addAction("Pause animation")
        self.act_pause.setCheckable(True)
        self.act_pause.toggled.connect(self._set_paused)
        menu.addSeparator()
        menu.addAction("Quit").triggered.connect(self._quit)

        self.tray = QSystemTrayIcon(self._tray_icon(), self)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()
        self._tray_sync()

    def _tray_sync(self):
        if not self.tray:
            return
        name = self.cards[self.current].title.text() if self.current else "no layout"
        if self.paused:
            state = "paused"
        elif self._active_animating():
            state = "animating"
        else:
            state = "static"
        self.tray.setIcon(self._tray_icon())
        self.tray.setToolTip(f"Razer Layouts — {name} ({state})")

    def _tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_window()

    def _show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _set_paused(self, on):
        self.paused = bool(on)
        now = time.time()
        if on:
            self.paused_at = now
        elif self.paused_at:
            # slide the clock forward by the pause length so nothing jumps
            delta = now - self.paused_at
            self.kb_t0 += delta
            for card in self.cards.values():
                card.t0 += delta
                card.hover_t0 += delta
            self.paused_at = 0.0
        act = getattr(self, "act_pause", None)
        if act is not None and act.isChecked() != self.paused:
            act.blockSignals(True)
            act.setChecked(self.paused)
            act.blockSignals(False)
        self._sync_timer()
        self._update_banner()

    def _quit(self):
        self.quitting = True
        if self.tray:
            self.tray.hide()
        self.close()
        QApplication.quit()

    def closeEvent(self, ev):
        if self.tray and not self.quitting:
            ev.ignore()
            self.hide()
            if not self.tray_hinted:
                self.tray.showMessage(
                    "Razer Layouts",
                    "Still running in the tray — the animation keeps going.\n"
                    "Right-click the tray icon to quit.",
                    QSystemTrayIcon.MessageIcon.Information, 6000)
                self.tray_hinted = True
            return
        ev.accept()
        QApplication.quit()


def already_running():
    """True if another copy owns the socket; asks it to show its window."""
    sock = QLocalSocket()
    sock.connectToServer(SOCKET)
    if not sock.waitForConnected(400):
        return False
    sock.write(b"show")
    sock.flush()
    sock.waitForBytesWritten(400)
    sock.disconnectFromServer()
    return True


def main():
    app = QApplication(sys.argv)
    if already_running():
        print("razer-layouts is already running -- raised its window instead")
        sys.exit(0)
    app.setQuitOnLastWindowClosed(False)   # closing the window parks it in the tray
    app.setApplicationName("Razer Layouts")
    app.setDesktopFileName("razer-layouts")
    win = Main()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
