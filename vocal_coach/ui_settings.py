"""Settings tab: audio devices, pitch detection and look. Every change applies immediately."""
import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QProgressBar, QPushButton, QSizePolicy, QSpinBox,
                               QVBoxLayout, QWidget)

from .audio_io import device_name, list_devices, list_drivers, rescan_devices, synth_note

DRIVER_TIPS = {
    'Windows WASAPI': 'Modern Windows audio with full device names. The best choice for most setups.',
    'Windows DirectSound': 'Older Windows audio. Try it if WASAPI won\'t open a device.',
    'MME': 'The oldest and most compatible, but it adds delay and cuts names short.',
    'Windows WDM-KS': 'Talks straight to the driver for the lowest delay, but some devices refuse it.',
}


def _card(title):
    f = QFrame()
    f.setObjectName('card')
    v = QVBoxLayout(f)
    v.setContentsMargins(14, 12, 14, 14)
    v.setSpacing(8)
    cap = QLabel(title)
    cap.setObjectName('caption')
    v.addWidget(cap)
    return f, v


def _note(text):
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setObjectName('dim')
    return lab


class SettingsTab(QWidget):
    look_changed = Signal()

    def __init__(self, engine, store, parent=None):
        super().__init__(parent)
        self.engine, self.store = engine, store
        s = store.settings
        grid = QGridLayout(self)
        grid.setContentsMargins(12, 12, 12, 12)
        grid.setSpacing(12)

        # ---- audio devices ----
        dev, dv = _card('Audio devices')
        f = QFormLayout()
        f.setHorizontalSpacing(12)
        self.driver = QComboBox()
        self.inp = QComboBox()
        self.out = QComboBox()
        for c in (self.inp, self.out):
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            c.setMinimumContentsLength(24)
            c.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        f.addRow('Driver', self.driver)
        self.driver_tip = _note('')
        f.addRow('', self.driver_tip)
        f.addRow('Microphone', self.inp)
        meter_row = QHBoxLayout()
        self.meter = QProgressBar()
        self.meter.setRange(-70, 0)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(12)
        meter_row.addWidget(self.meter, 1)
        meter_row.addWidget(_note('  moves when the mic hears you'))
        f.addRow('', meter_row)
        f.addRow('Speakers / headphones', self.out)
        dv.addLayout(f)
        brow = QHBoxLayout()
        self.test = QPushButton('▶  Test output')
        self.test.setToolTip('Play a short tone on the chosen output')
        self.test.clicked.connect(self._test)
        self.refresh = QPushButton('Rescan devices')
        self.refresh.setToolTip('Look again for devices you plugged in or unplugged')
        self.refresh.clicked.connect(self._rescan)
        brow.addWidget(self.test)
        brow.addWidget(self.refresh)
        brow.addStretch(1)
        dv.addLayout(brow)
        self.dev_status = _note('')
        dv.addWidget(self.dev_status)
        dv.addWidget(_note('Changes apply straight away. Use headphones for music and tones so the '
                           'mic only hears you.'))
        dv.addStretch(1)
        grid.addWidget(dev, 0, 0, 2, 1)

        # ---- pitch detection ----
        det, pv = _card('Pitch detection')
        f2 = QFormLayout()
        f2.setHorizontalSpacing(12)
        self.gate = QSpinBox()
        self.gate.setRange(-80, -15)
        self.gate.setSuffix(' dB')
        self.gate.setValue(int(s.get('noise_gate_db', -48)))
        f2.addRow('Noise gate', self.gate)
        f2.addRow('', _note('Sounds quieter than this are ignored. Raise it (e.g. −40) if background noise '
                            'shows up as notes; lower it if quiet singing isn\'t picked up.'))
        self.lat = QSpinBox()
        self.lat.setRange(-400, 600)
        self.lat.setSuffix(' ms')
        self.lat.setValue(int(s.get('latency_offset_ms', 0)))
        f2.addRow('Latency correction', self.lat)
        f2.addRow('', _note('Shifts your sung line earlier in Sing along and Exercises. Increase it if your '
                            'line lags to the right of the target.'))
        self.a4 = QDoubleSpinBox()
        self.a4.setRange(415, 466)
        self.a4.setDecimals(1)
        self.a4.setSuffix(' Hz')
        self.a4.setValue(float(s.get('a4', 440.0)))
        f2.addRow('Tuning (A4)', self.a4)
        f2.addRow('', _note('Leave at 440 unless you sing with an instrument tuned differently.'))
        self.track = QCheckBox('Record notes I sing into my range map')
        self.track.setChecked(bool(s.get('track_range', True)))
        f2.addRow('', self.track)
        pv.addLayout(f2)
        pv.addStretch(1)
        grid.addWidget(det, 0, 1)

        # ---- look ----
        look, lv = _card('Look')
        self.old_chk = QCheckBox('Old look (the first blue design)')
        self.old_chk.setChecked(bool(s.get('old_look')))
        self.font_chk = QCheckBox('Newer font (Segoe UI)')
        self.font_chk.setChecked(bool(s.get('segoe_font')))
        lv.addWidget(self.old_chk)
        lv.addWidget(self.font_chk)
        lv.addStretch(1)
        grid.addWidget(look, 1, 1)
        grid.setColumnStretch(0, 3)
        grid.setColumnStretch(1, 2)
        grid.setRowStretch(2, 1)

        self.gate.valueChanged.connect(lambda v: self._set('noise_gate_db', float(v)))
        self.lat.valueChanged.connect(lambda v: self._set('latency_offset_ms', int(v)))
        self.a4.valueChanged.connect(lambda v: self._set('a4', float(v)))
        self.track.toggled.connect(lambda v: self._set('track_range', bool(v)))
        for c in (self.old_chk, self.font_chk):
            c.toggled.connect(self._look)

        self._busy = False
        self.driver.currentIndexChanged.connect(self._driver_changed)
        self.inp.currentIndexChanged.connect(lambda _: self._dev_changed('input'))
        self.out.currentIndexChanged.connect(lambda _: self._dev_changed('output'))
        engine.level.connect(lambda db: self.meter.setValue(int(max(-70, min(0, db)))))
        engine.status.connect(self.dev_status.setText)
        self.populate()

    def _set(self, key, value):
        self.store.settings[key] = value
        self.store.dirty = True

    def _look(self):
        s = self.store.settings
        s['old_look'] = self.old_chk.isChecked()
        s['segoe_font'] = self.font_chk.isChecked()
        self.store.save()
        self.look_changed.emit()

    # ---- device lists ----
    def populate(self):
        s = self.store.settings
        self._busy = True
        self.driver.clear()
        drivers = list_drivers()
        for d in drivers:
            self.driver.addItem(d.replace('Windows ', ''), d)
        i = self.driver.findData(s.get('driver'))
        if i < 0 and drivers:
            i = 0
            s['driver'] = drivers[0]
        self.driver.setCurrentIndex(i)
        self.driver_tip.setText(DRIVER_TIPS.get(s.get('driver'), ''))
        self._fill('input', self.inp)
        self._fill('output', self.out)
        self._busy = False

    def _fill(self, kind, combo):
        s = self.store.settings
        key = f'{kind}_device'
        combo.clear()
        combo.addItem('Windows default', '')
        for _, label in list_devices(kind, s.get('driver')):
            combo.addItem(device_name(label), label)
            combo.setItemData(combo.count() - 1, label, Qt.ToolTipRole)
        want = s.get(key, '')
        i = combo.findData(want)
        if i < 0 and want:
            # same device under another driver (or an MME-shortened name)
            name = device_name(want)
            for j in range(1, combo.count()):
                n2 = device_name(combo.itemData(j))
                if n2 == name or name.startswith(n2) or n2.startswith(name):
                    i = j
                    break
        combo.setCurrentIndex(max(i, 0))
        s[key] = combo.currentData()

    # ---- device changes ----
    def _driver_changed(self, _):
        if self._busy:
            return
        s = self.store.settings
        s['driver'] = self.driver.currentData()
        self.driver_tip.setText(DRIVER_TIPS.get(s['driver'], ''))
        self._busy = True
        self._fill('input', self.inp)
        self._fill('output', self.out)
        self._busy = False
        self.store.save()
        self._restart_output()
        self.engine.start_input()

    def _dev_changed(self, kind):
        if self._busy:
            return
        combo = self.inp if kind == 'input' else self.out
        self.store.settings[f'{kind}_device'] = combo.currentData()
        self.store.save()
        if kind == 'input':
            self.engine.start_input()
        else:
            self._restart_output()

    def _restart_output(self):
        p = self.engine.player
        was = p.playing
        p.pause()
        self.engine.start_output()
        if was and p.stream is not None:
            p.play()

    def _rescan(self):
        self.engine.player.pause()
        self.engine.stop()
        rescan_devices()
        self.populate()
        self.store.save()
        self.engine.start()

    def _test(self):
        p = self.engine.player
        if p.stream is None:
            return
        a = synth_note(69, 0.35, p.sr, gain=0.3)
        b = synth_note(76, 0.5, p.sr, gain=0.3)
        p.play_oneshot(np.concatenate([a, np.zeros(int(0.05 * p.sr), np.float32), b]))
