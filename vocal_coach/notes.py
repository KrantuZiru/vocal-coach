"""Note maths, names and voice-type helpers."""
import numpy as np

NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
BLACK = {1, 3, 6, 8, 10}


def hz_to_midi(f, a4=440.0):
    f = np.asarray(f, dtype=float)
    with np.errstate(divide='ignore', invalid='ignore'):
        return 69.0 + 12.0 * np.log2(f / a4)


def midi_to_hz(m, a4=440.0):
    return a4 * 2.0 ** ((np.asarray(m, dtype=float) - 69.0) / 12.0)


def note_name(m):
    m = int(round(float(m)))
    return f"{NOTE_NAMES[m % 12]}{m // 12 - 1}"


def is_black(m):
    return int(m) % 12 in BLACK


# Typical comfortable ranges for trained singers (MIDI numbers).
VOICE_TYPES = [
    ("Bass", 40, 64),           # E2 - E4
    ("Baritone", 43, 67),       # G2 - G4
    ("Tenor", 48, 72),          # C3 - C5
    ("Alto", 53, 77),           # F3 - F5
    ("Mezzo-soprano", 57, 81),  # A3 - A5
    ("Soprano", 60, 84),        # C4 - C6
]


def guess_voice_type(lo, hi):
    """Rough guess from the notes someone can sing steadily. The low end is
    weighted more because the top of a range grows a lot with practice."""
    best, best_score = None, 1e9
    for name, a, b in VOICE_TYPES:
        score = abs((lo + hi) / 2 - (a + b) / 2) + 0.7 * abs(lo - a)
        if score < best_score:
            best, best_score = (name, a, b), score
    return best


def interval_text(semis):
    semis = int(semis)
    octs, rem = divmod(semis, 12)
    parts = []
    if octs:
        parts.append(f"{octs} octave{'s' if octs > 1 else ''}")
    if rem or not parts:
        parts.append(f"{rem} semitone{'s' if rem != 1 else ''}")
    return " ".join(parts)


def range_summary(notes, steady_min=0.5, touch_min=0.25):
    """notes: {midi(str|int): {'sec','steady','abs','sgn'}} ->
    (items dict keyed by int, reached list, touched list)."""
    items = {int(k): v for k, v in notes.items() if 20 <= int(k) <= 108}
    reached = sorted(n for n, e in items.items() if e['steady'] >= steady_min)
    touched = sorted(n for n, e in items.items() if e['sec'] >= touch_min)
    return items, reached, touched
