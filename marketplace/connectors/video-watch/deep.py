"""Deep breakdown of a video (or a part of it) for watch_video: every cut and shot, pacing timeline,
beats and cut-on-beat sync, loudness hits, silences, colours per shot, and the sound itself (music, voice
tone and pace, emphasis, sound effects, second by second) measured locally by sound.py — no API, no cost.
Measurements here use ffmpeg + plain Python (Pillow for the colours). Ported from the owner's marketolog team
(plugins/shared/video/deep.py) without its Gemini listening: study_video is the Gemini tool here.

light_map() — light timeline for any length (keyframes only, fast): where the picture changes, gets louder or
         goes quiet — for finding the parts worth a deep look.
deep() — everything, for parts up to DEEP_MAX seconds."""

from __future__ import annotations

import logging
import math
import re
import subprocess
from array import array
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

sound: Any = None            # sound.py, set by tools.py (the connector's modules are loaded by path)

logger = logging.getLogger(__name__)

DEEP_MAX = 5 * 60            # deep needs every frame decoded: ~1 min of work per 5 min of video
CUT_THRESHOLD = 5.0          # scdet score; checked by eye on a fast-cut Short: 5 finds every cut, 8 misses some
CUT_MIN_GAP = 0.3            # seconds; flashes and whip pans give several scores in a row
MAP_CHANGE_THRESHOLD = 12.0  # keyframe-to-keyframe score that counts as a visual change
SR = 8000                    # audio analysis sample rate
HOP = 80                     # 10 ms
SILENCE_DB = -40.0
MIN_SILENCE = 0.4
ON_BEAT = 0.08               # seconds
BEAT_RELIABLE = 0.2          # autocorrelation peak; synthetic beats give 0.7-1.0, busy real mixes 0.05-0.2
ACCENT_SD = 2.0              # onset strength (in standard deviations) that counts as a musical accent
MAX_ROWS = 300
MAX_SHOT_FRAMES = 60
SHOT_LAYOUT = {"width": 360, "cols": 4, "per_sheet": 12}

def _run(cmd: list, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def _fmt(t: float) -> str:
    t = max(t, 0)
    if t >= 3600:
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:04.1f}"
    return f"{int(t // 60)}:{t % 60:04.1f}"


def default_bucket(span: float) -> int:
    for limit, bucket in ((90, 1), (300, 5), (1200, 30)):
        if span <= limit:
            return bucket
    return 60


def _bucket(span: float, wanted) -> tuple:
    """(bucket_seconds, note or None) — at most MAX_ROWS rows."""
    try:
        bucket = max(1, min(int(wanted), 600)) if wanted else default_bucket(span)
    except (TypeError, ValueError):
        bucket = default_bucket(span)
    if span / bucket > MAX_ROWS:
        need = math.ceil(span / MAX_ROWS)
        return need, (f"{bucket} s buckets would exceed {MAX_ROWS} rows, {need} s used instead; for smaller buckets "
                      "give a shorter range with start/end.")
    return bucket, None


# --- picture ------------------------------------------------------------------

_FRAME = re.compile(r"pts_time:([\d.]+)")
_KEY = re.compile(r"lavfi\.(signalstats\.YAVG|signalstats\.SATAVG|scd\.score)=([\d.\-]+)")


def _video_stats(video: Path, a: float, b: float, keyframes_only: bool) -> list:
    """Per decoded frame: (time, brightness 0-255, saturation 0-255, scene-change score)."""
    cmd = ["ffmpeg", "-v", "error", "-threads", "0"]
    if keyframes_only:
        cmd += ["-skip_frame", "nokey"]
    cmd += ["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(video), "-an",
            "-vf", "scale=160:-2,signalstats,scdet=threshold=0,metadata=mode=print:file=-", "-f", "null", "-"]
    proc = _run(cmd)
    rows, cur = [], None
    for line in proc.stdout.splitlines():
        m = _FRAME.search(line)
        if m:
            if cur:
                rows.append(cur)
            cur = {"t": a + float(m.group(1)), "y": 0.0, "s": 0.0, "sc": 0.0}
            continue
        k = _KEY.search(line)
        if k and cur is not None:
            cur[{"signalstats.YAVG": "y", "signalstats.SATAVG": "s", "scd.score": "sc"}[k.group(1)]] = float(k.group(2))
    if cur:
        rows.append(cur)
    return rows


def _cuts(frames: list, a: float) -> list:
    cuts = []
    for f in frames:
        if f["sc"] >= CUT_THRESHOLD and f["t"] - a > 0.1:
            if cuts and f["t"] - cuts[-1]["t"] < CUT_MIN_GAP:
                if f["sc"] > cuts[-1]["score"]:
                    cuts[-1] = {"t": f["t"], "score": f["sc"]}
                continue
            cuts.append({"t": f["t"], "score": f["sc"]})
    return cuts


def _shots(cuts: list, a: float, b: float) -> list:
    edges = [a] + [c["t"] for c in cuts] + [b]
    return [{"n": i + 1, "start": s, "end": e} for i, (s, e) in enumerate(zip(edges, edges[1:])) if e - s > 0.05]


def _median(values: list) -> float:
    v = sorted(values)
    if not v:
        return 0.0
    mid = len(v) // 2
    return v[mid] if len(v) % 2 else (v[mid - 1] + v[mid]) / 2


# --- colours ------------------------------------------------------------------

def _colors(path: Path) -> dict:
    """Measured on the picture itself: flat black bars (letterbox, caption areas) are cut off first."""
    from PIL import Image, ImageChops, ImageStat

    img = Image.open(path).convert("RGB")
    box = img.convert("L").point(lambda x: 255 if x > 18 else 0).getbbox()
    if box and (box[2] - box[0]) * (box[3] - box[1]) >= 0.3 * img.width * img.height:
        img = img.crop(box)
    small = img.resize((96, max(1, int(96 * img.height / img.width))))
    r, g, b = ImageStat.Stat(small).mean
    v = ImageStat.Stat(small.convert("L")).mean[0]
    rr, gg, bb = small.split()
    chroma = ImageChops.subtract(ImageChops.lighter(ImageChops.lighter(rr, gg), bb),
                                 ImageChops.darker(ImageChops.darker(rr, gg), bb))
    s = ImageStat.Stat(chroma).mean[0]
    contrast = ImageStat.Stat(small.convert("L")).stddev[0]
    q = small.quantize(colors=5, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts) or 1
    dominant = [{"hex": "#%02x%02x%02x" % tuple(pal[i * 3:i * 3 + 3]), "share": round(c / total, 2)}
                for c, i in counts[:3]]
    return {"brightness": round(v / 2.55), "saturation": round(s / 2.55), "contrast": round(contrast / 2.55),
            "warmth": round((r - b) / 2.55), "colors": dominant}


def _palette_strip(items: list, out: Path) -> str:
    """One column per shot/slide: its 3 main colours stacked by share, numbered."""
    from PIL import Image, ImageDraw, ImageFont

    w, h, label = 44, 160, 22
    strip = Image.new("RGB", (w * len(items), h + label), "black")
    draw = ImageDraw.Draw(strip)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 14)
    except Exception:
        font = ImageFont.load_default()
    for i, it in enumerate(items):
        y, colors = label, it["colors"]
        total = sum(c["share"] for c in colors) or 1
        for k, c in enumerate(colors):
            hh = h - (y - label) if k == len(colors) - 1 else round(h * c["share"] / total)
            draw.rectangle((i * w, y, (i + 1) * w - 2, y + hh), fill=c["hex"])
            y += hh
        draw.text((i * w + 4, 3), str(it["n"]), fill="yellow", font=font)
    strip.save(out, quality=90)
    return str(out)


# --- sound --------------------------------------------------------------------

def _pcm(video: Path, a: float, b: float, lowpass: bool = False) -> array:
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(video), "-vn", "-ac", "1",
           "-ar", str(SR)]
    if lowpass:
        cmd += ["-af", "lowpass=f=180"]
    cmd += ["-f", "s16le", "-"]
    data = subprocess.run(cmd, capture_output=True, timeout=600).stdout
    samples = array("h")
    samples.frombytes(data[:len(data) // 2 * 2])
    return samples


def _envelope(samples: array) -> list:
    """dBFS per HOP."""
    out = []
    for i in range(0, len(samples) - HOP + 1, HOP):
        chunk = samples[i:i + HOP]
        ms = sum(x * x for x in chunk) / HOP
        out.append(10 * math.log10(ms / (32768.0 ** 2)) if ms > 0 else -100.0)
    return out


def _onsets(env_full: list, env_low: list) -> list:
    """Onset strength: rises in full-band and bass loudness, local mean removed, scaled to unit spread."""
    n = min(len(env_full), len(env_low))
    raw = [0.0] * n
    for i in range(1, n):
        raw[i] = max(0.0, env_full[i] - env_full[i - 1]) + max(0.0, env_low[i] - env_low[i - 1])
    win, acc, o = 40, 0.0, [0.0] * n     # 0.4 s moving average
    for i in range(n):
        acc += raw[i] - (raw[i - win] if i >= win else 0.0)
        o[i] = max(0.0, raw[i] - acc / min(i + 1, win))
    mean = sum(o) / n if n else 0.0
    sd = math.sqrt(sum((v - mean) ** 2 for v in o) / n) if n else 0.0
    return [v / sd for v in o] if sd > 0 else o


def _tempo(onset: list) -> tuple:
    """(period in hops, confidence 0-1) from the autocorrelation, 60-200 BPM, mildly preferring ~120."""
    n = len(onset)
    if n < 300:
        return None, 0.0
    mean = sum(onset) / n
    x = [v - mean for v in onset]
    energy = sum(v * v for v in x) or 1.0
    best, best_score, best_ac = None, -1.0, 0.0
    fps = SR / HOP
    for lag in range(int(fps * 60 / 200), int(fps * 60 / 60) + 1):
        ac = sum(x[i] * x[i + lag] for i in range(0, n - lag, 2)) * 2 / energy
        bpm = 60 * fps / lag
        score = ac * math.exp(-0.5 * (math.log2(bpm / 120) / 0.9) ** 2)
        if score > best_score:
            best, best_score, best_ac = lag, score, ac
    return best, max(0.0, min(1.0, best_ac))


def _beats(onset: list, period: int) -> list:
    """Dynamic-programming beat tracker (Ellis 2007): beats on strong onsets, spaced about one period."""
    n = len(onset)
    score, back = list(onset), [-1] * n
    lo, hi = max(1, period // 2), period * 2
    penalty = {d: 100.0 * math.log(d / period) ** 2 for d in range(lo, hi + 1)}   # Ellis' "tightness"
    for t in range(n):
        best, arg = 0.0, -1
        for p in range(max(0, t - hi), t - lo + 1):
            v = score[p] - penalty[t - p]
            if v > best:
                best, arg = v, p
        if arg >= 0:
            score[t] = onset[t] + best
            back[t] = arg
    tail = max(range(max(0, n - period), n), key=lambda i: score[i]) if n else -1
    beats = []
    while tail >= 0:
        beats.append(tail)
        tail = back[tail]
    return beats[::-1]


def _accent_sync(onset: list, cut_times: list, a: float) -> dict:
    """Do cuts land on musical accents (hits, kicks, snares)? Needs no tempo. chance = share of the timeline
    lying within ON_BEAT of an accent, i.e. how often a random cut would 'hit' one."""
    if not cut_times or not onset:
        return {}
    w = int(ON_BEAT * SR / HOP)
    accents = [i for i, v in enumerate(onset) if v >= ACCENT_SD]
    near = [False] * len(onset)
    for i in accents:
        for j in range(max(0, i - w), min(len(onset), i + w + 1)):
            near[j] = True
    hit = sum(1 for c in cut_times if 0 <= int((c - a) * SR / HOP) < len(near) and near[int((c - a) * SR / HOP)])
    return {"cuts_on_accent": f"{hit}/{len(cut_times)}",
            "cuts_on_accent_pct": round(100 * hit / len(cut_times)),
            "accent_chance_pct": round(100 * sum(near) / len(near))}


def _silences(env: list, a: float) -> list:
    out, start = [], None
    for i, db in enumerate(env + [0.0]):
        if db < SILENCE_DB and start is None:
            start = i
        elif db >= SILENCE_DB and start is not None:
            if (i - start) * HOP / SR >= MIN_SILENCE:
                out.append((a + start * HOP / SR, a + i * HOP / SR))
            start = None
    return out


def _hits(env: list, a: float) -> list:
    """Sudden jumps in loudness (drops, hits, bass entries): +8 dB within 0.3 s, at most one per second."""
    win = 20   # 0.2 s smoothing
    if len(env) <= win * 3:
        return []
    smooth = [sum(env[i:i + win]) / win for i in range(len(env) - win)]
    out, last = [], -10.0
    for i in range(30, len(smooth)):
        jump = smooth[i] - min(smooth[i - 30:i])
        t = a + (i + win // 2) * HOP / SR
        if jump >= 8 and smooth[i] > -35 and t - last >= 1.0:
            out.append({"t": t, "jump_db": round(jump, 1)})
            last = t
    return sorted(out, key=lambda h: -h["jump_db"])[:12]


# --- timeline -----------------------------------------------------------------

def _timeline(a: float, b: float, bucket: int, frames: list, cut_times: list, env: list, beats: list,
              cut_key: str = "cuts") -> list:
    rows = []
    t = a
    while t < b - 0.01:
        e = min(t + bucket, b)
        fr = [f for f in frames if t <= f["t"] < e]
        lo, hi = int((t - a) * SR / HOP), int((e - a) * SR / HOP)
        seg = env[lo:hi]
        row = {"t": _fmt(t), cut_key: sum(1 for c in cut_times if t <= c < e)}
        if seg:
            loud = [d for d in seg if d > -100]
            row["loud_db"] = round(sum(loud) / len(loud)) if loud else -100
            row["silence_pct"] = round(100 * sum(1 for d in seg if d < SILENCE_DB) / len(seg))
        if fr:
            row["bright"] = round(sum(f["y"] for f in fr) / len(fr) / 2.55)
            row["sat"] = min(100, round(sum(f["s"] for f in fr) / len(fr) / 1.28))
        if beats:
            row["beats"] = sum(1 for x in beats if t <= x < e)
        rows.append(row)
        t = e
    return rows


# --- entry points -------------------------------------------------------------

def light_map(video: Path, a: float, b: float, bucket_arg=None, has_audio: bool = True) -> dict:
    """Light timeline for a long video: keyframe changes, brightness, loudness, silence per bucket."""
    bucket, note = _bucket(b - a, bucket_arg)
    with ThreadPoolExecutor(2) as pool:
        fut_frames = pool.submit(_video_stats, video, a, b, True)
        fut_env = pool.submit(lambda: _envelope(_pcm(video, a, b))) if has_audio else None
        frames = fut_frames.result()
        env = fut_env.result() if fut_env else []
    changes = [f["t"] for f in frames[1:] if f["sc"] >= MAP_CHANGE_THRESHOLD]
    out = {
        "mode": "map",
        "bucket_seconds": bucket,
        "timeline": _timeline(a, b, bucket, frames, changes, env, [], cut_key="visual_changes"),
        "silences": [f"{_fmt(s)}–{_fmt(e)}" for s, e in _silences(env, a) if e - s >= 2][:60] if env else [],
        "legend": ("visual_changes — number of sharp picture changes (from keyframes, approximate); "
                   "loud_db — average loudness (0 is loudest, below -40 is silence); silence_pct — share of silence; "
                   "bright/sat — brightness/saturation 0-100. Many changes = editing/b-roll, few changes = "
                   "a screen recording or a talking person."),
    }
    if note:
        out["bucket_note"] = note
    return out


def deep(video: Path, a: float, b: float, work: Path, has_audio: bool, bucket_arg=None,
         extract=None, sheets=None, prefix: str = "") -> dict:
    """Full breakdown of [a, b] (<= DEEP_MAX). extract/sheets: watch.py's frame helpers."""
    bucket, note = _bucket(b - a, bucket_arg)
    with ThreadPoolExecutor(4) as pool:
        fut_frames = pool.submit(_video_stats, video, a, b, False)
        fut_full = pool.submit(lambda: _envelope(_pcm(video, a, b))) if has_audio else None
        fut_low = pool.submit(lambda: _envelope(_pcm(video, a, b, lowpass=True))) if has_audio else None
        frames = fut_frames.result()
        env = fut_full.result() if fut_full else []
        env_low = fut_low.result() if fut_low else []

        cuts = _cuts(frames, a)
        shots = _shots(cuts, a, b)
        lengths = [s["end"] - s["start"] for s in shots]

        # one frame from the middle of every shot (evenly chosen when there are too many)
        chosen = shots if len(shots) <= MAX_SHOT_FRAMES else \
            [shots[round(i * (len(shots) - 1) / (MAX_SHOT_FRAMES - 1))] for i in range(MAX_SHOT_FRAMES)]
        grabbed = extract(video, [round((s["start"] + s["end"]) / 2, 2) for s in chosen], work,
                          SHOT_LAYOUT["width"], prefix + "shot_")
        for s, f in zip(chosen, grabbed):
            f["time"] = f"{_fmt(s['start'])} · {s['end'] - s['start']:.1f}s"
            s["frame"] = f["path"]
            try:
                s.update(_colors(f["path"]))
            except Exception:
                pass
        shot_sheets = sheets(grabbed, work, SHOT_LAYOUT, prefix + "shots_") if grabbed else []

        sync, beats = {}, []
        cut_times = [c["t"] for c in cuts]
        if env and env_low:
            onset = _onsets(env, env_low)
            sync.update(_accent_sync(onset, cut_times, a))
            period, conf = _tempo(onset)
            if period:
                sync["bpm"] = round(60 * SR / HOP / period)
                sync["beat_confidence"] = round(conf, 2)
                if conf >= BEAT_RELIABLE:
                    beats = [a + i * HOP / SR for i in _beats(onset, period)]
                    near = [min((abs(c - x) for x in beats), default=9) for c in cut_times]
                    on = sum(1 for d in near if d <= ON_BEAT)
                    sync["cuts_on_beat"] = f"{on}/{len(cut_times)}"
                    sync["cuts_on_beat_pct"] = round(100 * on / len(cut_times)) if cut_times else None
                    sync["beat_chance_pct"] = round(100 * min(1.0, 2 * ON_BEAT / (period * HOP / SR)))
                else:
                    sync["beat_note"] = ("The beat was detected unreliably (unclear or mixed rhythm) — for the tempo "
                                         "rely on the editing rhythm (cuts_on_accent) and audio.music.where, not on a tempo.")
        hits = _hits(env, a) if env else []
        for h in hits:
            d = min((abs(c - h["t"]) for c in cut_times), default=None)
            h["cut_within_0.15s"] = d is not None and d <= 0.15
            h["time"] = _fmt(h.pop("t"))
        if has_audio:
            try:
                audio = sound.analyse(video, a, b, {k: sync.get(k) for k in ("bpm", "beat_confidence")})
            except Exception as exc:
                logger.warning("local sound analysis failed: %s", exc)
                audio = {"error": f"local sound analysis failed: {exc}"}
        else:
            audio = {"note": "the video has no audio"}

    span = b - a
    result = {
        "mode": "deep",
        "span": f"{_fmt(a)}–{_fmt(b)}",
        "shots": {
            "count": len(shots),
            "cuts_per_minute": round(len(cuts) / span * 60, 1) if span else 0,
            "avg_sec": round(sum(lengths) / len(lengths), 2) if lengths else None,
            "median_sec": round(_median(lengths), 2) if lengths else None,
            "shortest_sec": round(min(lengths), 2) if lengths else None,
            "longest_sec": round(max(lengths), 2) if lengths else None,
            "cuts_in_first_3s": sum(1 for c in cut_times if c - a < 3),
            "list": [{k: (_fmt(v) if k in ("start", "end") else v) for k, v in s.items() if k != "frame"}
                     for s in shots[:150]],
        },
        "shot_sheets": shot_sheets,
        "timeline": _timeline(a, b, bucket, frames, cut_times, env, beats),
        "bucket_seconds": bucket,
    }
    if len(shots) > MAX_SHOT_FRAMES:
        result["shots"]["note"] = f"Frames taken for {MAX_SHOT_FRAMES} of {len(shots)} scenes (evenly sampled)."
    colored = [s for s in chosen if s.get("colors")]
    if colored:
        result["palette_strip"] = _palette_strip(colored, work / f"{prefix}palette.jpg")
    if sync:
        result["music_sync"] = sync
    if hits:
        result["loudness_hits"] = hits
    if env:
        result["silences"] = [f"{_fmt(s)}–{_fmt(e)}" for s, e in _silences(env, a)][:40]
    result["audio"] = audio
    if note:
        result["bucket_note"] = note
    result["legend"] = (
        "shots.list — every scene: start, end, frame metrics (bright/saturation/contrast 0-100, "
        "warmth: + warm, - cool) and its 3 main colours. shot_sheets — one frame from every scene ('#n start · "
        "duration'). palette_strip — colours by scene. music_sync — is the editing matched to the music: cuts_on_accent — cuts landing on "
        "accents in the music (kick, snare, hit), accent_chance_pct — the chance of landing there by accident; cuts_on_beat — landing on "
        "the beat (only when the beat is reliable), beat_chance_pct — chance. Say the editing follows the music only if the "
        "percentage is well (1.5-2 times) above chance; beat_confidence below 0.2 means an unreliable beat (no music, no rhythm or mixed) — "
        "word the conclusion carefully. loudness_hits — places where the sound jumps (a drop, a hit) and whether "
        "they match a cut. audio — the sound measured here (approximate, no words or genre): per_second (speech / "
        "speech_over_music / music / silence / other, loudness, voice pitch, syllables), voice (register, "
        "intonation from the pitch range, pace in syllables per second, emphasis — stressed moments), music (where, "
        "energy, tempo), sound_effects (short bursts by kind), audio_hook (the first 3 s), changes (where the sound "
        "shifts).")
    return result


def image_colors(slides: list, work: Path) -> dict:
    """Colours of photo/carousel slides: per slide, plus one palette strip."""
    items = []
    for s in slides:
        try:
            items.append({"n": s["n"], **_colors(Path(s["path"]))})
        except Exception:
            continue
    if not items:
        return {}
    return {"per_slide": items, "palette_strip": _palette_strip(items, work / "slides_palette.jpg")}
