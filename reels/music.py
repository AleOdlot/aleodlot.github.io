"""Własny podkład lo-fi (bez praw autorskich innych osób). Każdy seed daje trochę inną wersję."""
import wave
import numpy as np

SR = 44100

PROGS = [  # (bas, akordy) – ciepłe akordy maj7/min7
    [(41, [57, 60, 64, 67]), (40, [55, 59, 62, 67]), (38, [57, 60, 64, 65]), (43, [55, 59, 62, 65])],
    [(45, [55, 60, 64, 67]), (41, [57, 60, 64, 67]), (43, [55, 59, 62, 66]), (40, [55, 59, 62, 67])],
    [(38, [53, 57, 60, 64]), (43, [53, 57, 59, 62]), (36, [55, 59, 62, 64]), (45, [55, 60, 64, 67])],
    [(41, [57, 60, 64, 67]), (43, [55, 59, 62, 65]), (40, [55, 59, 62, 67]), (45, [55, 60, 64, 67])],
]
HOOKS = [
    [(0, 72), (.75, 76), (1.5, 79), (2.5, 76), (3, 74)],
    [(0, 76), (1, 74), (1.5, 72), (2.5, 69), (3, 72)],
    [(0, 79), (.5, 76), (1.5, 74), (2, 72), (3, 74)],
]


def make_lofi(path, dur, seed=0):
    rng = np.random.default_rng(seed)
    N = int(dur * SR)
    tr = int(rng.integers(-2, 3))                 # transpozycja
    bpm = float(rng.uniform(78, 86))
    prog = PROGS[seed % len(PROGS)]
    hook = HOOKS[(seed // len(PROGS)) % len(HOOKS)]
    B = 60 / bpm
    BAR = 4 * B

    def hz(m): return 440 * 2 ** ((m + tr - 69) / 12)
    def tt(n): return np.arange(n) / SR

    def lp(x, cut):
        k = max(1, int(SR / (2 * np.pi * cut)))
        for _ in range(3):
            x = np.convolve(x, np.ones(k) / k, "same")
        return x

    def put(buf, t0, sig):
        i = int(round(t0 * SR))
        if i >= N: return
        if i < 0: sig, i = sig[-i:], 0
        j = min(N, i + len(sig)); buf[i:j] += sig[:j - i]

    def rhodes(m, length, vel=1.):
        n = int(length * SR); t = tt(n); f = hz(m)
        mod = np.sin(2 * np.pi * f * t) * (1.6 * np.exp(-t / .25) + .25)
        s = np.sin(2 * np.pi * f * t + mod) * np.exp(-t / 1.6) + .12 * np.sin(2 * np.pi * f * 7 * t) * np.exp(-t / .03)
        e = np.minimum(1, t / .004) * np.minimum(1, (length - t) / .15)
        return s * e * (1 + .12 * np.sin(2 * np.pi * 4.2 * t)) * .16 * vel

    def kalimba(m, vel=1.):
        n = int(1.6 * SR); t = tt(n); f = hz(m)
        s = np.sin(2 * np.pi * f * t) * np.exp(-t / .55) + .25 * np.sin(2 * np.pi * f * 5.4 * t) * np.exp(-t / .04)
        return s * np.minimum(1, t / .002) * .17 * vel

    def sub(m, length, vel=1.):
        n = int(length * SR); t = tt(n); f = hz(m)
        e = np.minimum(1, t / .015) * np.minimum(1, (length - t) / .05) * (.6 + .4 * np.exp(-t / .3))
        return (np.sin(2 * np.pi * f * t) + .15 * np.sin(4 * np.pi * f * t)) * e * .34 * vel

    def kick(v=1.):
        n = int(.4 * SR); t = tt(n); f = 45 + 70 * np.exp(-t / .035)
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / .16) * .65 * v

    def snap():
        n = int(.2 * SR); t = tt(n)
        return lp(rng.standard_normal(n), 2500) * np.exp(-t / .07) * .12

    def hat():
        n = int(.06 * SR); t = tt(n); s = rng.standard_normal(n)
        return (s - lp(s, 5000)) * np.exp(-t / .015) * .025

    def reverb(x, secs, wet, sd):
        r = np.random.default_rng(sd); n = int(secs * SR); t = tt(n)
        ir = lp(r.standard_normal(n) * np.exp(-t / (secs / 5)), 5000); ir[:int(.02 * SR)] = 0
        L = len(x) + n; F = 1 << (L - 1).bit_length()
        y = np.fft.irfft(np.fft.rfft(x, F) * np.fft.rfft(ir, F), F)[:len(x)]
        y = y / (np.abs(y).max() + 1e-9) * (np.abs(x).max() + 1e-9)
        return x * (1 - wet * .4) + wet * y

    keys, bass, drm, mel = (np.zeros(N) for _ in range(4))
    nb = int(dur / BAR) + 2
    for b in range(nb):
        t0 = b * BAR
        root, ch = prog[b % 4]
        for k, m in enumerate(ch):
            put(keys, t0 + k * .018, rhodes(m, BAR * .95, .9))
        put(keys, t0 + 2.5 * B, rhodes(ch[-1] + 12, B * 1.2, .45))
        put(bass, t0, sub(root, B * 1.8)); put(bass, t0 + 2.5 * B, sub(root + 7, B * 1.2, .7))
        if b >= 1:
            sw = .06 * B
            put(drm, t0, kick(.9)); put(drm, t0 + 2.5 * B + sw, kick(.6))
            for beat in range(4):
                if beat in (1, 3): put(drm, t0 + beat * B, snap())
                put(drm, t0 + beat * B, hat()); put(drm, t0 + beat * B + B / 2 + sw, hat() * .7)
        if b >= 2 and b % 2 == 0:
            for off, m in hook:
                put(mel, t0 + off * B, kalimba(m, .7))

    vinyl = lp(rng.standard_normal(N), 1500) * .006
    pops = np.zeros(N); pops[rng.integers(0, N, 60)] = rng.uniform(.05, .15, 60)
    keys = lp(reverb(keys, 2.2, .35, 3), 6000); mel = reverb(mel, 2.5, .45, 4)
    center = bass + drm * .9 + vinyl + lp(pops, 3000) * 2
    wide = keys + mel * .8
    d = int(.015 * SR); sh = np.zeros(N); sh[d:] = wide[:-d]
    st = np.stack([center + wide * .85 + sh * .15, center + wide * .15 + sh * .85], 1)
    t = tt(N)
    st *= np.minimum(1, t / .6)[:, None] * np.minimum(1, (dur - t) / 2.0)[:, None]
    st = st / np.abs(st).max() * 1.15
    st = np.tanh(st) / np.tanh(1.15) * .85
    with wave.open(path, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((st * 32767).astype(np.int16).tobytes())
    return path
