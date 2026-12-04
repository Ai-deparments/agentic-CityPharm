"""The sound of a video, measured on this server for watch_video's deep breakdown, with ffmpeg and numpy, no API
and no cost (ported from the owner's marketolog team, plugins/shared/video/sound.py):
  - every second: speech, speech over music, music, silence or other; its loudness and the voice pitch;
  - the voice: register, how lively the intonation is (pitch range), the pace (syllables per second), the emphasised
    moments (pitch and loudness up together), pauses;
  - music: present or not, where, how its energy builds or drops (the tempo comes from deep.py's beat tracker);
  - effect-like sounds: short bursts sorted by their spectrum (low hit, click, whoosh, ding);
  - the first 3 seconds, and the moments where the sound changes.
Measured, so approximate: it hears no words (the transcript does), no genre, no track names."""

from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Optional

SR = 16000
N, H = 640, 320                # 40 ms frames, 20 ms hop → 50 frames a second
FPS = SR // H
SILENT_DB = -45.0
F0_MIN, F0_MAX = 70, 400
VOICED = 0.5                   # normalised autocorrelation peak that counts as a voiced (pitched) frame


def _np():
    import numpy
    return numpy


def _fmt(t: float) -> str:
    return f"{int(t // 60)}:{t % 60:04.1f}"


def _pcm(np, video: Path, a: float, b: float):
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(video), "-vn", "-ac", "1",
           "-ar", str(SR), "-f", "s16le", "-"]
    data = subprocess.run(cmd, capture_output=True, timeout=600).stdout
    return np.frombuffer(data[:len(data) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0


def _frames(np, x):
    """Per 20 ms: loudness (dB), spectral centroid (Hz), flatness (0 tonal … 1 noise), pitch (Hz or 0)."""
    n = 1 + (len(x) - N) // H
    idx = np.arange(N)[None, :] + H * np.arange(n)[:, None]
    fr = x[idx] * np.hanning(N)[None, :]
    db = 10 * np.log10(np.mean(x[idx] ** 2, axis=1) + 1e-12)
    spec = np.abs(np.fft.rfft(fr, n=2 * N, axis=1)) ** 2
    freqs = np.fft.rfftfreq(2 * N, 1 / SR)
    band = (freqs >= 100) & (freqs <= 6000)
    p = spec[:, band] + 1e-12
    centroid = (p * freqs[band]).sum(axis=1) / p.sum(axis=1)
    flatness = np.exp(np.log(p).mean(axis=1)) / p.mean(axis=1)
    ac = np.fft.irfft(spec, axis=1)[:, :N]
    ac = ac / (ac[:, :1] + 1e-12)
    lo, hi = SR // F0_MAX, SR // F0_MIN
    lag = lo + np.argmax(ac[:, lo:hi], axis=1)
    peak = ac[np.arange(n), lag]
    rows = np.arange(n)
    lag2 = np.minimum(lag * 2, hi - 1)                 # octave error: the true period is often twice the pick
    lag = np.where(ac[rows, lag2] >= 0.85 * peak, lag2, lag)
    peak = ac[rows, lag]
    f0 = np.where((peak >= VOICED) & (db > SILENT_DB), SR / lag, 0.0)
    return db, centroid, flatness, f0


def _syllables(np, db) -> int:
    """Loudness peaks at least 2 dB above the dips around them, 0.1 s apart — about one per syllable (a music bed
    under the voice makes the dips shallow, so the bar is low)."""
    s = np.convolve(db, np.ones(3) / 3, mode="same")
    count, last = 0, -10
    for i in range(2, len(s) - 2):
        if s[i] >= s[i - 1] and s[i] > s[i + 1] and s[i] > SILENT_DB + 5 and i - last >= 5:
            left, right = s[max(0, i - 8):i].min(), s[i + 1:i + 9].min()
            if s[i] - max(left, right) >= 2:
                count, last = count + 1, i
    return count


def _seconds(np, db, centroid, flatness, f0):
    rows = []
    for k in range(0, len(db), FPS):
        d, c, fl, p = db[k:k + FPS], centroid[k:k + FPS], flatness[k:k + FPS], f0[k:k + FPS]
        if len(d) < FPS // 2:
            break
        loud = d[d > SILENT_DB]
        silent = 1 - len(loud) / len(d)
        voiced = float((p > 0).mean())
        mod = float(loud.std()) if len(loud) > 3 else 0.0
        floor = float(np.percentile(d, 15))
        if silent >= 0.7:
            kind = "silence"
        elif voiced >= 0.3 and mod >= 4.5:
            kind = "speech_over_music" if floor > -38 else "speech"
        elif (voiced >= 0.2 and mod < 4.5) or float(np.median(fl)) < 0.12:
            kind = "music"
        else:
            kind = "other"
        voiced_f0 = p[p > 0]
        rows.append({"sec": k / FPS, "sound": kind,
                     "loud_db": round(float(10 * np.log10(np.mean(10 ** (d / 10)) + 1e-12))),
                     "pitch_hz": round(float(np.median(voiced_f0))) if len(voiced_f0) >= 5 else None,
                     "syllables": _syllables(np, d) if kind.startswith("speech") else None,
                     "_centroid": float(np.median(c)), "_flat": float(np.median(fl))})
    for i in range(1, len(rows) - 1):                 # a lone second between two agreeing ones follows them
        p, r, n = rows[i - 1]["sound"], rows[i]["sound"], rows[i + 1]["sound"]
        if p == n != r and "silence" not in (p, r):
            rows[i]["sound"] = p
    return rows


def _voice(np, rows, db, f0, a) -> dict:
    sp = [r for r in rows if r["sound"].startswith("speech")]
    if not sp:
        return {"present": False}
    clean = [r for r in sp if r["sound"] == "speech"]        # music notes would widen the pitch range
    src = clean if len(clean) >= 5 else sp
    idx = np.concatenate([np.arange(int(r["sec"] * FPS), int(r["sec"] * FPS) + FPS) for r in src])
    idx = idx[idx < len(f0)]
    pitch = f0[idx][f0[idx] > 0]
    out = {"present": True, "speech_seconds": len(sp)}
    if len(pitch) >= 20:
        p10, p50, p90 = (float(np.percentile(pitch, q)) for q in (10, 50, 90))
        span = 12 * math.log2(p90 / p10)
        out["pitch_hz"] = {"median": round(p50), "p10": round(p10), "p90": round(p90)}
        out["register"] = "low" if p50 < 165 else "medium" if p50 < 255 else "high"
        out["intonation"] = ("monotone (flat, little melody)" if span < 4 else "natural" if span < 8 else
                             "very expressive (wide melody, energetic)")
        out["pitch_range_semitones"] = round(span, 1)
    syl = sum(r["syllables"] or 0 for r in sp)
    rate = syl / len(sp)
    out["syllables_per_sec"] = round(rate, 1)
    out["pace"] = "slow" if rate < 2.5 else "normal" if rate < 4.5 else "fast"
    loud = np.array([r["loud_db"] for r in sp], dtype=float)
    out["loudness_steadiness"] = "steady" if loud.std() < 3 else "varied" if loud.std() < 6 else "very varied (shouts / whispers)"
    # emphasis: pitch and loudness up together against the voice's own level, inside speech only
    v = np.zeros(len(f0), dtype=bool)
    v[idx] = True
    v &= f0 > 0
    if v.sum() > 50:
        zf = (f0 - f0[v].mean()) / (f0[v].std() + 1e-6)
        zl = (db - db[v].mean()) / (db[v].std() + 1e-6)
        score = np.where(v, np.minimum(zf, zl), -9)
        marks, last = [], -9.0
        for i in np.argsort(-score):
            if score[i] < 0.8 or len(marks) >= 6:
                break
            t = i / FPS
            if all(abs(t - m) >= 1.0 for m in marks):
                marks.append(t)
        out["emphasis"] = [{"time": _fmt(a + t), "what": "pitch and loudness up together (a stressed word)"}
                           for t in sorted(marks)]
    return out


def _music(np, rows, tempo: dict) -> dict:
    m = [r for r in rows if r["sound"] in ("music", "speech_over_music")]
    share = len(m) / len(rows) if rows else 0
    present = share >= 0.2 or (tempo.get("beat_confidence") or 0) >= 0.3
    out = {"present": bool(present), "share_pct": round(100 * share)}
    if not present:
        return out
    out["where"] = _ranges([r["sec"] for r in m])
    loud = [r["loud_db"] for r in m]
    if len(loud) >= 6:
        third = len(loud) // 3
        first, last = sum(loud[:third]) / third, sum(loud[-third:]) / third
        out["energy"] = ("builds up (louder towards the end)" if last - first >= 3 else
                         "drops (quieter towards the end)" if first - last >= 3 else "steady")
    if tempo.get("bpm"):
        out["tempo_bpm"] = tempo["bpm"]
        out["beat_confidence"] = tempo.get("beat_confidence")
    out["under_speech"] = any(r["sound"] == "speech_over_music" for r in rows)
    return out


def _ranges(secs: list) -> list:
    out, start, prev = [], None, None
    for s in sorted(secs) + [None]:
        if start is None:
            start = prev = s
        elif s is None or s - prev > 1.01:
            out.append(f"{_fmt(start)}–{_fmt(prev + 1)}")
            start = prev = s
        else:
            prev = s
    return out[:12]


def _effects(np, db, centroid, flatness, f0, a) -> list:
    """Short unvoiced bursts: +10 dB within 60 ms, back down within 0.4 s; a voiced start is a syllable, not an
    effect."""
    out, last = [], -9.0
    for i in range(3, len(db) - 20):
        if db[i] - db[i - 3] >= 10 and db[i] > -30:
            t = i / FPS
            if t - last < 0.5 or (f0[i:i + 6] > 0).sum() >= 2:
                continue
            tail = db[i:i + 20]
            if (tail < db[i] - 8).any():
                c, fl = float(centroid[i]), float(flatness[i])
                kind = ("ding / chime (tonal)" if fl < 0.08 and c > 1500 else
                        "whoosh / swish" if c > 3000 and fl > 0.3 else
                        "low hit / boom" if c < 800 else "click / knock / clap")
                out.append({"time": _fmt(a + t), "kind": kind, "jump_db": round(float(db[i] - db[i - 3]), 1),
                            "_t": t})
                last = t
    return sorted(out, key=lambda e: -e["jump_db"])[:15]


def _changes(rows, a) -> list:
    out = []
    for p, r in zip(rows, rows[1:]):
        why = []
        if r["sound"] != p["sound"]:
            why.append(f"{p['sound']} → {r['sound']}")
        if abs(r["loud_db"] - p["loud_db"]) >= 6:
            why.append(f"loudness {p['loud_db']} → {r['loud_db']} dB")
        if r["pitch_hz"] and p["pitch_hz"] and abs(12 * math.log2(r["pitch_hz"] / p["pitch_hz"])) >= 4:
            why.append(f"voice pitch {p['pitch_hz']} → {r['pitch_hz']} Hz")
        if why:
            out.append({"time": _fmt(a + r["sec"]), "change": "; ".join(why)})
    return out[:25]


def _hook(rows, voice, effects, a) -> str:
    first = [r for r in rows if r["sec"] < 3]
    if not first:
        return ""
    parts = ["first 3 s: " + ", ".join(f"{_fmt(a + r['sec'])} {r['sound']} ({r['loud_db']} dB)" for r in first)]
    speech = next((r["sec"] for r in rows if r["sound"].startswith("speech")), None)
    parts.append("speech starts at " + _fmt(a + speech) if speech is not None else "no speech")
    if speech is not None and speech >= 1.5:
        parts.append("a slow start: the first words come late")
    rest = [r["loud_db"] for r in rows[3:]]
    if rest:
        diff = sum(r["loud_db"] for r in first) / len(first) - sum(rest) / len(rest)
        if diff >= 3:
            parts.append(f"the opening is {diff:.0f} dB louder than the rest")
        elif diff <= -3:
            parts.append(f"the opening is {-diff:.0f} dB quieter than the rest")
    early = [e for e in effects if e["_t"] < 3]
    if early:
        parts.append("effects in the opening: " + ", ".join(f"{e['time']} {e['kind']}" for e in early))
    return "; ".join(parts)


def analyse(video: Path, a: float, b: float, tempo: Optional[dict] = None) -> dict:
    np = _np()
    x = _pcm(np, video, a, b)
    if len(x) < SR:
        return {"note": "less than a second of sound"}
    db, centroid, flatness, f0 = _frames(np, x)
    rows = _seconds(np, db, centroid, flatness, f0)
    voice = _voice(np, rows, db, f0, a)
    effects = _effects(np, db, centroid, flatness, f0, a)
    per_second = [{"t": _fmt(a + r["sec"]), **{k: v for k, v in r.items()
                                               if not k.startswith("_") and k != "sec" and v is not None}}
                  for r in rows]
    if len(per_second) > 90:                       # long parts: every 5th second
        per_second = per_second[::5]
    return {
        "heard_by": "local measurement (ffmpeg + numpy) — approximate; it hears no words, genre or track names",
        "music": _music(np, rows, tempo or {}),
        "voice": voice,
        "sound_effects": [{k: v for k, v in e.items() if k != "_t"} for e in effects],
        "audio_hook": _hook(rows, voice, effects, a),
        "changes": _changes(rows, a),
        "per_second": per_second,
    }
