"""YIN pitch detection (vectorised numpy) for live mic input and whole files."""
import hashlib
import os

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from .notes import hz_to_midi

FMIN, FMAX = 60.0, 1400.0


def yin_batch(frames, sr, fmin=FMIN, fmax=FMAX, threshold=0.15):
    """frames: (n, W) array. Returns (f0_hz, confidence) arrays of length n.
    confidence = 1 - CMNDF value at the chosen lag (1 = perfectly periodic)."""
    frames = np.asarray(frames, dtype=np.float64)
    n, W = frames.shape
    tau_max = min(int(sr / fmin) + 2, W // 2)
    tau_min = max(int(sr / fmax), 2)
    x = frames - frames.mean(axis=1, keepdims=True)
    nfft = 1 << int(np.ceil(np.log2(2 * W)))
    X = np.fft.rfft(x, nfft, axis=1)
    acf = np.fft.irfft(X * np.conj(X), nfft, axis=1)[:, :tau_max + 1]
    sq = np.concatenate([np.zeros((n, 1)), np.cumsum(x * x, axis=1)], axis=1)
    taus = np.arange(tau_max + 1)
    e0 = sq[:, W - taus]                 # energy of x[0 : W-tau]
    e1 = sq[:, W:W + 1] - sq[:, taus]    # energy of x[tau : W]
    d = np.maximum(e0 + e1 - 2.0 * acf, 0.0)
    d[:, 0] = 0.0
    cum = np.cumsum(d[:, 1:], axis=1)
    cmnd = np.ones_like(d)
    cmnd[:, 1:] = d[:, 1:] * taus[1:] / np.maximum(cum, 1e-12)

    region = cmnd[:, tau_min:tau_max]
    L = region.shape[1]
    below = region < threshold
    has = below.any(axis=1)
    idx = np.where(has, below.argmax(axis=1), region.argmin(axis=1))
    rows = np.arange(n)
    for _ in range(80):  # walk down to the local minimum
        nxt = np.minimum(idx + 1, L - 1)
        move = (region[rows, nxt] < region[rows, idx]) & (idx + 1 < L)
        if not move.any():
            break
        idx = idx + move
    tau = idx + tau_min
    a = cmnd[rows, np.clip(tau - 1, 1, tau_max)]
    b = cmnd[rows, tau]
    c = cmnd[rows, np.clip(tau + 1, 1, tau_max)]
    denom = a - 2 * b + c
    shift = np.where(np.abs(denom) > 1e-12, 0.5 * (a - c) / np.where(denom == 0, 1, denom), 0.0)
    tau_f = tau + np.clip(shift, -1, 1)
    f0 = sr / tau_f
    return f0, np.clip(1.0 - b, 0.0, 1.0)


def frame_db(frames):
    rms = np.sqrt(np.mean(np.square(frames, dtype=np.float64), axis=1))
    return 20 * np.log10(rms + 1e-9)


def clean_contour(m, min_len=6, med=5):
    """Median-smooth voiced runs, drop blips, fix octave jumps."""
    out = np.full_like(m, np.nan)
    v = ~np.isnan(m)
    edges = np.diff(np.concatenate([[0], v.astype(np.int8), [0]]))
    starts = np.where(edges == 1)[0]
    ends = np.where(edges == -1)[0]
    for s, e in zip(starts, ends):
        if e - s < min_len:
            continue
        seg = m[s:e].copy()
        if len(seg) >= 25:
            p = np.pad(seg, 12, mode='edge')
            local = np.median(sliding_window_view(p, 25), axis=1)
            diff = seg - local
            jump = np.abs(diff) > 8
            seg[jump] -= 12 * np.round(diff[jump] / 12)
        if len(seg) >= med:
            p = np.pad(seg, med // 2, mode='edge')
            seg = np.median(sliding_window_view(p, med), axis=1)
        out[s:e] = seg
    return _fix_pieces(out)


def _fix_pieces(m, jump=2.5, short=30):
    """Split the contour wherever it leaps, then repair or drop short pieces that sit
    an octave (or nonsense) away from their neighbours: classic detector octave errors."""
    v = ~np.isnan(m)
    idx = np.nonzero(v)[0]
    if len(idx) == 0:
        return m
    brk = np.nonzero((np.diff(idx) > 1) | (np.abs(np.diff(m[idx])) > jump))[0]
    starts = np.concatenate([[0], brk + 1])
    ends = np.concatenate([brk + 1, [len(idx)]])
    pieces = [(idx[a], idx[b - 1] + 1) for a, b in zip(starts, ends)]
    meds = [float(np.median(m[a:b])) for a, b in pieces]
    out = m.copy()
    for k, (a, b) in enumerate(pieces):
        if b - a >= short:
            continue
        nb = []
        for j in (k - 1, k + 1):
            if 0 <= j < len(pieces) and pieces[j][1] - pieces[j][0] >= 8:
                gap = (a - pieces[j][1]) if j < k else (pieces[j][0] - b)
                if gap < 40:
                    nb.append(meds[j])
        if not nb:
            if b - a < 8:
                out[a:b] = np.nan
            continue
        ref = min(nb, key=lambda x: abs(x - meds[k]))
        d = meds[k] - ref
        if abs(d) > 9:
            octs = np.round(d / 12)
            if octs and abs(d - 12 * octs) < 3:
                out[a:b] -= 12 * octs
            elif b - a < 15:
                out[a:b] = np.nan
    return out


def analyze_signal(x, sr, a4=440.0, hop_s=0.01, progress=None, cancelled=None):
    """Pitch contour of a mono signal. Returns (times, midi) with NaN where unvoiced."""
    x = np.asarray(x, dtype=np.float32)
    k = int(sr // 16000)
    if k > 1:  # cheap box-filter decimation; pitch lives well below 2 kHz
        n = len(x) // k * k
        x = x[:n].reshape(-1, k).mean(axis=1)
        sr = sr / k
    W = 1024 if sr <= 24000 else 2048
    hop = max(1, int(round(sr * hop_s)))
    n_frames = len(x) // hop
    if n_frames == 0:
        return np.zeros(0), np.zeros(0)
    pad = np.concatenate([np.zeros(W // 2, np.float32), x, np.zeros(W, np.float32)])
    view = sliding_window_view(pad, W)
    f0 = np.zeros(n_frames)
    conf = np.zeros(n_frames)
    db = np.zeros(n_frames)
    chunk = 400
    for s in range(0, n_frames, chunk):
        if cancelled and cancelled():
            raise InterruptedError
        idx = np.arange(s, min(s + chunk, n_frames))
        fr = view[idx * hop].astype(np.float64)
        f, c = yin_batch(fr, sr)
        f0[idx], conf[idx], db[idx] = f, c, frame_db(fr)
        if progress:
            progress(s / n_frames)
    loud = db > max(np.percentile(db, 95) - 32, -60)
    voiced = (conf >= 0.75) & loud & (f0 >= FMIN) & (f0 <= FMAX)
    midi = np.where(voiced, hz_to_midi(np.where(voiced, f0, 1.0), a4), np.nan)
    times = np.arange(n_frames) * hop / sr
    return times, clean_contour(midi)


def cache_key(path, a4):
    st = os.stat(path)
    h = hashlib.sha1(f"{os.path.abspath(path)}|{st.st_size}|{st.st_mtime_ns}|{a4}|v2".encode())
    return h.hexdigest()
