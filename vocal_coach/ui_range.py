"""Range tab: keyboard map of everything you've sung, voice type guess, what to work on."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QVBoxLayout, QWidget)

from .notes import guess_voice_type, interval_text, note_name, range_summary
from .widgets import RangeKeyboard


def suggestions(items, reached):
    out = []
    if not reached:
        return ['Sing for a minute in the <b>Live</b> tab, or press <b>Start range test</b>. '
                'Notes light up on the keyboard as you sing them steadily.']
    lo, hi = reached[0], reached[-1]
    gaps = [n for n in range(lo, hi + 1) if items.get(n, {'sec': 0})['sec'] < 0.25]
    if gaps:
        out.append('Gaps inside your range: ' + ', '.join(note_name(n) for n in gaps[:8]) +
                   '. A five-note scale exercise starting a little below them will fill these in.')
    scored = [(n, e['abs'] / e['sec'], e['sgn'] / e['sec'], e['steady'] / e['sec'])
              for n, e in items.items() if e['sec'] >= 1.0]
    off = sorted([s for s in scored if s[1] > 25], key=lambda s: -s[1])[:4]
    if off:
        out.append('Least accurate notes: ' + ', '.join(
            f"{note_name(n)} ({'usually sharp' if sg > 5 else 'usually flat' if sg < -5 else 'all over'})"
            for n, _, sg, _ in off) + '. Practise these with <b>Pitch match</b> or <b>Long tones</b>.')
    shaky = sorted([s for s in scored if s[3] < 0.45], key=lambda s: s[3])[:4]
    if shaky:
        out.append('Your pitch wobbles most on ' + ', '.join(note_name(s[0]) for s in shaky) +
                   '. Long, quiet held notes with steady breath help most here.')
    out.append(f'To stretch your range, work the edges gently: sirens (slides) up past '
               f'{note_name(hi)} and down past {note_name(lo)}, never pushing to the point of strain.')
    best = sorted([s for s in scored if s[1] <= 18 and s[3] >= 0.6], key=lambda s: s[1])[:4]
    if best:
        out.append('Your sweet spot: ' + ', '.join(note_name(s[0]) for s in sorted(best)) +
                   ' — start warm-ups and new songs around here.')
    return out


class RangeTab(QWidget):
    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 12, 12, 12)
        v.setSpacing(10)

        top = QHBoxLayout()
        self.cards = []
        for cap in ('Steady range', 'Voice type (rough guess)', 'Practice logged'):
            c = QFrame()
            c.setObjectName('card')
            cl = QVBoxLayout(c)
            l1 = QLabel(cap)
            l1.setObjectName('caption')
            l2 = QLabel('—')
            l2.setObjectName('big')
            l3 = QLabel('')
            l3.setObjectName('dim')
            l3.setWordWrap(True)
            for x in (l1, l2, l3):
                cl.addWidget(x)
            top.addWidget(c, 1)
            self.cards.append((l2, l3))
        v.addLayout(top)

        ctl = QHBoxLayout()
        ctl.addWidget(QLabel('Show'))
        self.view = QComboBox()
        self.view.addItems(['All time', 'This session only'])
        self.view.currentIndexChanged.connect(self.refresh)
        ctl.addWidget(self.view)
        ctl.addStretch(1)
        self.test_btn = QPushButton('Start range test')
        self.test_btn.setObjectName('primary')
        self.test_btn.clicked.connect(self.toggle_test)
        ctl.addWidget(self.test_btn)
        rb = QPushButton('Reset range data…')
        rb.clicked.connect(self.reset)
        ctl.addWidget(rb)
        v.addLayout(ctl)

        self.test_box = QFrame()
        self.test_box.setObjectName('card')
        tl = QVBoxLayout(self.test_box)
        self.test_lbl = QLabel()
        self.test_lbl.setWordWrap(True)
        tl.addWidget(self.test_lbl)
        self.test_box.setVisible(False)
        v.addWidget(self.test_box)

        self.kb = RangeKeyboard()
        v.addWidget(self.kb, 2)
        legend = QLabel('<span style="color:#4ade80">■</span> steady & accurate &nbsp; '
                        '<span style="color:#facc15">■</span> steady, a bit off-pitch &nbsp; '
                        '<span style="color:#fb923c">■</span> reached but shaky or inaccurate &nbsp; '
                        '· brighter = more practice. Hover a key for details.')
        legend.setObjectName('dim')
        v.addWidget(legend)

        sc = QFrame()
        sc.setObjectName('card')
        sl = QVBoxLayout(sc)
        cap = QLabel('What to work on')
        cap.setObjectName('caption')
        sl.addWidget(cap)
        self.sugg = QLabel()
        self.sugg.setWordWrap(True)
        sl.addWidget(self.sugg)
        v.addWidget(sc, 1)

        self.testing = False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(700)
        self.refresh()

    def toggle_test(self):
        if not self.testing:
            self.store.session_notes = {}
            self.view.setCurrentIndex(1)
            self.testing = True
            self.test_btn.setText('Finish range test')
            self.test_box.setVisible(True)
        else:
            self.testing = False
            self.test_btn.setText('Start range test')
            self.test_box.setVisible(False)
        self.refresh()

    def reset(self):
        if QMessageBox.question(self, 'Reset range data',
                                'Clear all recorded notes from the range map? Your exercise and song '
                                'results are kept.') == QMessageBox.Yes:
            self.store.reset_notes()
            self.refresh()

    def refresh(self):
        notes = self.store.session_notes if self.view.currentIndex() == 1 else self.store.notes
        items, reached, touched = range_summary(notes)
        voice = guess_voice_type(reached[0], reached[-1]) if len(reached) >= 4 else None
        self.kb.set_data(items, reached, touched, voice)
        (r1, r1d), (r2, r2d), (r3, r3d) = self.cards
        if reached:
            r1.setText(f"{note_name(reached[0])} – {note_name(reached[-1])}")
            r1d.setText(f"{interval_text(reached[-1] - reached[0])} held steadily."
                        + (f" Touched {note_name(touched[0])}–{note_name(touched[-1])}." if touched else ''))
        else:
            r1.setText('—')
            r1d.setText('Not enough singing yet.')
        if voice:
            r2.setText(voice[0])
            r2d.setText(f"Typical range {note_name(voice[1])}–{note_name(voice[2])}. Untrained ranges are "
                        f"narrower, so treat this as a starting point, not a label.")
        else:
            r2.setText('—')
            r2d.setText('Needs a few more steady notes.')
        total = sum(e['sec'] for e in items.values())
        r3.setText(f"{total / 60:.1f} min" if total >= 60 else f"{total:.0f} s")
        r3d.setText(f"of voiced singing across {len(items)} different notes.")
        self.sugg.setText('<br><br>'.join('• ' + s for s in suggestions(items, reached)))
        if self.testing:
            lo = note_name(touched[0]) if touched else '—'
            hi = note_name(touched[-1]) if touched else '—'
            self.test_lbl.setText(
                '<b>Range test</b> — use a relaxed "ah" or a lip trill, and stop if anything hurts or strains.<br>'
                '1. Sing a comfortable note in the middle of your voice and hold it.<br>'
                '2. Slowly slide <b>down</b> as low as you can while it still sounds like a note '
                '(not a croak). Hold the bottom for a second.<br>'
                '3. Slide back up through the middle and keep going <b>up</b> as high as you can '
                'comfortably — falsetto/head voice counts. Hold the top for a second.<br>'
                '4. Repeat once or twice, then press <b>Finish range test</b>.<br><br>'
                f'<span style="font-size:15pt">This test so far: lowest <b>{lo}</b>, highest <b>{hi}</b></span>')
