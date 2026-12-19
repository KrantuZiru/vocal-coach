"""Practice view (shared by Exercises and Sing Along): scrolling targets, scoring, takes."""
import os
import random
import re
import time

import numpy as np
import soundfile as sf
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QMessageBox, QProgressBar, QPushButton, QSlider, QSpinBox, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from .audio_io import AUDIO_EXTS, load_audio, resample, synth_note
from .notes import note_name, range_summary
from .pitch import analyze_signal, cache_key
from .store import CACHE, TAKES
from .widgets import PianoRoll, Target

STRICTNESS = [('Relaxed (±50¢)', 50.0), ('Normal (±35¢)', 35.0), ('Strict (±20¢)', 20.0)]


def fmt_time(s):
    s = max(0, int(s))
    return f"{s // 60}:{s % 60:02d}"


class PracticeView(QWidget):
    finished = Signal(dict)

    def __init__(self, engine, store, kind, octave_free=False, parent=None):
        super().__init__(parent)
        self.engine, self.store, self.kind = engine, store, kind
        self.player = engine.player
        self.tracks = []      # dicts: name, data, sr, gain
        self.target = None
        self.duration = 0.0
        self.title = ''
        self.take = None
        self.take_has = False
        self.review = False
        self._dirty = True
        self._was_playing = False
        self._last_song_t = None
        self.loop_a = self.loop_b = None
        self._dragging = False

        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        self.title_lbl = QLabel('Nothing loaded yet')
        self.title_lbl.setObjectName('h2')
        v.addWidget(self.title_lbl)

        tr = QHBoxLayout()
        self.play_btn = QPushButton('▶  Play')
        self.play_btn.setObjectName('primary')
        self.play_btn.clicked.connect(self.toggle_play)
        self.stop_btn = QPushButton('■  Back to start')
        self.stop_btn.clicked.connect(self.stop)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.sliderPressed.connect(lambda: setattr(self, '_dragging', True))
        self.slider.sliderReleased.connect(self._seek_release)
        self.time_lbl = QLabel('0:00 / 0:00')
        for wdg in (self.play_btn, self.stop_btn):
            tr.addWidget(wdg)
        tr.addWidget(self.slider, 1)
        tr.addWidget(self.time_lbl)
        v.addLayout(tr)

        opt = QHBoxLayout()
        self.a_btn = QPushButton('Set loop start')
        self.b_btn = QPushButton('Set loop end')
        self.loop_chk = QCheckBox('Loop')
        self.a_btn.clicked.connect(self._set_a)
        self.b_btn.clicked.connect(self._set_b)
        self.loop_chk.toggled.connect(self._apply_loop)
        self.loop_lbl = QLabel('')
        self.loop_lbl.setObjectName('dim')
        for wdg in (self.a_btn, self.b_btn, self.loop_chk, self.loop_lbl):
            opt.addWidget(wdg)
        opt.addStretch(1)
        self.oct_chk = QCheckBox('Any octave counts')
        self.oct_chk.setToolTip('Score the note name regardless of octave — use this when the original '
                                'singer is much higher or lower than your voice.')
        self.oct_chk.setChecked(octave_free)
        opt.addWidget(self.oct_chk)
        opt.addWidget(QLabel('Strictness'))
        self.strict = QComboBox()
        for name, tol in STRICTNESS:
            self.strict.addItem(name, tol)
        self.strict.currentIndexChanged.connect(lambda: setattr(self.roll, 'tol', self.tol))
        opt.addWidget(self.strict)
        v.addLayout(opt)

        self.vol_row = QHBoxLayout()
        v.addLayout(self.vol_row)

        self.roll = PianoRoll(before=4.0, after=6.0, follow=False)
        self.roll.tol = self.tol
        v.addWidget(self.roll, 1)

        sc = QFrame()
        sc.setObjectName('card')
        g = QGridLayout(sc)
        self.acc_lbl = QLabel('—')
        self.acc_lbl.setObjectName('big')
        self.acc_cap = QLabel('On pitch')
        self.acc_cap.setObjectName('caption')
        self.now_lbl = QLabel('')
        self.now_lbl.setObjectName('big')
        self.detail_lbl = QLabel('Press Play and sing along. The bars/line scrolling in from the right are the target; '
                                 'your voice is drawn in green/yellow/red.')
        self.detail_lbl.setWordWrap(True)
        self.detail_lbl.setObjectName('dim')
        g.addWidget(self.acc_cap, 0, 0)
        g.addWidget(self.acc_lbl, 1, 0)
        g.addWidget(self.now_lbl, 1, 1)
        g.addWidget(self.detail_lbl, 0, 2, 2, 1)
        g.setColumnStretch(2, 1)
        btns = QVBoxLayout()
        self.listen_btn = QPushButton('🎧  Listen back to my take')
        self.listen_btn.clicked.connect(self.listen_back)
        self.save_btn = QPushButton('💾  Save my take…')
        self.save_btn.clicked.connect(self.save_take)
        self.reset_btn = QPushButton('Reset score')
        self.reset_btn.clicked.connect(self.reset_score)
        for b in (self.listen_btn, self.save_btn, self.reset_btn):
            btns.addWidget(b)
        g.addLayout(btns, 0, 3, 2, 1)
        v.addWidget(sc)

        self.reset_score()
        self._update_enabled()
        engine.frames.connect(self.on_frames)
        engine.blocks.connect(self.on_blocks)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_ui)
        self.timer.start(16)

    # ---------- material ----------
    @property
    def tol(self):
        return float(self.strict.currentData())

    @property
    def owns_player(self):
        return self.player.owner is self

    def set_material(self, title, tracks, target, duration):
        if self.owns_player:
            self.player.pause()
            self.player.owner = None
        self.title = title
        self.title_lbl.setText(title)
        self.tracks = [dict(t) for t in tracks]
        self.target = target
        self.duration = float(duration)
        self.roll.target = target
        lo, hi = target.pitch_range()
        self.roll.set_range(lo - 4, hi + 4)
        self.roll.now = 0
        self.take = None
        self.take_has = False
        self.review = False
        self.loop_a = self.loop_b = None
        self.loop_chk.setChecked(False)
        self.loop_lbl.setText('')
        self._dirty = True
        self._pos = 0.0
        self._build_volume_row()
        self.reset_score()
        self._update_enabled()

    def _build_volume_row(self):
        while self.vol_row.count():
            it = self.vol_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for i, t in enumerate(self.tracks):
            self.vol_row.addWidget(QLabel(t['name']))
            s = QSlider(Qt.Horizontal)
            s.setRange(0, 100)
            s.setValue(int(t['gain'] * 100))
            s.setFixedWidth(150)
            s.valueChanged.connect(lambda val, i=i: self._set_gain(i, val / 100))
            self.vol_row.addWidget(s)
            self.vol_row.addSpacing(16)
        self.vol_row.addStretch(1)

    def _set_gain(self, i, g):
        self.tracks[i]['gain'] = g
        if self.owns_player:
            self.player.set_gain(i, g)

    def _ensure_loaded(self):
        if self.owns_player and not self._dirty:
            return
        psr = self.player.sr
        for t in self.tracks:
            if t['sr'] != psr:
                t['data'] = resample(t['data'], t['sr'], psr)
                t['sr'] = psr
        n = int(self.duration * psr) + psr
        if self.take is None or len(self.take) != n:
            self.take = np.zeros(n, np.float32)
            self.take_has = False
        lst = [(t['data'], t['gain']) for t in self.tracks] + [(self.take, 1.0 if self.review else 0.0)]
        pos = getattr(self, '_pos', 0.0)
        self.player.load(self, lst)
        self.player.seek(pos)
        self._apply_loop()
        self._dirty = False

    def _update_enabled(self):
        has = bool(self.tracks)
        for w in (self.play_btn, self.stop_btn, self.slider, self.a_btn, self.b_btn, self.loop_chk):
            w.setEnabled(has)
        self.listen_btn.setEnabled(self.take_has)
        self.save_btn.setEnabled(self.take_has)

    # ---------- transport ----------
    def toggle_play(self):
        if not self.tracks:
            return
        if self.owns_player and self.player.playing:
            self.player.pause()
            return
        if self.review:
            self._end_review()
        self._ensure_loaded()
        if self.player.position >= self.player.duration - 0.05:
            self.player.seek(0)
            self.reset_score()
        self.player.play()

    def stop(self):
        if self.owns_player:
            self.player.pause()
            self.player.seek(0)
        self._pos = 0.0
        if self.review:
            self._end_review()

    def _seek_release(self):
        self._dragging = False
        t = self.slider.value() / 1000 * self.duration
        self._pos = t
        if self.owns_player:
            self.player.seek(t)

    def _cur(self):
        return self.player.position if self.owns_player else getattr(self, '_pos', 0.0)

    def _set_a(self):
        self.loop_a = self._cur()
        self._loop_text()

    def _set_b(self):
        self.loop_b = self._cur()
        self._loop_text()
        if self.loop_a is not None and self.loop_b > self.loop_a:
            self.loop_chk.setChecked(True)
            self._apply_loop()

    def _loop_text(self):
        a = fmt_time(self.loop_a) if self.loop_a is not None else '?'
        b = fmt_time(self.loop_b) if self.loop_b is not None else '?'
        self.loop_lbl.setText(f'{a} → {b}')

    def _apply_loop(self):
        if not self.owns_player:
            return
        if self.loop_chk.isChecked() and self.loop_a is not None and self.loop_b is not None \
                and self.loop_b > self.loop_a:
            self.player.set_loop(self.loop_a, self.loop_b)
        else:
            self.player.set_loop(None, None)

    # ---------- takes ----------
    def listen_back(self):
        if not self.take_has:
            return
        self.review = True
        self._dirty = True
        self._pos = self.loop_a if (self.loop_chk.isChecked() and self.loop_a is not None) else 0.0
        self._ensure_loaded()
        self.player.play()
        self.listen_btn.setText('Listening… (press Back to start to stop)')

    def _end_review(self):
        self.review = False
        if self.owns_player:
            self.player.set_gain(len(self.tracks), 0.0)
        self.listen_btn.setText('🎧  Listen back to my take')

    def save_take(self):
        if not self.take_has:
            return
        safe = re.sub(r'[^\w\- ]+', '', self.title)[:60].strip() or 'take'
        default = str(TAKES / f"{safe} {time.strftime('%Y-%m-%d %H%M')}.wav")
        path, _ = QFileDialog.getSaveFileName(self, 'Save my take', default, 'WAV audio (*.wav)')
        if not path:
            return
        mixdown = QMessageBox.question(self, 'Save take', 'Include the backing/guide audio in the file?\n\n'
                                       'Yes = your voice mixed with the music\nNo = just your voice',
                                       QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
        out = self.take.copy()
        if mixdown:
            for t in self.tracks:
                n = min(len(out), len(t['data']))
                out[:n] += t['data'][:n] * t['gain']
        peak = np.max(np.abs(out)) + 1e-9
        if peak > 0.99:
            out = out / peak * 0.99
        sf.write(path, out, self.player.sr)

    def on_blocks(self, blocks):
        if not (self.owns_player and self.player.playing and not self.review) or self.take is None:
            return
        msr, psr = self.engine.mic.sr, self.player.sr
        off = self.store.settings.get('latency_offset_ms', 0) / 1000.0
        for wall, arr in blocks:
            st = self.player.song_time_at(wall)
            if st is None:
                continue
            st -= off
            data = resample(arr, msr, psr) if msr != psr else arr
            i = int(st * psr)
            if i < 0:
                data, i = data[-i:], 0
            j = min(len(self.take), i + len(data))
            if j > i:
                self.take[i:j] = data[:j - i]
                self.take_has = True

    # ---------- scoring ----------
    def reset_score(self):
        self._done_note = ''
        self.total = self.voiced = self.hits = 0
        self.sum_err = self.sum_abs = 0.0
        if self.target is not None:
            for s in self.target.segments:
                s['hits'] = s['total'] = 0
        self.roll.clear_points()
        self.acc_lbl.setText('—')
        self.now_lbl.setText('')

    def on_frames(self, fr):
        if not (self.owns_player and self.player.playing and not self.review) or self.target is None:
            return
        off = self.store.settings.get('latency_offset_ms', 0) / 1000.0
        tol = self.tol
        octave_free = self.oct_chk.isChecked()
        ts, ms, es = [], [], []
        for wall, m in zip(fr['wall'].tolist(), fr['midi'].tolist()):
            st = self.player.song_time_at(wall)
            if st is None:
                continue
            st -= off
            if self._last_song_t is not None and st < self._last_song_t - 0.25:
                self.roll.drop_from(st)  # looped / seeked back: clear the old line ahead
            self._last_song_t = st
            tm, kind, si = self.target.at(st)
            err = np.nan
            if m == m and tm == tm:
                err = (m - tm) * 100
                if octave_free:
                    err = (err + 600) % 1200 - 600
            if kind == 'sing' and tm == tm:
                self.total += 1
                seg = self.target.segments[si] if si >= 0 else None
                if seg is not None:
                    seg['total'] = seg.get('total', 0) + 1
                if m == m:
                    self.voiced += 1
                    self.sum_err += err
                    self.sum_abs += abs(err)
                    if abs(err) <= tol:
                        self.hits += 1
                        if seg is not None:
                            seg['hits'] = seg.get('hits', 0) + 1
            if m == m:
                disp = m
                if octave_free and tm == tm:
                    disp = m - 12 * round((m - tm) / 12)
                ts.append(st)
                ms.append(disp)
                es.append(err)  # NaN -> drawn grey (no target here)
                self._now_err = err
            else:
                ts.append(st)
                ms.append(np.nan)
                es.append(0.0)
                self._now_err = np.nan
        if ts:
            self.roll.add_points(ts, ms, es)

    def summary(self):
        if self.total < 30:
            return None
        acc = 100.0 * self.hits / self.total
        cover = 100.0 * self.voiced / self.total
        mean = self.sum_err / self.voiced if self.voiced else 0.0
        avg = self.sum_abs / self.voiced if self.voiced else 0.0
        return {'kind': self.kind, 'name': self.title, 'accuracy': round(acc, 1),
                'coverage': round(cover, 1), 'avg_cents': round(avg, 1), 'lean_cents': round(mean, 1)}

    def update_ui(self):
        if self.owns_player:
            pos = self.player.heard_now()
            self._pos = self.player.position
            playing = self.player.playing
        else:
            pos = getattr(self, '_pos', 0.0)
            playing = False
        self.roll.advance(pos)
        if not self._dragging and self.duration > 0:
            self.slider.setValue(int(1000 * min(pos, self.duration) / self.duration))
        self.time_lbl.setText(f'{fmt_time(min(pos, self.duration))} / {fmt_time(self.duration)}')
        self.play_btn.setText('❚❚  Pause' if playing else '▶  Play')
        self._update_enabled()

        if self.total >= 10 and not self.review:
            acc = 100.0 * self.hits / self.total
            self.acc_lbl.setText(f'{acc:.0f}%')
            mean = self.sum_err / self.voiced if self.voiced else 0
            avg = self.sum_abs / self.voiced if self.voiced else 0
            lean = 'right on average' if abs(mean) < 8 else \
                f"tending {abs(mean):.0f}¢ {'sharp' if mean > 0 else 'flat'}"
            self.detail_lbl.setText(f"Average {avg:.0f}¢ from the target, {lean}.   "
                                    f"You sang during {100 * self.voiced / self.total:.0f}% of the parts "
                                    f"meant to be sung." + self._done_note)
        if playing and self.target is not None and not self.review:
            tm, kind, _ = self.target.at(pos)
            e = getattr(self, '_now_err', np.nan)
            if kind == 'sing' and tm == tm and e == e:
                if abs(e) <= self.tol * 0.4:
                    self.now_lbl.setText('<span style="color:#4ade80">On it!</span>')
                elif abs(e) <= self.tol:
                    self.now_lbl.setText('<span style="color:#facc15">Close</span>')
                else:
                    self.now_lbl.setText(f'<span style="color:#f87171">{"Too high ↓" if e > 0 else "Too low ↑"}</span>')
            elif kind == 'listen':
                self.now_lbl.setText('<span style="color:#94a3b8">Listen…</span>')
            else:
                self.now_lbl.setText('')

        if self._was_playing and not playing and self.owns_player \
                and self.player.position >= self.player.duration - 0.05:
            if self.review:
                self._end_review()
            else:
                s = self.summary()
                if s:
                    self.store.add_result(s)
                    self.finished.emit(s)
                    self._done_note = '   ✔ Finished — result saved.'
        self._was_playing = playing


# ======================= Exercises =======================
PATTERNS = {
    'Pitch match (listen, then sing)': None,
    'Long tones (hold steady)': [0],
    'Five-note scale 1-2-3-4-5-4-3-2-1': [0, 2, 4, 5, 7, 5, 4, 2, 0],
    'Major scale up and down': [0, 2, 4, 5, 7, 9, 11, 12, 11, 9, 7, 5, 4, 2, 0],
    'Arpeggio 1-3-5-8-5-3-1': [0, 4, 7, 12, 7, 4, 0],
    'Octave jump 1-8-1': [0, 12, 0],
    'Thirds 1-3-2-4-3-5-4-2-1': [0, 4, 2, 5, 4, 7, 5, 2, 0],
}

DESCRIPTIONS = {
    'Pitch match (listen, then sing)': 'A note plays (grey box), then you sing it back (solid box). '
                                       'Trains your ear-to-voice connection — the core skill of singing in tune.',
    'Long tones (hold steady)': 'Hold each note for four beats as flat and steady as you can. '
                                'Great for fixing warble and building breath support.',
    'Five-note scale 1-2-3-4-5-4-3-2-1': 'The classic warm-up. Moves up a semitone each repeat so you '
                                         'gently explore your range.',
    'Major scale up and down': 'A full do-re-mi scale. Watch for the half-steps (3→4 and 7→8), '
                               'they\'re where most people drift.',
    'Arpeggio 1-3-5-8-5-3-1': 'Jumps between chord notes. Builds accuracy when leaping rather than stepping.',
    'Octave jump 1-8-1': 'Leap an octave and back. Good for connecting your lower and upper registers.',
    'Thirds 1-3-2-4-3-5-4-2-1': 'Skipping pattern that trains you to hear intervals, not just neighbours.',
}


def build_exercise(kind, root, reps, step, bpm, hear_first, guide, sr, a4, rand_lo, rand_hi):
    segs = []
    t = 2.0  # lead-in so the first note scrolls in
    beat = 60.0 / bpm
    if PATTERNS[kind] is None:
        rnd = random.Random()
        prev = None
        for _ in range(reps):
            n = rnd.randint(rand_lo, max(rand_lo, rand_hi))
            while prev is not None and n == prev and rand_hi > rand_lo:
                n = rnd.randint(rand_lo, rand_hi)
            prev = n
            segs.append({'t0': t, 't1': t + 1.3, 'midi': n, 'kind': 'listen'})
            t += 1.3 + 0.35
            segs.append({'t0': t, 't1': t + 2.4, 'midi': n, 'kind': 'sing'})
            t += 2.4 + 0.8
    else:
        pat = PATTERNS[kind]
        for r in range(reps):
            base = root + r * step
            durs = [beat] * len(pat)
            durs[-1] = beat * 2
            if len(pat) == 1:
                durs = [beat * 4]
            if hear_first:
                for d, iv in zip(durs, pat):
                    segs.append({'t0': t, 't1': t + d * 0.94, 'midi': base + iv, 'kind': 'listen'})
                    t += d
                t += beat
            for d, iv in zip(durs, pat):
                segs.append({'t0': t, 't1': t + d * 0.94, 'midi': base + iv, 'kind': 'sing'})
                t += d
            t += beat * 1.5
    duration = t + 1.0
    audio = np.zeros(int(duration * sr) + sr, np.float32)
    for s in segs:
        g = 0.45 if s['kind'] == 'listen' else (0.22 if guide else 0.0)
        if g <= 0:
            continue
        tone = synth_note(s['midi'], s['t1'] - s['t0'], sr, a4, g)
        i = int(s['t0'] * sr)
        audio[i:i + len(tone)] += tone
    return segs, audio, duration


def comfortable_center(store):
    items, reached, _ = range_summary(store.notes)
    if reached:
        return reached, int(np.median(reached))
    return [], 53


class ExercisesTab(QWidget):
    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        root = QHBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(12)

        panel = QFrame()
        panel.setObjectName('card')
        panel.setFixedWidth(330)
        pl = QVBoxLayout(panel)
        cap = QLabel('Exercise')
        cap.setObjectName('caption')
        pl.addWidget(cap)
        self.kind = QComboBox()
        for k in PATTERNS:
            self.kind.addItem(k)
        self.kind.currentIndexChanged.connect(self._kind_changed)
        pl.addWidget(self.kind)
        self.desc = QLabel()
        self.desc.setWordWrap(True)
        self.desc.setObjectName('dim')
        pl.addWidget(self.desc)

        form = QFormLayout()
        self.root_note = QComboBox()
        for m in range(33, 82):
            self.root_note.addItem(note_name(m), m)
        form.addRow('Starting note', self.root_note)
        self.reps = QSpinBox()
        self.reps.setRange(1, 16)
        self.reps.setValue(5)
        form.addRow('Repeats', self.reps)
        self.step = QComboBox()
        self.step.addItem('Go up a semitone', 1)
        self.step.addItem('Stay on the same note', 0)
        self.step.addItem('Go down a semitone', -1)
        form.addRow('Each repeat', self.step)
        self.bpm = QSpinBox()
        self.bpm.setRange(40, 160)
        self.bpm.setValue(80)
        self.bpm.setSuffix(' bpm')
        form.addRow('Speed', self.bpm)
        pl.addLayout(form)
        self.hear_first = QCheckBox('Hear the pattern first')
        self.hear_first.setChecked(True)
        self.guide = QCheckBox('Quiet guide tone while I sing')
        self.guide.setChecked(True)
        pl.addWidget(self.hear_first)
        pl.addWidget(self.guide)
        self.range_lbl = QLabel()
        self.range_lbl.setWordWrap(True)
        self.range_lbl.setObjectName('dim')
        pl.addWidget(self.range_lbl)
        go = QPushButton('Build exercise')
        go.setObjectName('primary')
        go.clicked.connect(self.build)
        pl.addWidget(go)
        pl.addSpacing(10)
        cap2 = QLabel('Recent results')
        cap2.setObjectName('caption')
        pl.addWidget(cap2)
        self.hist = QListWidget()
        pl.addWidget(self.hist, 1)
        root.addWidget(panel)

        self.view = PracticeView(engine, store, 'exercise', octave_free=False)
        self.view.finished.connect(lambda s: self._refresh_history())
        root.addWidget(self.view, 1)
        self._kind_changed()
        self.suggest_root()
        self._refresh_history()

    def suggest_root(self):
        reached, center = comfortable_center(self.store)
        root = (reached[0] + 2) if reached else center - 4
        i = self.root_note.findData(int(root))
        if i >= 0:
            self.root_note.setCurrentIndex(i)
        if reached:
            self.range_lbl.setText(f"Based on your range map, your steady notes are "
                                   f"{note_name(reached[0])}–{note_name(reached[-1])}.")
        else:
            self.range_lbl.setText('Tip: sing in the Live tab or run a range test first and the starting '
                                   'note will be picked for your voice.')

    def _kind_changed(self):
        k = self.kind.currentText()
        self.desc.setText(DESCRIPTIONS.get(k, ''))
        pm = PATTERNS[k] is None
        self.hear_first.setEnabled(not pm)
        self.step.setEnabled(not pm)
        self.bpm.setEnabled(not pm)

    def build(self):
        k = self.kind.currentText()
        root = int(self.root_note.currentData())
        reached, _ = comfortable_center(self.store)
        if reached and len(reached) >= 5:
            lo, hi = reached[0] + 1, reached[-1] - 1
        else:
            lo, hi = root, root + 9
        sr = self.engine.player.sr
        segs, audio, dur = build_exercise(k, root, self.reps.value(), int(self.step.currentData()),
                                          self.bpm.value(), self.hear_first.isChecked(), self.guide.isChecked(),
                                          sr, float(self.store.settings.get('a4', 440.0)), lo, hi)
        self.view.set_material(k, [{'name': 'Guide tone', 'data': audio, 'sr': sr, 'gain': 0.9}],
                               Target(segments=segs), dur)

    def _refresh_history(self):
        self.hist.clear()
        rows = [h for h in self.store.data['history'] if h.get('kind') == 'exercise'][-12:]
        for h in reversed(rows):
            self.hist.addItem(f"{h['accuracy']:.0f}%  ·  {h['name'][:26]}  ·  {h['date'][5:]}")


# ======================= Sing along =======================
UUID_RE = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}_+', re.I)


def pretty_name(path):
    base = os.path.splitext(os.path.basename(path))[0]
    base = UUID_RE.sub('', base)
    if base.startswith('web_output_'):
        return 'Applio converted output'
    return base.replace('_', ' ').strip()


class LoadWorker(QThread):
    progress = Signal(int)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, path, analyze, a4):
        super().__init__()
        self.path, self.analyze, self.a4 = path, analyze, a4

    def run(self):
        try:
            x, sr = load_audio(self.path)
            res = {'path': self.path, 'data': x, 'sr': sr, 'name': pretty_name(self.path)}
            if self.analyze:
                cf = CACHE / (cache_key(self.path, self.a4) + '.npz')
                if cf.exists():
                    z = np.load(cf)
                    res['contour'] = (z['t'], z['m'])
                else:
                    t, m = analyze_signal(x, sr, self.a4, progress=lambda f: self.progress.emit(int(f * 100)))
                    np.savez_compressed(cf, t=t, m=m)
                    res['contour'] = (t, m)
            self.progress.emit(100)
            self.done.emit(res)
        except Exception as e:
            self.failed.emit(f"{type(e).__name__}: {e}")


class ApplioBrowser(QDialog):
    """Pick audio from Applio's audio folder (vocal splits, uploads and conversions)."""

    def __init__(self, store, purpose, parent=None):
        super().__init__(parent)
        self.store = store
        self.setWindowTitle(f'Choose {purpose} from Applio')
        self.resize(820, 520)
        self.selected = None
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.dir_lbl = QLabel()
        self.dir_lbl.setObjectName('dim')
        top.addWidget(self.dir_lbl, 1)
        ch = QPushButton('Change folder…')
        ch.clicked.connect(self.change_dir)
        top.addWidget(ch)
        v.addLayout(top)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(['Name', 'Kind', 'Length', 'Modified', 'File'])
        self.tree.setRootIsDecorated(False)
        self.tree.setSortingEnabled(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.itemDoubleClicked.connect(lambda *_: self.accept_sel())
        v.addWidget(self.tree, 1)
        row = QHBoxLayout()
        self.prev_btn = QPushButton('▶  Preview 15 s')
        self.prev_btn.clicked.connect(self.preview)
        row.addWidget(self.prev_btn)
        row.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.Open | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept_sel)
        bb.rejected.connect(self.reject)
        row.addWidget(bb)
        v.addLayout(row)
        self.populate()

    def change_dir(self):
        d = QFileDialog.getExistingDirectory(self, 'Applio audio folder', self.store.settings.get('applio_dir', ''))
        if d:
            self.store.settings['applio_dir'] = d
            self.store.save()
            self.populate()

    def populate(self):
        d = self.store.settings.get('applio_dir', '')
        self.dir_lbl.setText(d or 'No Applio folder set — click "Change folder…"')
        self.tree.clear()
        if not d or not os.path.isdir(d):
            return
        skip = ('sliced_audios', '_16k', 'datasets', 'logs')
        for dirpath, dirs, files in os.walk(d):
            dirs[:] = [x for x in dirs if x not in skip]
            for f in files:
                if not f.lower().endswith(AUDIO_EXTS):
                    continue
                p = os.path.join(dirpath, f)
                try:
                    info = sf.info(p)
                    length = fmt_time(info.duration)
                except Exception:
                    continue
                low = f.lower()
                if low.startswith('web_output'):
                    kind = 'Converted output'
                elif 'vocal' in low:
                    kind = 'Vocal split'
                elif 'instrument' in low or 'inst' in low or 'backing' in low:
                    kind = 'Instrumental'
                elif '_uploads' in dirpath:
                    kind = 'Upload'
                else:
                    kind = 'Audio'
                it = QTreeWidgetItem([pretty_name(p), kind, length,
                                      time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(p))), f])
                it.setData(0, Qt.UserRole, p)
                it.setToolTip(4, p)
                self.tree.addTopLevelItem(it)
        self.tree.sortItems(3, Qt.DescendingOrder)

    def preview(self):
        it = self.tree.currentItem()
        if not it:
            return
        p = self.parent().engine.player if hasattr(self.parent(), 'engine') else None
        if p is None:
            return
        try:
            info = sf.info(it.data(0, Qt.UserRole))
            start = int(min(info.duration * 0.3, 30) * info.samplerate)
            x, _ = sf.read(it.data(0, Qt.UserRole), start=start, frames=int(15 * info.samplerate),
                           dtype='float32', always_2d=True)
            p.play_oneshot(resample(x.mean(axis=1), info.samplerate, p.sr) * 0.8)
        except Exception as e:
            QMessageBox.warning(self, 'Preview', str(e))

    def accept_sel(self):
        it = self.tree.currentItem()
        if it:
            self.selected = it.data(0, Qt.UserRole)
            self.accept()

    def done(self, r):
        p = self.parent().engine.player if hasattr(self.parent(), 'engine') else None
        if p is not None:
            p.stop_oneshot()
        super().done(r)


class SingAlongTab(QWidget):
    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        self.vocal = None
        self.backing = None
        self.worker = None
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)

        src = QFrame()
        src.setObjectName('card')
        g = QGridLayout(src)
        g.addWidget(QLabel('<b>Vocal track</b> (sets the notes to sing)'), 0, 0)
        self.vocal_lbl = QLabel('none')
        self.vocal_lbl.setObjectName('dim')
        g.addWidget(self.vocal_lbl, 0, 1)
        b1 = QPushButton('From Applio…')
        b1.clicked.connect(lambda: self.pick('vocal', True))
        b2 = QPushButton('Open file…')
        b2.clicked.connect(lambda: self.pick('vocal', False))
        g.addWidget(b1, 0, 2)
        g.addWidget(b2, 0, 3)
        g.addWidget(QLabel('<b>Backing / instrumental</b> (optional)'), 1, 0)
        self.back_lbl = QLabel('none')
        self.back_lbl.setObjectName('dim')
        g.addWidget(self.back_lbl, 1, 1)
        b3 = QPushButton('From Applio…')
        b3.clicked.connect(lambda: self.pick('backing', True))
        b4 = QPushButton('Open file…')
        b4.clicked.connect(lambda: self.pick('backing', False))
        g.addWidget(b3, 1, 2)
        g.addWidget(b4, 1, 3)
        self.prog = QProgressBar()
        self.prog.setVisible(False)
        self.prog.setFormat('Reading the melody… %p%')
        g.addWidget(self.prog, 2, 0, 1, 4)
        g.setColumnStretch(1, 1)
        hint = QLabel('Use the <b>vocal split</b> from Applio/UVR as the vocal track — the app reads its melody '
                      'and shows it as the line to follow. Add the instrumental to sing over the music. '
                      '<b>Wear headphones</b> so the mic only hears you.')
        hint.setWordWrap(True)
        hint.setObjectName('dim')
        g.addWidget(hint, 3, 0, 1, 4)
        root.addWidget(src)

        self.view = PracticeView(engine, store, 'song', octave_free=True)
        root.addWidget(self.view, 1)

    def pick(self, which, applio):
        if applio:
            dlg = ApplioBrowser(self.store, 'a vocal track' if which == 'vocal' else 'a backing track', self)
            if dlg.exec() != QDialog.Accepted or not dlg.selected:
                return
            path = dlg.selected
        else:
            start = self.store.settings.get('last_dir', '') or self.store.settings.get('applio_dir', '')
            path, _ = QFileDialog.getOpenFileName(self, 'Open audio', start,
                                                  'Audio (*.wav *.flac *.mp3 *.ogg *.aiff *.aif)')
            if not path:
                return
            self.store.settings['last_dir'] = os.path.dirname(path)
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, 'Busy', 'Still loading the previous file — one moment.')
            return
        self.worker = LoadWorker(path, which == 'vocal', float(self.store.settings.get('a4', 440.0)))
        self.worker.progress.connect(self.prog.setValue)
        self.worker.done.connect(lambda r: self._loaded(which, r))
        self.worker.failed.connect(self._failed)
        self.prog.setValue(0)
        self.prog.setFormat('Reading the melody… %p%' if which == 'vocal' else 'Loading… %p%')
        self.prog.setVisible(True)
        self.worker.start()

    def _failed(self, msg):
        self.prog.setVisible(False)
        QMessageBox.warning(self, 'Could not load audio',
                            f'{msg}\n\nSupported formats: WAV, FLAC, MP3, OGG, AIFF.')

    def _loaded(self, which, res):
        self.prog.setVisible(False)
        if which == 'vocal':
            self.vocal = res
            voiced = np.mean(~np.isnan(res['contour'][1])) * 100
            self.vocal_lbl.setText(f"{res['name']}   ({fmt_time(len(res['data']) / res['sr'])}, "
                                   f"melody found in {voiced:.0f}% of it)")
        else:
            self.backing = res
            self.back_lbl.setText(f"{res['name']}   ({fmt_time(len(res['data']) / res['sr'])})")
        self._apply()

    def _apply(self):
        if self.vocal is None:
            return
        tracks = [{'name': 'Guide vocal', 'data': self.vocal['data'], 'sr': self.vocal['sr'],
                   'gain': 0.35 if self.backing else 0.7}]
        dur = len(self.vocal['data']) / self.vocal['sr']
        if self.backing is not None:
            tracks.append({'name': 'Backing', 'data': self.backing['data'], 'sr': self.backing['sr'],
                           'gain': 0.8})
            dur = max(dur, len(self.backing['data']) / self.backing['sr'])
        title = self.vocal['name'] + (f"  +  {self.backing['name']}" if self.backing else '')
        self.view.set_material(title, tracks, Target(contour=self.vocal['contour']), dur)
