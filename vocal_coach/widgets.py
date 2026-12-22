"""Custom-painted widgets: note display, scrolling pitch roll, range keyboard."""
import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QToolTip, QWidget

from .notes import NOTE_NAMES, is_black, note_name
from .theme import T

GOOD = QColor('#4ade80')
OK = QColor('#facc15')
BAD = QColor('#f87171')
ORANGE = QColor('#fb923c')
VIB = QColor('#c084fc')


def err_color(cents, tol=25.0):
    a = abs(cents)
    if a <= tol * 0.4:
        return GOOD
    if a <= tol:
        return OK
    return BAD


def mix(a, b, t):
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t), int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def font(px, bold=False):
    f = QFont(T.FAMILY)
    f.setPixelSize(max(1, int(px)))
    f.setBold(bold)
    return f


def smoothing_tau(v):
    """Slider 0..100 -> time constant in seconds: 0 is nearly raw (15 ms), 100 is very calm (0.6 s)."""
    return 0.015 * 40 ** (max(0.0, min(100.0, float(v))) / 100.0)


class PitchSmoother:
    """Calms the needle without lagging behind real note changes: small wobbles are averaged
    away, but a jump of more than a semitone that lasts ~40 ms snaps straight to the new note."""

    def __init__(self, store):
        self.store = store
        self.reset()

    def reset(self):
        self.value = None
        self._far = 0
        self._gap = 0.0

    def push(self, m, dt):
        if m != m:
            self._gap += dt
            if self._gap > 0.12:
                self.reset()
            return self.value
        self._gap = 0.0
        if self.value is None:
            self.value = float(m)
        elif abs(m - self.value) > 1.0:
            self._far += 1
            if self._far * dt >= 0.04:
                self.value, self._far = float(m), 0
        else:
            self._far = 0
            tau = smoothing_tau(self.store.settings.get('smoothing', 60))
            self.value += (1.0 - math.exp(-dt / tau)) * (m - self.value)
        return self.value


class SmoothingSlider(QWidget):
    """'Needle smoothing' slider; every copy edits the same setting."""

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel('Needle smoothing'))
        lo = QLabel('Fast')
        lo.setObjectName('dim')
        h.addWidget(lo)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.setToolTip('Slide right if the needle jumps around too much to read, left if it '
                               'feels slow to follow you')
        h.addWidget(self.slider, 1)
        hi = QLabel('Calm')
        hi.setObjectName('dim')
        h.addWidget(hi)
        self.slider.valueChanged.connect(self._changed)
        self.sync()

    def sync(self):
        self.slider.blockSignals(True)
        self.slider.setValue(int(self.store.settings.get('smoothing', 60)))
        self.slider.blockSignals(False)

    def showEvent(self, ev):
        super().showEvent(ev)
        self.sync()

    def _changed(self, v):
        self.store.settings['smoothing'] = int(v)
        self.store.dirty = True


class NoteDisplay(QWidget):
    """Big note name + cents gauge."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.midi = None
        self.hz = 0.0
        self.target = None
        self.active = False
        self.setMinimumSize(300, 250)

    def set_pitch(self, midi, hz):
        self.midi, self.hz, self.active = float(midi), float(hz), True
        self.update()

    def set_inactive(self):
        if self.active:
            self.active = False
            self.update()

    def set_target(self, t):
        self.target = t
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(T.PANEL)
        p.drawRoundedRect(QRectF(0, 0, w, h), T.CARD_RADIUS, T.CARD_RADIUS)
        if self.midi is None:
            p.setPen(T.DIM)
            p.setFont(font(h * 0.25, True))
            p.drawText(QRectF(0, 0, w, h * 0.62), Qt.AlignCenter, '—')
            p.setFont(font(15))
            p.drawText(QRectF(0, h * 0.62, w, h * 0.3), Qt.AlignCenter, 'Sing an "ah" at a comfortable pitch')
            return
        ref = self.target if self.target is not None else round(self.midi)
        cents = (self.midi - ref) * 100.0
        n = int(round(self.midi))
        col = err_color(cents) if self.active else T.DIM
        name, octv = NOTE_NAMES[n % 12], str(n // 12 - 1)
        big, small = font(h * 0.34, True), font(h * 0.15, True)
        fmb, fms = QFontMetricsF(big), QFontMetricsF(small)
        tw = fmb.horizontalAdvance(name) + fms.horizontalAdvance(octv) + 4
        x0 = (w - tw) / 2
        base = h * 0.43
        p.setPen(col)
        p.setFont(big)
        p.drawText(QPointF(x0, base), name)
        p.setFont(small)
        p.drawText(QPointF(x0 + fmb.horizontalAdvance(name) + 4, base), octv)
        p.setPen(T.DIM)
        p.setFont(font(13))
        sub = f"{self.hz:.1f} Hz"
        if self.target is not None:
            sub += f"   ·   target {note_name(self.target)}"
        p.drawText(QRectF(0, base + 4, w, 22), Qt.AlignHCenter | Qt.AlignTop, sub)

        # gauge
        m = 26
        gx, gw = m, w - 2 * m
        gy, gh = h * 0.70, 22
        cx = gx + gw / 2

        def cx_of(c):
            return cx + max(-50, min(50, c)) / 50 * gw / 2

        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 14))
        p.drawRoundedRect(QRectF(gx, gy, gw, gh), 6, 6)
        p.setBrush(QColor(250, 204, 21, 40))
        p.drawRect(QRectF(cx_of(-25), gy, cx_of(25) - cx_of(-25), gh))
        p.setBrush(QColor(74, 222, 128, 70))
        p.drawRect(QRectF(cx_of(-10), gy, cx_of(10) - cx_of(-10), gh))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.setFont(font(10))
        for c in (-50, -25, -10, 0, 10, 25, 50):
            x = cx_of(c)
            p.drawLine(QPointF(x, gy + gh), QPointF(x, gy + gh + 4))
            if c in (-50, 0, 50):
                p.setPen(T.DIM)
                p.drawText(QRectF(x - 20, gy + gh + 4, 40, 14), Qt.AlignCenter, f"{c:+d}" if c else "0")
                p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        nx = cx_of(cents)
        p.setPen(QPen(col, 4, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(nx, gy - 6), QPointF(nx, gy + gh + 6))
        p.setPen(col)
        p.setFont(font(15, True))
        if abs(cents) <= 5:
            txt = 'In tune'
        elif abs(cents) > 50 and self.target is not None:
            semis = self.midi - self.target
            txt = f"{abs(semis):.1f} semitones {'above' if semis > 0 else 'below'} target"
        else:
            txt = f"{abs(cents):.0f}¢ {'sharp (too high)' if cents > 0 else 'flat (too low)'}"
        p.drawText(QRectF(0, gy - 30, w, 24), Qt.AlignCenter, txt)


class Target:
    """What the singer should be singing: note segments (exercises) or a contour (songs)."""

    def __init__(self, segments=None, contour=None):
        self.segments = segments or []
        self.contour = contour
        self._starts = np.array([s['t0'] for s in self.segments]) if self.segments else None
        if contour is not None:
            t, _ = contour
            self._hop = float(t[1] - t[0]) if len(t) > 1 else 0.01

    def at(self, t):
        """-> (midi or NaN, kind or None, segment index)"""
        if self.segments:
            i = int(np.searchsorted(self._starts, t, side='right')) - 1
            if i >= 0:
                s = self.segments[i]
                if t <= s['t1']:
                    return s['midi'], s['kind'], i
            return np.nan, None, -1
        if self.contour is not None:
            tt, mm = self.contour
            i = int(round(t / self._hop))
            if 0 <= i < len(mm):
                return mm[i], 'sing', -1
        return np.nan, None, -1

    def pitch_range(self):
        if self.segments:
            ms = [s['midi'] for s in self.segments]
            return min(ms), max(ms)
        if self.contour is not None and np.any(~np.isnan(self.contour[1])):
            mm = self.contour[1]
            return float(np.nanpercentile(mm, 2)), float(np.nanpercentile(mm, 98))
        return 48, 72


class PianoRoll(QWidget):
    """Scrolling pitch-over-time view with note rows."""

    GUT = 44

    def __init__(self, before=8.0, after=0.5, follow=True, keep=None, parent=None):
        super().__init__(parent)
        self.before, self.after, self.follow, self.keep = before, after, follow, keep
        self.now = 0.0
        self.span = 20.0
        self.lo, self.hi = 47.0, 67.0
        self.tol = 25.0
        self.target = None
        self.target_note = None
        self.clear_points()
        self.setMinimumHeight(220)

    def clear_points(self):
        self.t = np.zeros(0)
        self.m = np.zeros(0)
        self.e = np.zeros(0)
        self.update()

    def add_points(self, t, m, e):
        self.t = np.concatenate([self.t, np.asarray(t, float)])
        self.m = np.concatenate([self.m, np.asarray(m, float)])
        self.e = np.concatenate([self.e, np.asarray(e, float)])

    def drop_from(self, t0):
        keep = self.t < t0
        self.t, self.m, self.e = self.t[keep], self.m[keep], self.e[keep]

    def set_range(self, lo, hi):
        self.lo, self.hi = float(lo), float(hi)
        self.span = self.hi - self.lo
        self.update()

    def wheelEvent(self, ev):
        k = 0.88 if ev.angleDelta().y() > 0 else 1.14
        c = (self.lo + self.hi) / 2
        self.span = float(np.clip(self.span * k, 7, 60))
        self.lo, self.hi = c - self.span / 2, c + self.span / 2
        self.update()

    def advance(self, now):
        self.now = now
        if self.keep and len(self.t) and self.t[0] < now - self.keep:
            k = self.t >= now - self.keep
            self.t, self.m, self.e = self.t[k], self.m[k], self.e[k]
        if self.follow:
            recent = (self.t > now - 2.5) & ~np.isnan(self.m)
            c = None
            if recent.any():
                c = float(np.median(self.m[recent]))
            elif self.target_note is not None:
                c = float(self.target_note)
            if c is not None:
                margin = self.span * 0.22
                if c < self.lo + margin or c > self.hi - margin:
                    want = c - self.span / 2
                    self.lo += (want - self.lo) * 0.12
                    self.hi = self.lo + self.span
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h, gut = self.width(), self.height(), self.GUT
        p.fillRect(self.rect(), T.BG)
        lo, hi = self.lo, self.hi
        t0, t1 = self.now - self.before, self.now + self.after
        pw = w - gut
        semih = h / (hi - lo)

        def ym(m):
            return h - (m - lo) / (hi - lo) * h

        def xt(t):
            return gut + (t - t0) / (t1 - t0) * pw

        p.setFont(font(11))
        for n in range(int(math.floor(lo)) - 1, int(math.ceil(hi)) + 2):
            yt, yb = ym(n + 0.5), ym(n - 0.5)
            if is_black(n):
                p.fillRect(QRectF(gut, yt, pw, yb - yt), T.ROW_BLACK)
            strong = n % 12 == 0
            p.setPen(QPen(T.GRID_STRONG if strong else T.GRID, 1))
            p.drawLine(QPointF(gut, yb), QPointF(w, yb))
        p.fillRect(QRectF(0, 0, gut, h), T.GUTTER)
        for n in range(int(math.floor(lo)), int(math.ceil(hi)) + 1):
            if is_black(n) and semih < 15:
                continue
            if semih < 15 and n % 12 not in (0, 4, 7):
                continue
            p.setPen(T.TEXT if n % 12 == 0 else T.DIM)
            p.setFont(font(11, n % 12 == 0))
            p.drawText(QRectF(2, ym(n) - 8, gut - 6, 16), Qt.AlignRight | Qt.AlignVCenter, note_name(n))

        p.setClipRect(QRectF(gut, 0, pw, h))
        if self.target is not None:
            self._paint_target(p, xt, ym, t0, t1, semih)
        if self.target_note is not None:
            y = ym(self.target_note)
            p.fillRect(QRectF(gut, ym(self.target_note + 0.25), pw, semih * 0.5), QColor(*T.TARGET, 40))
            p.setPen(QPen(T.ACC, 1.5, Qt.DashLine))
            p.drawLine(QPointF(gut, y), QPointF(w, y))

        if len(self.t):
            idx = np.nonzero((self.t >= t0 - 0.1) & (self.t <= t1))[0]
            if len(idx):
                ae = np.abs(self.e[idx])
                cls = np.where(np.isnan(ae), 3,
                               np.where(ae <= self.tol * 0.4, 0, np.where(ae <= self.tol, 1, 2))).tolist()
                ts, ms = self.t[idx].tolist(), self.m[idx].tolist()
                paths = [QPainterPath(), QPainterPath(), QPainterPath(), QPainterPath()]
                prev = None
                for tt, mm, cc in zip(ts, ms, cls):
                    if mm != mm:
                        prev = None
                        continue
                    x, y = xt(tt), ym(mm)
                    if prev is not None and 0 < tt - prev[2] < 0.06 and abs(mm - prev[3]) < 2.5:
                        paths[cc].moveTo(prev[0], prev[1])
                        paths[cc].lineTo(x, y)
                    else:
                        paths[cc].addEllipse(QPointF(x, y), 1.6, 1.6)
                    prev = (x, y, tt, mm)
                for path, col in zip(paths, (GOOD, OK, BAD, QColor('#94a3b8'))):
                    p.setPen(QPen(col, 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                    p.setBrush(Qt.NoBrush)
                    p.drawPath(path)
        x = xt(self.now)
        p.setPen(QPen(QColor(*T.NOW, 110), 1.5))
        p.drawLine(QPointF(x, 0), QPointF(x, h))

    def _paint_target(self, p, xt, ym, t0, t1, semih):
        tg = self.target
        for s in tg.segments:
            if s['t1'] < t0 or s['t0'] > t1:
                continue
            r = QRectF(xt(s['t0']), ym(s['midi'] + 0.42), xt(s['t1']) - xt(s['t0']), semih * 0.84)
            if s['kind'] == 'listen':
                p.setBrush(QColor(148, 163, 184, 35))
                p.setPen(QPen(QColor(148, 163, 184, 150), 1.2, Qt.DashLine))
            else:
                tot = s.get('total', 0)
                if tot > 10 and s['t1'] < self.now:
                    sc = s.get('hits', 0) / tot
                    c = GOOD if sc >= 0.7 else OK if sc >= 0.4 else BAD
                    p.setBrush(QColor(c.red(), c.green(), c.blue(), 70))
                    p.setPen(QPen(c, 1.4))
                else:
                    p.setBrush(QColor(*T.TARGET, 90))
                    p.setPen(QPen(QColor(*T.TARGET, 220), 1.4))
            p.drawRoundedRect(r, 5, 5)
            if r.width() > 34 and semih >= 12:
                p.setPen(T.TEXT if s['kind'] == 'sing' else T.DIM)
                p.setFont(font(min(12, semih * 0.7)))
                label = note_name(s['midi']) + ('  listen' if s['kind'] == 'listen' and r.width() > 90 else '')
                p.drawText(r.adjusted(6, 0, 0, 0), Qt.AlignLeft | Qt.AlignVCenter, label)
        if tg.contour is not None:
            tt, mm = tg.contour
            i0 = max(int(np.searchsorted(tt, t0)) - 1, 0)
            i1 = int(np.searchsorted(tt, t1)) + 1
            step = 2 if (i1 - i0) > 1500 else 1
            path = QPainterPath()
            pen_down = False
            last = None
            for t, m in zip(tt[i0:i1:step].tolist(), mm[i0:i1:step].tolist()):
                if m != m:
                    pen_down = False
                    continue
                if pen_down and abs(m - last) < 2.5:
                    path.lineTo(xt(t), ym(m))
                else:
                    path.moveTo(xt(t), ym(m))
                    path.lineTo(xt(t) + 0.1, ym(m))
                    pen_down = True
                last = m
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(*T.TARGET, 70), max(6.0, semih * 0.9), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)
            p.setPen(QPen(QColor(*T.TARGET, 230), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)


class RangeKeyboard(QWidget):
    """Piano keyboard coloured by how well each note has been sung."""

    LO, HI = 28, 96  # E1 .. C7

    def __init__(self, parent=None):
        super().__init__(parent)
        self.stats = {}
        self.reached = []
        self.touched = []
        self.voice = None
        self.setMouseTracking(True)
        self.setMinimumHeight(210)
        self._rects = []

    def set_data(self, stats, reached, touched, voice):
        self.stats, self.reached, self.touched, self.voice = stats, reached, touched, voice
        self.update()

    def _color(self, n, black):
        base = T.KEY_BLACK if black else T.KEY_WHITE
        e = self.stats.get(n)
        if not e or e['sec'] < 0.25:
            return base
        avg = e['abs'] / max(e['sec'], 1e-6)
        if e['steady'] >= 0.5:
            q = GOOD if avg <= 20 else OK if avg <= 35 else ORANGE
            s = min(1.0, 0.5 + e['steady'] / 8)
        else:
            q, s = ORANGE, 0.5
        return mix(base, q, s)

    def _layout(self, w, top, kh):
        whites = [n for n in range(self.LO, self.HI + 1) if not is_black(n)]
        ww = w / len(whites)
        rects, wi = [], 0
        for n in range(self.LO, self.HI + 1):
            if not is_black(n):
                rects.append((n, QRectF(wi * ww, top, ww, kh), False))
                wi += 1
        for n in range(self.LO, self.HI + 1):
            if is_black(n):
                rects.append((n, QRectF(wi_of(n, self.LO) * ww - ww * 0.3, top, ww * 0.6, kh * 0.62), True))
        return rects, ww

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        top = 62
        kh = h - top - 4
        rects, ww = self._layout(w, top, kh)
        self._rects = rects
        xs = {n: r.center().x() for n, r, _ in rects}
        for n, r, black in rects:
            p.setPen(QPen(T.KEY_EDGE, 1))
            p.setBrush(self._color(n, black))
            p.drawRoundedRect(r.adjusted(0.5, 0, -0.5, 0), 3, 3)
            if not black and n % 12 == 0:
                p.setPen(T.KEY_LABEL)
                p.setFont(font(min(11, ww * 0.42), n == 60))
                p.drawText(QRectF(r.x(), r.bottom() - 20, r.width(), 18), Qt.AlignCenter, note_name(n))

        def bracket(a, b, y, col, label, width=3):
            if a not in xs or b not in xs:
                return
            x0, x1 = xs[a] - ww * 0.35, xs[b] + ww * 0.35
            p.setPen(QPen(col, width, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(x0, y), QPointF(x1, y))
            p.drawLine(QPointF(x0, y - 4), QPointF(x0, y + 4))
            p.drawLine(QPointF(x1, y - 4), QPointF(x1, y + 4))
            p.setFont(font(11, True))
            p.drawText(QRectF(x0, y - 18, max(x1 - x0, 260), 14), Qt.AlignLeft | Qt.AlignVCenter, label)

        if self.voice:
            name, a, b = self.voice
            bracket(a, b, 16, T.BRACKET, f"Typical {name.lower()} range  {note_name(a)}–{note_name(b)}", 2)
        if self.touched:
            bracket(self.touched[0], self.touched[-1], 36, ORANGE,
                    f"Touched  {note_name(self.touched[0])}–{note_name(self.touched[-1])}", 2)
        if self.reached:
            bracket(self.reached[0], self.reached[-1], 55, GOOD,
                    f"Steady  {note_name(self.reached[0])}–{note_name(self.reached[-1])}")

    def mouseMoveEvent(self, ev):
        pos = ev.position()
        hit = None
        for n, r, black in sorted(self._rects, key=lambda x: not x[2]):
            if r.contains(pos):
                hit = n
                break
        if hit is None:
            QToolTip.hideText()
            return
        e = self.stats.get(hit)
        if not e or e['sec'] < 0.05:
            txt = f"{note_name(hit)}: not sung yet"
        else:
            avg = e['abs'] / e['sec']
            sgn = e['sgn'] / e['sec']
            lean = 'on pitch' if abs(sgn) < 6 else (f"tends {abs(sgn):.0f}¢ {'sharp' if sgn > 0 else 'flat'}")
            txt = (f"<b>{note_name(hit)}</b><br>Sung {e['sec']:.1f}s, steady {e['steady']:.1f}s"
                   f"<br>Average {avg:.0f}¢ off, {lean}")
        QToolTip.showText(ev.globalPosition().toPoint(), txt, self)


def wi_of(n, lo):
    """Index of the white key right after black key n (its right neighbour)."""
    return sum(1 for k in range(lo, n + 1) if not is_black(k))
