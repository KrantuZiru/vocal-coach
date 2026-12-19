"""Live tab: what note am I singing, how steady is it."""
import time
from collections import deque

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
                               QVBoxLayout, QWidget)

from .audio_io import synth_note
from .notes import note_name
from .widgets import NoteDisplay, PianoRoll


def card():
    f = QFrame()
    f.setObjectName('card')
    return f


class LiveTab(QWidget):
    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        left = QVBoxLayout()
        left.setSpacing(10)
        self.note = NoteDisplay()
        left.addWidget(self.note, 3)

        trow = QHBoxLayout()
        trow.addWidget(QLabel('Aim for:'))
        self.target = QComboBox()
        self.target.addItem('Nearest note', None)
        for m in range(36, 85):
            self.target.addItem(note_name(m), m)
        self.target.currentIndexChanged.connect(self._target_changed)
        trow.addWidget(self.target, 1)
        self.tone_btn = QPushButton('▶  Play note')
        self.tone_btn.setToolTip('Play the target note (or the note you last sang) so you can match it')
        self.tone_btn.clicked.connect(self.play_tone)
        trow.addWidget(self.tone_btn)
        left.addLayout(trow)

        c = card()
        cl = QVBoxLayout(c)
        cap = QLabel('Note steadiness')
        cap.setObjectName('caption')
        cl.addWidget(cap)
        self.stab_title = QLabel('—')
        self.stab_title.setObjectName('big')
        cl.addWidget(self.stab_title)
        self.stab_bar = QProgressBar()
        self.stab_bar.setRange(0, 100)
        self.stab_bar.setFormat('%v / 100')
        cl.addWidget(self.stab_bar)
        self.stab_detail = QLabel('Hold a note for a second to see how steady it is.')
        self.stab_detail.setWordWrap(True)
        self.stab_detail.setObjectName('dim')
        cl.addWidget(self.stab_detail)
        self.hold = QLabel('Held 0.0 s   ·   best 0.0 s')
        cl.addWidget(self.hold)
        left.addWidget(c, 2)

        tipc = card()
        tl = QVBoxLayout(tipc)
        cap2 = QLabel('Coach')
        cap2.setObjectName('caption')
        tl.addWidget(cap2)
        self.tip = QLabel()
        self.tip.setWordWrap(True)
        tl.addWidget(self.tip)
        left.addWidget(tipc, 1)

        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(360)
        root.addWidget(lw)

        right = QVBoxLayout()
        self.roll = PianoRoll(before=8.0, after=0.6, follow=True, keep=20)
        right.addWidget(self.roll, 1)
        legend = QLabel('<span style="color:#4ade80">■</span> within 10¢ &nbsp; '
                        '<span style="color:#facc15">■</span> within 25¢ &nbsp; '
                        '<span style="color:#f87171">■</span> further off &nbsp;&nbsp;·&nbsp;&nbsp; '
                        '100¢ (cents) = one semitone. Scroll the graph to zoom.')
        legend.setObjectName('dim')
        right.addWidget(legend)
        root.addLayout(right, 1)

        self._last_voiced = 0.0
        self._tip_time = 0.0
        self._recent = deque(maxlen=18)
        self._set_tip('Sing a relaxed "ah" or "oo". The big letter is the note you\'re on, the needle '
                      'shows if you\'re a little high or low, and the graph draws your pitch over time.')
        engine.frames.connect(self.on_frames)
        engine.stability.connect(self.on_stab)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.roll.advance(time.perf_counter() - 0.03))
        self.timer.start(16)

    def _target_changed(self):
        t = self.target.currentData()
        self.note.set_target(t)
        self.roll.target_note = t

    def play_tone(self):
        t = self.target.currentData()
        if t is None:
            t = int(round(self.note.midi)) if self.note.midi is not None else 57
        p = self.engine.player
        p.play_oneshot(synth_note(t, 1.8, p.sr, self.store.settings.get('a4', 440.0)))

    def on_frames(self, fr):
        midi = fr['midi']
        t = self.target.currentData()
        ref = np.round(midi) if t is None else t
        e = (midi - ref) * 100
        self.roll.add_points(fr['wall'], midi, e)
        v = np.nonzero(~np.isnan(midi))[0]
        now = time.perf_counter()
        for i in range(len(midi)):
            if midi[i] != midi[i]:
                self._recent.clear()
            else:
                self._recent.append(midi[i])
        if len(v):
            i = v[-1]
            # average ~180 ms so vibrato doesn't make the needle swing wildly
            r = np.asarray(self._recent)
            if len(r):
                r = r[np.abs(r - r[-1]) < 1.0]
            m = float(r.mean()) if len(r) else float(midi[i])
            self.note.set_pitch(m, 440.0 * 2 ** ((m - 69) / 12) * self.store.settings.get('a4', 440.0) / 440.0)
            self._last_voiced = now
        elif now - self._last_voiced > 0.35:
            self.note.set_inactive()
            if now - self._last_voiced > 6 and now - self._tip_time > 6:
                self._set_tip('Waiting for you to sing. If nothing shows up while you sing, check the mic '
                              'level bar at the bottom and pick your mic in the Settings tab.')

    def _set_tip(self, text):
        self.tip.setText(text)
        self._tip_time = time.perf_counter()

    def on_stab(self, st):
        self.hold.setText(f"Held {st.get('held', 0):.1f} s   ·   best {st.get('best_hold', 0):.1f} s")
        if not st.get('active'):
            return
        if not st.get('ready'):
            self.stab_title.setText(st.get('label', '...'))
            return
        label = st['label']
        col = {'Rock steady': '#4ade80', 'Steady': '#4ade80', 'Vibrato': '#c084fc',
               'A bit shaky': '#facc15', 'Wobbly': '#f87171'}.get(label, '#e5e7eb')
        self.stab_title.setText(f'<span style="color:{col}">{label}</span>')
        self.stab_bar.setValue(int(st['score']))
        bits = []
        if st['vibrato']:
            rate, ext = st['vibrato']
            bits.append(f"vibrato {rate:.1f}×/sec, ±{ext:.0f}¢")
        else:
            bits.append(f"wobble ±{st['wobble']:.0f}¢")
        d = st['drift']
        if abs(d) > 35:
            bits.append(f"drifting {'up' if d > 0 else 'down'} {abs(d):.0f}¢/s")
        mc = st['mean_c']
        bits.append(f"{note_name(st['note'])} on average {abs(mc):.0f}¢ {'sharp' if mc > 0 else 'flat'}")
        self.stab_detail.setText('   ·   '.join(bits))

        now = time.perf_counter()
        if now - self._tip_time < 2.0 or st['held'] < 0.8:
            return
        if label == 'Wobbly' and not st['vibrato']:
            tip = ('Your pitch is wavering (warble). Try a softer volume and a slow, even stream of air, '
                   'like fogging a mirror. Relax your jaw and keep your shoulders down.')
        elif label == 'A bit shaky':
            tip = 'Close! Keep the airflow even right to the end of the note, and don\'t push harder to stay up.'
        elif abs(d) > 35:
            tip = (f"The note is sliding {'up (getting sharp)' if d > 0 else 'down (going flat)'} as you hold it. "
                   "Keep your breath support steady instead of letting it fade or surge.")
        elif mc < -20:
            tip = ('You\'re landing a bit flat. Think of the note as slightly higher than you expect, '
                   'keep the sound bright and lifted, and make sure you have enough breath.')
        elif mc > 20:
            tip = ('You\'re a bit sharp — often from pushing or tension. Relax, sing a little softer '
                   'and let the note settle down into place.')
        elif st['vibrato']:
            tip = ('That\'s vibrato — a regular, even wave in the pitch. It\'s a healthy sign when it '
                   'happens naturally on a steady, relaxed note. Warble is uneven; vibrato is regular.')
        else:
            tip = ('Nice and steady! Try holding it longer, then move up or down a semitone and see '
                   'if you can keep the line just as flat.')
        self._set_tip(tip)
