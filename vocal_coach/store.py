"""Settings, range statistics and practice history, kept in %APPDATA%\\VocalCoach."""
import json
import os
import time
from pathlib import Path

APPDIR = Path(os.environ.get('APPDATA', str(Path.home()))) / 'VocalCoach'
CACHE = APPDIR / 'cache'
TAKES = APPDIR / 'takes'

DEFAULT_APPLIO = r"D:\Applio\data\runtime\assets\audios"

DEFAULT_SETTINGS = {
    'driver': 'Windows WASAPI',
    'input_device': '',
    'output_device': '',
    'noise_gate_db': -48.0,
    'latency_offset_ms': 0,
    'a4': 440.0,
    'smoothing': 60,
    'track_range': True,
    'applio_dir': DEFAULT_APPLIO if os.path.isdir(DEFAULT_APPLIO) else '',
}


class Store:
    def __init__(self):
        for d in (APPDIR, CACHE, TAKES):
            d.mkdir(parents=True, exist_ok=True)
        self.path = APPDIR / 'data.json'
        self.data = {'settings': dict(DEFAULT_SETTINGS), 'notes': {}, 'history': []}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding='utf-8'))
                self.data['settings'].update(loaded.get('settings', {}))
                self.data['notes'] = loaded.get('notes', {})
                self.data['history'] = loaded.get('history', [])
            except Exception:
                pass
        self.session_notes = {}
        self.dirty = False

    @property
    def settings(self):
        return self.data['settings']

    @property
    def notes(self):
        return self.data['notes']

    def add_note(self, note, dt, abs_c, sgn_c, steady):
        key = str(int(note))
        for d in (self.data['notes'], self.session_notes):
            e = d.setdefault(key, {'sec': 0.0, 'steady': 0.0, 'abs': 0.0, 'sgn': 0.0})
            e['sec'] += dt
            e['abs'] += abs_c * dt
            e['sgn'] += sgn_c * dt
            if steady:
                e['steady'] += dt
        self.dirty = True

    def reset_notes(self):
        self.data['notes'] = {}
        self.session_notes = {}
        self.dirty = True
        self.save()

    def add_result(self, result):
        result = dict(result)
        result.setdefault('date', time.strftime('%Y-%m-%d %H:%M'))
        self.data['history'].append(result)
        self.data['history'] = self.data['history'][-500:]
        self.dirty = True
        self.save()

    def save(self):
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.data, indent=1), encoding='utf-8')
        os.replace(tmp, self.path)
        self.dirty = False
