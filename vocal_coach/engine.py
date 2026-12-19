"""Central pitch engine: pulls mic audio, detects pitch, analyses stability and
feeds range statistics. Every tab listens to its signals."""
import time
from collections import deque

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from PySide6.QtCore import QObject, QTimer, Signal

from .audio_io import MicInput, Player, resolve_device
from .notes import hz_to_midi
from .pitch import FMAX, FMIN, frame_db, yin_batch
from .stability import StabilityAnalyzer

W = 2048


class PitchEngine(QObject):
    frames = Signal(object)     # dict of arrays: wall, midi (NaN = silent), hz, db
    stability = Signal(object)  # dict from StabilityAnalyzer.state()
    blocks = Signal(object)     # list of (wall_of_first_sample, samples) raw mic audio
    level = Signal(float)       # dBFS
    status = Signal(str)

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.mic = MicInput()
        self.player = Player()
        self.hop = 480
        self.analyzer = StabilityAnalyzer(100.0)
        self._reset_buffers()
        self._smooth = deque(maxlen=3)
        self.mic_ok = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(12)
        self._level = -90.0
        self._in_msg = self._out_msg = ''

    def _reset_buffers(self):
        self._buf = np.zeros(0, np.float32)
        self._buf_start = 0
        self._total = 0
        self._next = 0
        self._wall0 = None

    def start(self):
        self.start_output()
        self.start_input()

    def _emit_status(self):
        self.status.emit("   |   ".join(m for m in (self._in_msg, self._out_msg) if m))

    def start_output(self):
        s = self.store.settings
        try:
            self.player.start(resolve_device(s.get('output_device'), 'output', s.get('driver')))
            self._out_msg = ''
        except Exception as e:
            self._out_msg = str(e)
        self._emit_status()

    def start_input(self):
        s = self.store.settings
        try:
            self.mic.start(resolve_device(s.get('input_device'), 'input', s.get('driver')))
            self.hop = int(round(self.mic.sr / 100))
            self.analyzer = StabilityAnalyzer(self.mic.sr / self.hop)
            self._reset_buffers()
            self._smooth.clear()
            self.mic_ok = True
            self._in_msg = f"Listening to {self.mic.name} @ {self.mic.sr} Hz"
        except Exception as e:
            self.mic_ok = False
            self._in_msg = str(e)
        self._emit_status()

    def stop(self):
        self.mic.stop()
        self.player.close()

    def _tick(self):
        blocks = self.mic.drain()
        if not blocks:
            return
        sr = self.mic.sr
        out_blocks = []
        arrs = [self._buf]
        for wall, arr in blocks:
            idx = self._total
            if self._wall0 is None:
                self._wall0 = wall - idx / sr
            else:  # keep a smooth sample clock, gently corrected toward callback times
                err = wall - (self._wall0 + idx / sr)
                self._wall0 += err if abs(err) > 0.25 else err * 0.02
            self._total += len(arr)
            out_blocks.append((self._wall0 + idx / sr, arr))
            arrs.append(arr)
        self.blocks.emit(out_blocks)
        buf = np.concatenate(arrs)
        lvl = 20 * np.log10(np.sqrt(np.mean(np.square(blocks[-1][1]))) + 1e-9)
        self._level = max(lvl, self._level - 3)
        self.level.emit(self._level)

        hop = self.hop
        if self._total < self._next + W:
            self._buf = buf
            return
        n = (self._total - W - self._next) // hop + 1
        rel = (self._next - self._buf_start) + np.arange(n) * hop
        fr = sliding_window_view(buf, W)[rel].astype(np.float64)
        f0, conf = yin_batch(fr, sr)
        db = frame_db(fr)
        walls = self._wall0 + (self._next + np.arange(n) * hop + W / 2) / sr
        self._next += n * hop
        drop = self._next - self._buf_start
        self._buf = buf[drop:]
        self._buf_start = self._next

        s = self.store.settings
        a4 = float(s.get('a4', 440.0))
        voiced = (conf >= 0.75) & (db > float(s.get('noise_gate_db', -48))) & (f0 >= FMIN) & (f0 <= FMAX)
        raw = np.where(voiced, hz_to_midi(np.where(voiced, f0, 1.0), a4), np.nan)
        midi = np.empty(n)
        for i, v in enumerate(raw):
            if v != v:
                self._smooth.clear()
                midi[i] = np.nan
            else:
                if self._smooth and abs(v - self._smooth[-1]) > 6:
                    self._smooth.clear()  # big leap: don't median across it
                self._smooth.append(v)
                midi[i] = float(np.median(self._smooth))
        for w, m in zip(walls, midi):
            self.analyzer.push(w, m)
        st = self.analyzer.state()

        if s.get('track_range', True) and self.analyzer.age >= 0.15:
            dt = hop / sr
            steady = bool(st.get('steady'))
            for m in midi:
                if m == m:
                    note = int(round(m))
                    c = (m - note) * 100
                    self.store.add_note(note, dt, abs(c), c, steady)

        self.frames.emit({'wall': walls, 'midi': midi, 'hz': f0, 'db': db})
        self.stability.emit(st)

    def now(self):
        return time.perf_counter()
