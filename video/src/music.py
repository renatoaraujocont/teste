"""Sintetiza a trilha (batida leve e moderna, 112 BPM) e os efeitos sonoros sincronizados.

Uso: python3 src/music.py <build_dir>
Saída: music.wav e sfx.wav (estéreo, 44,1 kHz)
"""
import math
import os
import sys
import wave

import numpy as np
from scipy.signal import butter, sosfilt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from timeline import default_timeline  # noqa: E402

SR = 44100
BPM = 112
BEAT = 60 / BPM
BAR = 4 * BEAT
RNG = np.random.default_rng(11)


def mtof(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def lp(x, fc, order=2):
    return sosfilt(butter(order, fc, "low", fs=SR, output="sos"), x)


def hp(x, fc, order=2):
    return sosfilt(butter(order, fc, "high", fs=SR, output="sos"), x)


def bp(x, lo, hi, order=2):
    return sosfilt(butter(order, [lo, hi], "band", fs=SR, output="sos"), x)


def env(n, a, d):
    t = np.arange(n) / SR
    e = np.exp(-t / d)
    na = max(1, int(a * SR))
    e[:na] *= np.linspace(0, 1, na)
    return e


def add(buf, sig, t0, gain=1.0, pan=0.0):
    i = int(round(t0 * SR))
    if i >= buf.shape[0] or i + len(sig) <= 0:
        return
    if i < 0:
        sig, i = sig[-i:], 0
    n = min(len(sig), buf.shape[0] - i)
    l, r = math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)
    buf[i:i + n, 0] += sig[:n] * gain * l * 1.414
    buf[i:i + n, 1] += sig[:n] * gain * r * 1.414


# ------------------------------------------------------------------ instrumentos
def kick():
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 48 + 72 * np.exp(-t / 0.035)
    ph = 2 * np.pi * np.cumsum(f) / SR
    s = np.sin(ph) * np.exp(-t / 0.16)
    click = hp(RNG.standard_normal(n), 3000) * np.exp(-t / 0.004) * 0.25
    return np.tanh((s + click) * 1.6) * 0.8


def clap():
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    nz = bp(RNG.standard_normal(n), 900, 3200)
    e = np.zeros(n)
    for k, dt in enumerate((0, 0.011, 0.022)):
        i = int(dt * SR)
        e[i:] += np.exp(-(t[: n - i]) / (0.012 if k < 2 else 0.11))
    return nz * e * 0.5


def hat(open_=False):
    n = int((0.25 if open_ else 0.06) * SR)
    t = np.arange(n) / SR
    return hp(RNG.standard_normal(n), 7500) * np.exp(-t / (0.09 if open_ else 0.018)) * 0.5


def pluck(freq, dur=0.5, bright=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    s = np.zeros(n)
    for h, amp in ((1, 1), (2, 0.45 * bright), (3, 0.2 * bright), (4, 0.1 * bright)):
        s += amp * np.sin(2 * np.pi * freq * h * t) * np.exp(-t * (5 + 3 * h))
    return s * env(n, 0.003, 10) * 0.6


def pad_voice(freq, dur):
    n = int(dur * SR)
    t = np.arange(n) / SR
    out = np.zeros((n, 2))
    for k, cents in enumerate((-9, 0, 8)):
        f = freq * 2 ** (cents / 1200)
        ph = (f * t + RNG.random()) % 1.0
        saw = 2 * ph - 1
        out[:, k % 2] += saw
        if k == 1:
            out[:, 0] += saw * 0.5
            out[:, 1] += saw * 0.5
    a = np.minimum(1, t / 0.35) * np.minimum(1, (dur - t) / 0.35).clip(0, 1)
    return out * a[:, None]


CHORDS = [  # Am7, Fmaj7, Cadd9, G6 (baixo, notas do pad)
    (45, [57, 60, 64, 67]),
    (41, [53, 57, 60, 64]),
    (48, [55, 60, 62, 64]),
    (43, [55, 59, 62, 64]),
]
ARP = [0, 2, 1, 3, 2, 1, 3, 2]


def build_music(tl):
    T = tl.T
    dur = tl.dur
    n = int(dur * SR) + SR
    pad = np.zeros((n, 2))
    drums = np.zeros((n, 2))
    bass = np.zeros((n, 2))
    arp = np.zeros((n, 2))
    side = np.ones(n)  # envelope de sidechain (bombeamento pelo bumbo)

    # seções: (início, fim, tem_bateria, brilho)
    sections = [
        (0.0, T["B"], False, 0.4),
        (T["B"], T["D"] - 0.9, True, 0.8),
        (T["D"] - 0.9, T["D"], False, 0.6),
        (T["D"], T["Iout"], True, 1.0),
        (T["Iout"], T["J"], False, 0.5),
        (T["J"], dur, True, 1.0),
    ]
    K, C, HC, HO = kick(), clap(), hat(), hat(True)
    for s0, s1, has_drums, br in sections:
        nb = int(math.ceil((s1 - s0) / BAR)) + 1
        for b in range(nb):
            tb = s0 + b * BAR
            if tb >= s1:
                break
            root, notes = CHORDS[b % 4]
            d = min(BAR, s1 - tb) + 0.4
            pv = np.zeros((int(d * SR), 2))
            for m in notes:
                pv += pad_voice(mtof(m), d) * 0.08
            add(pad, pv[:, 0], tb, 1, -0.6)
            add(pad, pv[:, 1], tb, 1, 0.6)
            for st in range(16 if br >= 0.8 else 8):
                step = BEAT / 4 if br >= 0.8 else BEAT / 2
                ts = tb + st * step
                if ts >= s1:
                    break
                m = notes[ARP[st % 8]] + 12
                add(arp, pluck(mtof(m), 0.45, br), ts, 0.16 * (1.0 if st % 4 == 0 else 0.7), -0.45 if st % 2 else 0.45)
            if has_drums:
                for q in range(4):
                    tq = tb + q * BEAT
                    if tq >= s1 - 0.02:
                        break
                    add(drums, K, tq, 0.9)
                    i0 = int(tq * SR)
                    L = int(0.25 * SR)
                    if i0 < n:
                        e = 1 - 0.55 * np.exp(-np.arange(min(L, n - i0)) / SR / 0.09)
                        side[i0:i0 + len(e)] = np.minimum(side[i0:i0 + len(e)], e)
                    if q in (1, 3):
                        add(drums, C, tq, 0.55)
                    for h in range(2):
                        th = tq + h * BEAT / 2
                        if th < s1:
                            add(drums, HO if h == 1 else HC, th, 0.22 if h == 1 else 0.15, 0.25)
                    # baixo nos contratempos
                    tbz = tq + BEAT / 2
                    if tbz < s1:
                        nn = int(BEAT / 2 * SR * 0.9)
                        tt = np.arange(nn) / SR
                        f = mtof(root)
                        sb = np.tanh(1.8 * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt))) * env(nn, 0.004, 0.18)
                        add(bass, sb, tbz, 0.42)
    # filtros por seção (intro e pausas mais abafadas)
    t = np.arange(n) / SR
    padf = np.stack([lp(pad[:, 0], 2400), lp(pad[:, 1], 2400)], 1)
    padd = np.stack([lp(pad[:, 0], 700), lp(pad[:, 1], 700)], 1)
    w = np.ones(n)
    for s0, s1, has_drums, br in sections:
        if not has_drums:
            w[(t >= s0) & (t < s1)] = 0.0
    w = np.convolve(w, np.ones(int(0.25 * SR)) / int(0.25 * SR), mode="same")
    pad_mix = padd * (1 - w[:, None]) + padf * w[:, None]
    # eco estéreo no arpejo
    dl = int(BEAT * 0.75 * SR)
    echo = np.zeros_like(arp)
    echo[dl:, 0] = arp[:-dl, 1] * 0.32
    echo[dl:, 1] = arp[:-dl, 0] * 0.32
    arp = arp + echo
    mix = pad_mix * side[:, None] + bass * side[:, None] + arp + drums * 0.9
    mix = np.stack([hp(mix[:, 0], 35), hp(mix[:, 1], 35)], 1)
    # entrada e saída suaves
    fi = np.minimum(1, t / 0.6)
    fo = np.clip((dur - t) / 2.2, 0, 1)
    mix *= (fi * fo)[:, None]
    return mix[: int(dur * SR)]


# ------------------------------------------------------------------ efeitos
def noise(d):
    return RNG.standard_normal(int(d * SR))


def sfx_impact():
    n = int(1.2 * SR)
    t = np.arange(n) / SR
    f = 32 + 55 * np.exp(-t / 0.08)
    boom = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.45)
    crack = lp(noise(1.2), 2500) * np.exp(-t / 0.05) * 0.5
    return np.tanh((boom + crack) * 1.4) * 0.9


def sfx_whoosh(d=0.5, peak=0.6):
    n = int(d * SR)
    t = np.arange(n) / SR
    nz = noise(d)
    out = np.zeros(n)
    for (lo, hi), pk in (((250, 900), peak * 0.75), ((900, 3000), peak), ((3000, 8000), peak * 1.1)):
        e = np.exp(-((t / d - pk) / 0.22) ** 2)
        out += bp(nz, lo, hi) * e
    return out * 0.7


def sfx_pop(f0=820, f1=380):
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / 0.02)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.04) * 0.8


def sfx_shrink():
    n = int(0.6 * SR)
    t = np.arange(n) / SR
    f = 900 * np.exp(-t / 0.25) + 160 + 12 * np.sin(2 * np.pi * 18 * t)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(n, 0.01, 0.3) * 0.35


def sfx_swipe():
    n = int(0.2 * SR)
    t = np.arange(n) / SR
    return hp(noise(0.2), 2500) * np.sin(np.pi * t / 0.2) ** 2 * 0.5


def sfx_thud():
    n = int(0.5 * SR)
    t = np.arange(n) / SR
    f = 50 + 60 * np.exp(-t / 0.03)
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.15)
    s += lp(noise(0.5), 1800) * np.exp(-t / 0.02) * 0.6
    return np.tanh(s * 1.5) * 0.85


def sfx_riser(d=0.95):
    n = int(d * SR)
    t = np.arange(n) / SR
    f = 200 * (6 ** (t / d))
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * 0.25
    nz = hp(noise(d), 1500) * 0.5
    return (tone + nz) * (t / d) ** 2


def sfx_shimmer():
    n = int(1.4 * SR)
    out = np.zeros(n)
    t = np.arange(n) / SR
    for k, f in enumerate((1318.5, 1760, 2093, 2637, 3136)):
        i = int(k * 0.045 * SR)
        tt = t[: n - i]
        out[i:] += np.sin(2 * np.pi * f * tt) * np.exp(-tt / 0.5) * (0.3 - k * 0.03)
    dl = int(0.11 * SR)
    for k in range(1, 4):
        out[dl * k:] += out[: -dl * k] * (0.35 ** k)
    return out * 0.6


def sfx_ticks():
    out = np.zeros(int(0.7 * SR))
    for k in range(8):
        n = int(0.02 * SR)
        t = np.arange(n) / SR
        s = np.sin(2 * np.pi * (2400 + 150 * k) * t) * np.exp(-t / 0.004)
        i = int(k * 0.075 * SR)
        out[i:i + n] += s * 0.45
    return out


def build_sfx(tl):
    n = int(tl.dur * SR) + SR
    buf = np.zeros((n, 2))
    lib = {
        "impact": sfx_impact, "whoosh": lambda: sfx_whoosh(0.55, 0.62), "whoosh_s": lambda: sfx_whoosh(0.38, 0.55),
        "pop": sfx_pop, "pop_lo": lambda: sfx_pop(560, 260), "shrink": sfx_shrink, "swipe": sfx_swipe,
        "thud": sfx_thud, "riser": sfx_riser, "shimmer": sfx_shimmer, "ticks": sfx_ticks,
    }
    for t0, kind, vol in tl.sfx_events():
        s = lib[kind]()
        if kind.startswith("whoosh"):
            # pan da esquerda para a direita
            pans = np.linspace(-0.6, 0.6, len(s))
            i = int(round(t0 * SR)) - int(len(s) * 0.55)
            i = max(0, i)
            m = min(len(s), n - i)
            buf[i:i + m, 0] += s[:m] * vol * np.cos((pans[:m] + 1) * np.pi / 4) * 1.414
            buf[i:i + m, 1] += s[:m] * vol * np.sin((pans[:m] + 1) * np.pi / 4) * 1.414
        elif kind == "riser":
            add(buf, s, t0, vol)
        else:
            add(buf, s, t0, vol)
    return buf[: int(tl.dur * SR)]


def write_wav(path, x, peak=0.89):
    m = np.max(np.abs(x)) + 1e-9
    x = x / m * peak
    pcm = (x * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


if __name__ == "__main__":
    build = sys.argv[1]
    tl = default_timeline(build)
    write_wav(os.path.join(build, "music.wav"), build_music(tl))
    write_wav(os.path.join(build, "sfx.wav"), build_sfx(tl))
    print("ok", tl.dur)
