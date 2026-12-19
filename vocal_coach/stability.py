"""Held-note analysis: steadiness, warble vs vibrato, drift and accuracy."""
import numpy as np


class StabilityAnalyzer:
    ATTACK = 0.15   # seconds ignored at the start of a note (the 'scoop')
    WINDOW = 1.2    # seconds analysed

    def __init__(self, rate=100.0):
        self.rate = rate
        self.best_hold = 0.0
        self.gap = 0
        self._reset()
        self.last = None

    def _reset(self):
        self.t, self.m = [], []
        self.pt, self.pm = [], []
        self.t0 = None

    @property
    def age(self):
        return (self.t[-1] - self.t0) if self.t else 0.0

    def push(self, wall, midi):
        if midi != midi:  # NaN = silence / unvoiced
            self.gap += 1
            if self.gap > 10 and self.t:
                self._reset()
            return
        self.gap = 0
        if self.t:
            ref = float(np.median(self.m[-20:]))
            if abs(midi - ref) > 1.25:
                self.pt.append(wall)
                self.pm.append(midi)
                if len(self.pt) >= 8:  # sustained jump -> a new note
                    pt, pm = self.pt, self.pm
                    self._reset()
                    self.t, self.m, self.t0 = pt, pm, pt[0]
                return
            if self.pt:
                self.t += self.pt
                self.m += self.pm
                self.pt, self.pm = [], []
        else:
            self.t0 = wall
        self.t.append(wall)
        self.m.append(midi)
        if len(self.t) > 600:
            del self.t[:200], self.m[:200]

    def state(self):
        if not self.t:
            self.last = {'active': False, 'best_hold': self.best_hold}
            return self.last
        held = self.age
        t = np.asarray(self.t)
        m = np.asarray(self.m)
        use = t >= self.t0 + self.ATTACK
        t, m = t[use], m[use]
        if len(t):
            w = t >= t[-1] - self.WINDOW
            t, m = t[w], m[w]
        st = {'active': True, 'held': held, 'best_hold': self.best_hold,
              'note': int(round(float(np.median(self.m[-30:])))), 'ready': False,
              'steady': False}
        if len(m) < 25:
            st['label'] = 'Listening...'
            self.last = st
            return st
        note = int(round(float(np.median(m))))
        cents = (m - note) * 100.0
        tt = t - t[0]
        slope, icpt = np.polyfit(tt, cents, 1)
        resid = cents - (slope * tt + icpt)
        wobble = float(resid.std())
        vib = None
        ratio = 0.0
        if len(resid) >= 50:
            n = len(resid)
            spec = np.abs(np.fft.rfft(resid * np.hanning(n), 512)) ** 2
            fr = np.fft.rfftfreq(512, 1.0 / self.rate)
            band = (fr >= 3.5) & (fr <= 8.5)
            total = (fr >= 1.0) & (fr <= 15.0)
            ratio = float(spec[band].sum() / max(spec[total].sum(), 1e-9))
            if ratio > 0.55 and wobble > 10:
                vib = (float(fr[band][np.argmax(spec[band])]), wobble * np.sqrt(2))
        if vib:
            label, score = 'Vibrato', float(np.clip(70 + 30 * ratio, 0, 100))
        elif wobble < 8:
            label, score = 'Rock steady', 100 - wobble
        elif wobble < 16:
            label, score = 'Steady', 100 - (wobble - 4) * 2.8
        elif wobble < 28:
            label, score = 'A bit shaky', 100 - (wobble - 4) * 2.8
        else:
            label, score = 'Wobbly', max(0.0, 100 - (wobble - 4) * 2.8)
        steady = bool(vib) or wobble < 20
        if steady and held > self.best_hold:
            self.best_hold = held
        st.update(note=note, ready=True, mean_c=float(cents.mean()), wobble=wobble,
                  drift=float(slope), vibrato=vib, label=label,
                  score=float(np.clip(score, 0, 100)), steady=steady,
                  best_hold=self.best_hold)
        self.last = st
        return st
