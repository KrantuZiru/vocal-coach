"""Match a note: click a key, hear a sustained tone, sing until you lock onto it."""
import random
import time

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSlider, QVBoxLayout, QWidget)

from .notes import is_black, midi_to_hz, note_name, range_summary
from .theme import T
from .widgets import (BAD, GOOD, OK, NoteDisplay, PianoRoll, PitchSmoother, SmoothingSlider, err_color,
                      font, mix)

HOLD_TIMES = [('1 second', 1.0), ('2 seconds', 2.0), ('3 seconds', 3.0), ('5 seconds', 5.0)]
TOLERANCES = [('Relaxed (±35¢)', 35.0), ('Normal (±25¢)', 25.0), ('Strict (±15¢)', 15.0)]


class PlayKeyboard(QWidget):
    """Clickable piano. Shows the target key, the note you're singing and your steady range."""

    def __init__(self, lo=36, hi=84, parent=None):
        super().__init__(parent)
        self.lo, self.hi = lo, hi
        self.target = None
        self.sung = None          # (midi float, cents error)
        self.steady = set()
        self.matched = {}         # midi -> times matched this session
        self.hover = None
        self.on_key = None
        self.setMouseTracking(True)
        self.setMinimumHeight(150)
        self.setCursor(Qt.PointingHandCursor)
        self._rects = []

    def _layout(self):
        w, h = self.width(), self.height()
        whites = [n for n in range(self.lo, self.hi + 1) if not is_black(n)]
        ww = w / len(whites)
        rects, xi = [], {}
        for i, n in enumerate(whites):
            xi[n] = i
            rects.append((n, QRectF(i * ww, 0, ww, h - 1), False))
        for n in range(self.lo, self.hi + 1):
            if is_black(n):
                x = (xi[n - 1] + 1) * ww - ww * 0.31
                rects.append((n, QRectF(x, 0, ww * 0.62, (h - 1) * 0.6), True))
        return rects, ww

    def _hit(self, pos):
        for n, r, black in sorted(self._rects, key=lambda x: not x[2]):
            if r.contains(pos):
                return n
        return None

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rects, ww = self._layout()
        self._rects = rects
        sung_n = int(round(self.sung[0])) if self.sung else None
        for n, r, black in rects:
            base = T.KEY_BLACK if black else T.KEY_WHITE
            col = base
            if n == self.target:
                col = mix(base, T.ACC, 0.85)
            elif n == self.hover:
                col = mix(base, T.ACC, 0.3)
            p.setPen(QPen(T.KEY_EDGE, 1))
            p.setBrush(col)
            p.drawRoundedRect(r.adjusted(0.5, 0, -0.5, 0), 3, 3)
            # your steady range: thin green strip along the bottom of the key
            if n in self.steady:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(GOOD.red(), GOOD.green(), GOOD.blue(), 150))
                p.drawRect(QRectF(r.x() + 2, r.bottom() - 6, r.width() - 4, 4))
            if n in self.matched:
                p.setPen(QPen(GOOD, 2))
                p.setBrush(Qt.NoBrush)
                c = QPointF(r.center().x(), r.bottom() - (34 if not black else 12))
                p.drawLine(c + QPointF(-4, 0), c + QPointF(-1, 3))
                p.drawLine(c + QPointF(-1, 3), c + QPointF(5, -4))
            if not black and (n % 12 == 0 or n == self.target):
                p.setPen(QColor('#1b1b1b') if n == self.target else T.KEY_LABEL)
                p.setFont(font(min(12, ww * 0.42), n == 60 or n == self.target))
                p.drawText(QRectF(r.x(), r.bottom() - 26, r.width(), 18), Qt.AlignCenter, note_name(n))
            elif black and n == self.target:
                p.setPen(QColor('#1b1b1b'))
                p.setFont(font(min(10, ww * 0.34), True))
                p.drawText(QRectF(r.x() - 6, r.bottom() - 18, r.width() + 12, 14), Qt.AlignCenter, note_name(n))
        # where you are: a dot on the key you're singing, coloured by how close you are to the target
        if self.sung and self.lo <= sung_n <= self.hi:
            r = next(rr for nn, rr, _ in rects if nn == sung_n)
            col = err_color(self.sung[1]) if self.target is not None else QColor('#94a3b8')
            y = r.top() + min(r.height() * 0.38, 40)
            p.setPen(QPen(QColor(0, 0, 0, 160), 2))
            p.setBrush(col)
            p.drawEllipse(QPointF(r.center().x(), y), min(ww * 0.3, 9), min(ww * 0.3, 9))

    def mouseMoveEvent(self, ev):
        n = self._hit(ev.position())
        if n != self.hover:
            self.hover = n
            self.update()

    def leaveEvent(self, ev):
        self.hover = None
        self.update()

    def mousePressEvent(self, ev):
        n = self._hit(ev.position())
        if n is not None and self.on_key:
            self.on_key(n)


class MatchTab(QWidget):
    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(10)

        # ---- controls ----
        row = QHBoxLayout()
        row.setSpacing(8)
        self.play_btn = QPushButton('▶  Play tone')
        self.play_btn.setObjectName('primary')
        self.play_btn.clicked.connect(self.toggle_tone)
        row.addWidget(self.play_btn)
        self.rand_btn = QPushButton('🎲  Random note in my range')
        self.rand_btn.clicked.connect(self.random_note)
        row.addWidget(self.rand_btn)
        row.addSpacing(10)
        row.addWidget(QLabel('Tone'))
        self.vol = QSlider(Qt.Horizontal)
        self.vol.setRange(0, 100)
        self.vol.setValue(int(store.settings.get('match_volume', 60)))
        self.vol.setFixedWidth(120)
        self.vol.valueChanged.connect(self._vol_changed)
        row.addWidget(self.vol)
        row.addSpacing(10)
        self.mode = QComboBox()
        self.mode.addItem('Keep the tone on while I sing', 'hold')
        self.mode.addItem('Play it for 2 s, then sing from memory', 'memory')
        self.mode.setToolTip('From memory trains your ear: hear the note, then find it on your own')
        row.addWidget(self.mode)
        row.addStretch(1)
        row.addWidget(QLabel('Hold for'))
        self.hold_need = QComboBox()
        for t, v in HOLD_TIMES:
            self.hold_need.addItem(t, v)
        self.hold_need.setCurrentIndex(1)
        row.addWidget(self.hold_need)
        self.tol = QComboBox()
        for t, v in TOLERANCES:
            self.tol.addItem(t, v)
        self.tol.setCurrentIndex(1)
        row.addWidget(self.tol)
        root.addLayout(row)
        row2 = QHBoxLayout()
        self.octave = QCheckBox('Any octave counts')
        self.octave.setToolTip('Count it if you sing the same note higher or lower. Handy when the tone '
                               'is outside your voice.')
        self.auto = QCheckBox('Go to a new random note when I match it')
        row2.addWidget(self.octave)
        row2.addSpacing(16)
        row2.addWidget(self.auto)
        row2.addStretch(1)
        hint = QLabel('Click any key below to hear it. Use headphones, or the mic will hear the tone instead of you.')
        hint.setObjectName('dim')
        row2.addWidget(hint)
        root.addLayout(row2)

        # ---- middle: note display + match card | pitch graph ----
        mid = QHBoxLayout()
        mid.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(10)
        self.note = NoteDisplay()
        left.addWidget(self.note, 3)
        left.addWidget(SmoothingSlider(store))
        c = QFrame()
        c.setObjectName('card')
        cl = QVBoxLayout(c)
        cap = QLabel('Match')
        cap.setObjectName('caption')
        cl.addWidget(cap)
        self.state = QLabel('Pick a note')
        self.state.setObjectName('big')
        cl.addWidget(self.state)
        self.hold_bar = QProgressBar()
        self.hold_bar.setRange(0, 1000)
        self.hold_bar.setTextVisible(False)
        cl.addWidget(self.hold_bar)
        self.detail = QLabel('Click a key, listen, then sing it back and hold it in the green.')
        self.detail.setWordWrap(True)
        self.detail.setObjectName('dim')
        cl.addWidget(self.detail)
        self.tally = QLabel('Matched 0 notes this session')
        cl.addWidget(self.tally)
        left.addWidget(c, 2)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(360)
        mid.addWidget(lw)
        self.roll = PianoRoll(before=8.0, after=0.6, follow=True, keep=20)
        mid.addWidget(self.roll, 1)
        root.addLayout(mid, 1)

        self.kb = PlayKeyboard(36, 84)
        self.kb.on_key = self.pick
        self.kb.setFixedHeight(170)
        root.addWidget(self.kb)

        self.target = None
        self.tone_on = False
        self.held = 0.0
        self.best = 0.0
        self.off_for = 0.0
        self.silent_for = 0.0
        self.done = False
        self.matched_count = 0
        self.tries = 0
        self._started = 0.0
        self.smoother = PitchSmoother(store)
        self._last_voiced = 0.0
        self.mem_timer = QTimer(self)
        self.mem_timer.setSingleShot(True)
        self.mem_timer.timeout.connect(self._memory_off)
        self.next_timer = QTimer(self)
        self.next_timer.setSingleShot(True)
        self.next_timer.timeout.connect(self.random_note)
        engine.frames.connect(self.on_frames)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.roll.advance(time.perf_counter() - 0.03))
        self.timer.start(16)
        self.refresh_range()

    # ---- range ----
    def refresh_range(self):
        _, reached, _ = range_summary(self.store.notes)
        self.kb.steady = set(reached)
        self.kb.update()

    def _range_pool(self):
        _, reached, touched = range_summary(self.store.notes)
        if len(reached) >= 3:
            return list(range(reached[0], reached[-1] + 1))
        if len(touched) >= 3:
            return list(range(touched[0], touched[-1] + 1))
        return list(range(50, 63))      # D3..D4: comfortable for most voices

    # ---- tone ----
    def gain(self):
        return 0.45 * (self.vol.value() / 100.0) ** 1.5

    def _vol_changed(self, v):
        self.store.settings['match_volume'] = int(v)
        self.store.dirty = True
        if self.tone_on:
            self.engine.player.set_drone(self._hz(), self.gain())

    def _hz(self):
        return float(midi_to_hz(self.target, self.store.settings.get('a4', 440.0)))

    def _tone(self, on):
        self.tone_on = bool(on and self.target is not None)
        if self.tone_on:
            self.engine.player.set_drone(self._hz(), self.gain())
            self.play_btn.setText('■  Stop tone')
        else:
            self.engine.player.set_drone(0)
            self.play_btn.setText('▶  Play tone')
        if self.tone_on and self.mode.currentData() == 'memory':
            self.mem_timer.start(2000)
        else:
            self.mem_timer.stop()

    def _memory_off(self):
        self._tone(False)
        if not self.done:
            self.state.setText('Now sing it')
            self.detail.setText(f'Sing {note_name(self.target)} from memory. Press Play tone to hear it again.')

    def toggle_tone(self):
        if self.target is None:
            self.random_note()
            return
        self._tone(not self.tone_on)

    def pick(self, n):
        self.next_timer.stop()
        self.target = int(n)
        self.kb.target = self.target
        self.kb.update()
        self.note.set_target(self.target)
        self.roll.target_note = self.target
        self.held = self.best = self.off_for = 0.0
        self.done = False
        self.tries += 1
        self._tally()
        self._started = time.perf_counter()
        self.hold_bar.setValue(0)
        self.state.setText(f'Listen: {note_name(self.target)}')
        self.detail.setText('Sing it back on an "ah" and hold it inside the green part of the gauge.')
        self._tone(True)

    def random_note(self):
        pool = [n for n in self._range_pool() if n != self.target] or self._range_pool()
        self.pick(random.choice(pool))

    def stop(self):
        """Called when leaving the tab."""
        self.next_timer.stop()
        self._tone(False)

    # ---- singing ----
    def _err(self, m):
        e = m - self.target
        if self.octave.isChecked():
            e -= 12 * round(e / 12)
        return e * 100.0

    def on_frames(self, fr):
        if not self.isVisible():
            return
        midi = fr['midi']
        ref = np.round(midi) if self.target is None else self.target
        if self.target is not None and self.octave.isChecked():
            d = midi - self.target
            ref = midi - (d - 12 * np.round(d / 12))
        self.roll.add_points(fr['wall'], midi, (midi - ref) * 100)
        dt = self.engine.hop / max(self.engine.mic.sr, 1)
        tol = float(self.tol.currentData())
        need = float(self.hold_need.currentData())
        for x in midi:
            # score the smoothed pitch, so the bar fills exactly when the needle reads in tune
            m = self.smoother.push(x, dt)
            if x != x or m is None:
                self.silent_for += dt
                if self.silent_for > 0.3:
                    self.held = 0.0
                continue
            self.silent_for = 0.0
            if self.target is None or self.done:
                continue
            if abs(self._err(m)) <= tol:
                self.held += dt
                self.off_for = 0.0
            else:
                self.off_for += dt
                if self.off_for > 0.15:
                    self.held = 0.0
            self.best = max(self.best, self.held)
        now = time.perf_counter()
        v = np.nonzero(~np.isnan(midi))[0]
        if len(v) and self.smoother.value is not None:
            mm = self.smoother.value
            self.note.set_pitch(mm, midi_to_hz(mm, self.store.settings.get('a4', 440.0)))
            self._last_voiced = now
            err = self._err(mm) if self.target is not None else 0.0
            self.kb.sung = (mm, err)
            self.kb.update()
            if self.target is not None and not self.done:
                self._feedback(mm, err, tol, need)
        elif now - self._last_voiced > 0.35:
            self.note.set_inactive()
            if self.kb.sung is not None:
                self.kb.sung = None
                self.kb.update()
        if self.target is not None and not self.done:
            self.hold_bar.setValue(int(1000 * min(1.0, self.held / need)))
            if self.held >= need:
                self._matched()

    def _feedback(self, m, err, tol, need):
        a = abs(err)
        if a <= tol:
            col = GOOD.name() if a <= tol * 0.5 else OK.name()
            self.state.setText(f'<span style="color:{col}">Hold it…</span>')
            self.detail.setText(f'{self.held:.1f} of {need:.0f} s in tune   ·   {a:.0f}¢ '
                                f'{"sharp" if err > 0 else "flat"}' if a > 3 else
                                f'{self.held:.1f} of {need:.0f} s in tune   ·   dead on')
            return
        semis = err / 100.0
        up = semis < 0
        if abs(semis) >= 1.5:
            txt = f'Go {"higher" if up else "lower"}'
            more = f'You\'re about {abs(semis):.0f} semitones {"below" if up else "above"} the note.'
            if not self.octave.isChecked() and abs(abs(semis) - 12) < 1.0:
                more = ('You\'re on the right note but an octave away. Tick "Any octave counts" if this '
                        'note is outside your voice.')
        else:
            txt = f'A little {"higher" if up else "lower"}'
            more = f'{abs(err):.0f}¢ {"flat (too low)" if up else "sharp (too high)"}. Slide slowly until the needle centres.'
        self.state.setText(f'<span style="color:{BAD.name() if abs(semis) >= 1.5 else OK.name()}">{txt}</span>')
        self.detail.setText(more)

    def _tally(self):
        self.tally.setText(f'Matched {self.matched_count} of {self.tries} notes this session')

    def _matched(self):
        self.done = True
        self.matched_count += 1
        took = time.perf_counter() - self._started
        self.kb.matched[self.target] = self.kb.matched.get(self.target, 0) + 1
        self.kb.update()
        self.hold_bar.setValue(1000)
        self.state.setText(f'<span style="color:{GOOD.name()}">Matched {note_name(self.target)}!</span>')
        self.detail.setText(f'Found it in {took:.1f} s. Pick another key, or try a random one.')
        self._tally()
        self.store.add_result({'kind': 'match', 'name': f'Match {note_name(self.target)}',
                               'accuracy': 100.0, 'seconds': round(took, 1)})
        if self.mode.currentData() == 'hold':
            self._tone(False)
        if self.auto.isChecked():
            self.next_timer.start(1200)
