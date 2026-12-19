"""Microphone capture, playback mixer, file loading and tone synthesis."""
import threading
import time
from collections import deque

import numpy as np
import sounddevice as sd
import soundfile as sf

from .notes import midi_to_hz

AUDIO_EXTS = ('.wav', '.flac', '.mp3', '.ogg', '.oga', '.aiff', '.aif')


DRIVER_ORDER = ('Windows WASAPI', 'Windows DirectSound', 'MME', 'Windows WDM-KS')


def rescan_devices():
    """Make PortAudio look again for plugged/unplugged devices. Close streams first."""
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass


def list_drivers():
    try:
        names = [a['name'] for a in sd.query_hostapis()]
    except Exception:
        return []
    return sorted(names, key=lambda n: DRIVER_ORDER.index(n) if n in DRIVER_ORDER else 99)


def _driver_index(driver):
    try:
        for i, a in enumerate(sd.query_hostapis()):
            if a['name'] == driver:
                return i, a
    except Exception:
        pass
    return None, None


def list_devices(kind, driver=None):
    """kind: 'input' or 'output' -> list of (index, label). Only `driver`'s devices if given."""
    out = []
    try:
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            api = apis[d['hostapi']]['name']
            if d[f'max_{kind}_channels'] > 0 and (driver is None or api == driver):
                out.append((i, f"{d['name']}  ({api})"))
    except Exception:
        pass
    return out


def device_name(label):
    return label.rsplit('  (', 1)[0] if label else ''


def resolve_device(label, kind, driver=None):
    """label from list_devices, '' for the driver's default. Falls back to a device of the same
    name, then the driver's default, so an unplugged device doesn't stop the app."""
    devs = list_devices(kind, driver)
    if label:
        for i, lab in devs:
            if lab == label:
                return i
        name = device_name(label)
        for i, lab in devs:
            n2 = device_name(lab)
            if name and (n2 == name or name.startswith(n2) or n2.startswith(name)):
                return i
    if driver:
        _, a = _driver_index(driver)
        if a is not None:
            d = a[f'default_{kind}_device']
            if d is not None and d >= 0:
                return d
    return None


def load_audio(path):
    """-> (mono float32, samplerate)"""
    data, sr = sf.read(path, dtype='float32', always_2d=True)
    return data.mean(axis=1).astype(np.float32), int(sr)


def resample(x, sr_in, sr_out):
    if int(sr_in) == int(sr_out) or len(x) == 0:
        return np.asarray(x, dtype=np.float32)
    ratio = sr_in / sr_out
    n_out = int(len(x) / ratio)
    out = np.empty(n_out, np.float32)
    src = np.arange(len(x))
    step = 1 << 21
    for s in range(0, n_out, step):
        pos = np.arange(s, min(s + step, n_out)) * ratio
        out[s:s + len(pos)] = np.interp(pos, src, x)
    return out


def synth_note(midi, dur, sr, a4=440.0, gain=0.35):
    """Soft organ-like tone, easy to match by ear."""
    n = max(1, int(dur * sr))
    f = float(midi_to_hz(midi, a4))
    t = np.arange(n) / sr
    y = np.zeros(n)
    for k in range(1, 6):
        if f * k < sr / 2.2:
            y += (0.55 ** (k - 1)) * np.sin(2 * np.pi * f * k * t)
    y /= np.max(np.abs(y)) + 1e-9
    env = np.ones(n)
    a, r = min(int(0.025 * sr), n // 2), min(int(0.09 * sr), n // 2)
    env[:a] = np.linspace(0, 1, a)
    if r:
        env[-r:] = np.linspace(1, 0, r)
    return (y * env * gain).astype(np.float32)


class MicInput:
    def __init__(self):
        self.q = deque()
        self.stream = None
        self.sr = 48000
        self._lat = 0.05
        self.name = ''

    def start(self, device=None):
        self.stop()
        err = None
        for rate in (48000, 44100, None):
            try:
                if rate is None:
                    rate = int(sd.query_devices(device, 'input')['default_samplerate'])
                st = sd.InputStream(device=device, channels=1, samplerate=rate, dtype='float32',
                                    callback=self._cb, latency='low')
                break
            except Exception as e:
                err = e
        else:
            raise RuntimeError(f"Could not open microphone: {err}")
        self.sr = int(st.samplerate)
        self._lat = float(st.latency)
        self.stream = st
        try:
            self.name = sd.query_devices(st.device)['name']
        except Exception:
            self.name = 'microphone'
        st.start()

    def _cb(self, indata, frames, time_info, status):
        now = time.perf_counter()
        try:
            delta = time_info.inputBufferAdcTime - time_info.currentTime
        except Exception:
            delta = 0.0
        if not (-1.0 < delta < 0.0):
            delta = -self._lat
        self.q.append((now + delta, indata[:, 0].copy()))

    def drain(self):
        out = []
        while self.q:
            out.append(self.q.popleft())
        return out

    def stop(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        self.q.clear()


class Player:
    """Always-open output stream that mixes several mono tracks plus one-shot sounds,
    and records when each sample is actually heard so mic input can be lined up."""

    def __init__(self):
        self.sr = 48000
        self.stream = None
        self.lock = threading.Lock()
        self.tracks = []        # list of [data, gain]
        self.length = 0
        self.pos = 0
        self.playing = False
        self.loop = None        # (a, b) in samples
        self.oneshot = None
        self.oneshot_pos = 0
        self.history = deque(maxlen=4000)  # (heard_wall, pos, n)
        self.owner = None
        self._lat = 0.1
        # sustained drone tone (Match a note): target frequency/gain, ramped in the callback
        self.drone_hz = 0.0
        self.drone_gain = 0.0
        self._d_level = 0.0
        self._d_hz = 0.0
        self._d_phase = 0.0

    def start(self, device=None):
        self.close()
        err = None
        for rate in (48000, 44100, None):
            try:
                if rate is None:
                    rate = int(sd.query_devices(device, 'output')['default_samplerate'])
                st = sd.OutputStream(device=device, channels=2, samplerate=rate, dtype='float32',
                                     callback=self._cb, latency='low')
                break
            except Exception as e:
                err = e
        else:
            raise RuntimeError(f"Could not open speakers/headphones: {err}")
        new_sr = int(st.samplerate)
        if new_sr != self.sr:
            self._rerate(new_sr)
        self.sr = new_sr
        self._lat = float(st.latency)
        self.stream = st
        st.start()

    def _rerate(self, new_sr):
        old = self.sr
        k = new_sr / old
        with self.lock:
            for t in self.tracks:
                t[0] = resample(t[0], old, new_sr)
            self.length = max((len(d) for d, _ in self.tracks), default=0)
            self.pos = int(self.pos * k)
            if self.loop:
                self.loop = (int(self.loop[0] * k), int(self.loop[1] * k))
            self.oneshot = None
            self.history.clear()

    def close(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None

    def _cb(self, outdata, frames, time_info, status):
        now = time.perf_counter()
        try:
            delta = time_info.outputBufferDacTime - time_info.currentTime
        except Exception:
            delta = 0.0
        if not (0.0 < delta < 1.0):
            delta = self._lat
        heard = now + delta
        out = np.zeros(frames, np.float32)
        with self.lock:
            if self.playing and self.length > 0:
                written = 0
                guard = 0
                while written < frames and self.playing and guard < 8:
                    guard += 1
                    end = self.length
                    if self.loop:
                        end = min(self.loop[1], self.length)
                    if self.pos >= end:
                        if self.loop:
                            self.pos = self.loop[0]
                            continue
                        self.playing = False
                        break
                    n = min(frames - written, end - self.pos)
                    self.history.append((heard + written / self.sr, self.pos, n))
                    seg = out[written:written + n]
                    for data, gain in self.tracks:
                        if gain > 0 and self.pos < len(data):
                            m = min(n, len(data) - self.pos)
                            seg[:m] += data[self.pos:self.pos + m] * gain
                    self.pos += n
                    written += n
            if self.oneshot is not None:
                o = self.oneshot
                m = min(frames, len(o) - self.oneshot_pos)
                out[:m] += o[self.oneshot_pos:self.oneshot_pos + m]
                self.oneshot_pos += m
                if self.oneshot_pos >= len(o):
                    self.oneshot = None
            if self.drone_gain > 0 or self._d_level > 1e-5:
                out += self._drone(frames)
        np.clip(out, -1.0, 1.0, out=out)
        outdata[:] = out[:, None]

    _PARTIALS = tuple(0.55 ** k for k in range(5))

    def _drone(self, frames):
        sr = self.sr
        want = self.drone_gain if self.drone_hz > 0 else 0.0
        if self.drone_hz > 0:
            if self._d_level < 1e-4:
                self._d_hz = self.drone_hz          # new note from silence: jump straight there
            else:                                   # gliding between notes: quick slide
                self._d_hz += (self.drone_hz - self._d_hz) * min(1.0, frames / (0.03 * sr))
        d = 0.4 * frames / (0.06 * sr)            # ~60 ms fade in / out
        lvl0 = self._d_level
        lvl1 = lvl0 + max(-d, min(d, want - lvl0))
        self._d_level = lvl1 if lvl1 > 1e-5 else 0.0
        f = self._d_hz
        ph = self._d_phase + 2 * np.pi * f * np.arange(1, frames + 1) / sr
        self._d_phase = float(ph[-1] % (2 * np.pi))
        y = np.zeros(frames)
        norm = 0.0
        for k, a in enumerate(self._PARTIALS, 1):
            if f * k < sr / 2.2:
                y += a * np.sin(k * ph)
                norm += a
        env = np.linspace(lvl0, lvl1, frames)
        return (y / max(norm, 1e-9) * env).astype(np.float32)

    def set_drone(self, hz, gain=0.3):
        """Sustained tone at hz (0/None stops it with a short fade)."""
        self.drone_hz = float(hz or 0.0)
        self.drone_gain = float(gain) if hz else 0.0

    # ---- control (GUI thread) ----
    def load(self, owner, tracks):
        with self.lock:
            self.owner = owner
            self.tracks = [[np.asarray(d, np.float32), float(g)] for d, g in tracks]
            self.length = max((len(d) for d, _ in self.tracks), default=0)
            self.pos = 0
            self.playing = False
            self.loop = None
            self.history.clear()

    def set_gain(self, i, g):
        with self.lock:
            if 0 <= i < len(self.tracks):
                self.tracks[i][1] = float(g)

    def play(self):
        with self.lock:
            if self.length:
                if self.pos >= self.length:
                    self.pos = 0
                self.playing = True

    def pause(self):
        with self.lock:
            self.playing = False

    def seek(self, seconds):
        with self.lock:
            self.pos = int(np.clip(seconds * self.sr, 0, max(self.length - 1, 0)))

    def set_loop(self, a_s, b_s):
        with self.lock:
            if a_s is None or b_s is None or b_s - a_s < 0.3:
                self.loop = None
            else:
                self.loop = (int(a_s * self.sr), int(b_s * self.sr))

    def play_oneshot(self, data):
        with self.lock:
            self.oneshot = np.asarray(data, np.float32)
            self.oneshot_pos = 0

    def stop_oneshot(self):
        with self.lock:
            self.oneshot = None

    @property
    def position(self):
        return self.pos / self.sr

    @property
    def duration(self):
        return self.length / self.sr

    def song_time_at(self, wall):
        """Song position (s) that was being heard at perf_counter time `wall`, or None."""
        with self.lock:
            for hw, pos, n in reversed(self.history):
                if hw <= wall:
                    dt = wall - hw
                    if dt <= n / self.sr + 0.03:
                        return (pos + dt * self.sr) / self.sr
                    return None
        return None

    def heard_now(self):
        t = self.song_time_at(time.perf_counter())
        return self.position if t is None else t
