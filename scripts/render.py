"""Render the video(s) for a slug with Remotion.

    python scripts/render.py <slug>                 # formats from config.json
    python scripts/render.py <slug> --format Wide
"""
import argparse
import os
import sys

import json
import shutil
import subprocess

from common import IS_WINDOWS, OUT, ROOT, load_config, out_dir, read_json, run, video_dir, which, write_json


def clip_seconds(p) -> float:
    r = subprocess.run([which("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "json",
                        str(p)], capture_output=True, text=True, check=True)
    return float(json.loads(r.stdout)["format"]["duration"])


def film_props(slug: str, script: dict, cfg: dict, allow_missing: bool) -> dict:
    d = video_dir(slug)
    pub = ROOT / "public" / "films" / slug
    pub.mkdir(parents=True, exist_ok=True)
    clips, missing = [], []
    for i in range(1, len(script["scenes"]) + 1):
        src = d / "clips" / f"shot_{i:02d}.mp4"
        if not src.exists():
            missing.append(i)
            clips.append(None)
            continue
        dst = pub / src.name
        if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
            shutil.copy2(src, dst)
        clips.append({"src": f"films/{slug}/{src.name}", "seconds": round(clip_seconds(src), 3)})
    if missing and not allow_missing:
        raise SystemExit(f"Missing clips for shots {missing}. Generate them first "
                         f"(Claude Code: /film-clips {slug}) or render a preview with --allow-missing.")
    cin = cfg.get("cinematic", {})
    music = cin.get("music")
    return {"clips": clips, "clipVolume": cin.get("clip_audio_volume", 0.3),
            "musicSrc": f"music/{music}" if music and (ROOT / "public" / "music" / music).exists() else None,
            "musicVolume": cin.get("music_volume", 0.12), "letterbox": cin.get("letterbox", False)}


def _whisper_words(path, offset: float) -> list[dict] | None:
    """Word timings from the clip's own audio, if faster-whisper is installed (pip install faster-whisper)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    global _WHISPER
    if "_WHISPER" not in globals():
        _WHISPER = WhisperModel("small.en", device="cpu", compute_type="int8")
    segs, _ = _WHISPER.transcribe(str(path), word_timestamps=True, vad_filter=True)
    return [{"text": w.word.strip(), "start": round(offset + w.start, 3), "end": round(offset + w.end, 3)}
            for s in segs for w in (s.words or []) if w.word.strip()]


def _voiced_spans(path, secs: float) -> list[tuple[float, float]]:
    """Rough speech spans from the clip's audio (speech band + silencedetect, adaptive threshold).
    Used to time captions when whisper is not installed."""
    import re
    for db in (-34, -30, -26, -22, -18):
        r = subprocess.run([which("ffmpeg"), "-hide_banner", "-i", str(path), "-af",
                            f"highpass=f=250,lowpass=f=3500,silencedetect=noise={db}dB:d=0.3", "-f", "null", "-"],
                           capture_output=True, text=True)
        starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", r.stderr)]
        ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
        spans, t = [], 0.0
        for a, b in zip(starts, ends + [secs] * (len(starts) - len(ends))):
            if a - t >= 0.35:
                spans.append((t, a))
            t = b
        if secs - t >= 0.35:
            spans.append((t, secs))
        voiced = sum(b - a for a, b in spans)
        if len(spans) >= 2 and 0.25 * secs <= voiced <= 0.85 * secs:
            return spans
    return []


def _spread(words: list[str], spans: list[tuple[float, float]], offset: float) -> list[dict]:
    """Give each word a slot inside the speech spans, proportional to its length."""
    total = sum(b - a for a, b in spans)
    weights = [len(w) + 2 for w in words]
    per = total / sum(weights)
    out, si, pos = [], 0, spans[0][0]
    for w, wt in zip(words, weights):
        need = wt * per
        while si < len(spans) - 1 and pos + need > spans[si][1] + 0.05:
            si += 1
            pos = spans[si][0]
        end = min(pos + need, spans[si][1])
        out.append({"text": w, "start": round(offset + pos, 3), "end": round(offset + max(end, pos + 0.12), 3)})
        pos = end
    return out


def comedy_props(slug: str, script: dict, allow_missing: bool) -> tuple[dict, dict]:
    """Clips play back to back with their own sound. Captions = the script's dialogue, timed with whisper
    when available, else spread evenly over each clip's speaking window."""
    d = video_dir(slug)
    pub = ROOT / "public" / "films" / slug
    pub.mkdir(parents=True, exist_ok=True)
    clips, missing, scenes, words, t = [], [], [], [], 0.0
    for i, shot in enumerate(script["scenes"], 1):
        src = d / "clips" / f"shot_{i:02d}.mp4"
        if src.exists():
            dst = pub / src.name
            if not dst.exists() or dst.stat().st_mtime < src.stat().st_mtime:
                shutil.copy2(src, dst)
            secs = round(clip_seconds(src), 3)
            clips.append({"src": f"films/{slug}/{src.name}", "seconds": secs})
        else:
            missing.append(i)
            secs = float(shot.get("seconds", 10))
            clips.append(None)
        scenes.append({"start": round(t, 3), "duration": secs})
        said = [w for ln in (shot.get("lines") or []) for w in ln["say"].split()]
        timed = _whisper_words(src, t) if src.exists() and said else None
        if timed:
            words += timed
        elif said:
            spans = _voiced_spans(src, secs) if src.exists() else []
            words += _spread(said, spans or [(0.5, secs - 0.7)], t)
        t += secs
    if missing and not allow_missing:
        raise SystemExit(f"Missing clips for shots {missing}. Generate them first "
                         f"(/film-clips {slug} or scripts/fal_video.py {slug}), or preview with --allow-missing.")
    timings = {"scenes": scenes, "words": words, "total": round(t - 0.6, 3)}
    write_json(d / "timings.json", timings)
    return {"clips": clips}, timings


def render(slug: str, formats: list[str] | None = None, allow_missing: bool = False) -> list[str]:
    cfg = load_config()
    d = video_dir(slug)
    script = read_json(d / "script.json")
    fmt_name = script.get("format", cfg["video"].get("format"))
    if fmt_name == "comedy":
        comedy_props(slug, script, allow_missing)  # writes timings.json (no narrator voice)
    story = fmt_name == "stickman"
    film = fmt_name == "cinematic"
    comedy = fmt_name == "comedy"
    props = {
        "script": script,
        "timings": read_json(d / "timings.json"),
        "audioSrc": None if comedy else f"audio/{slug}.mp3",
        "theme": (cfg["video"].get("theme_presets", {}).get(fmt_name) or cfg["video"].get("theme", {})),
        "character": cfg.get("story", {}).get("character", {}),
    }
    if film:
        props["film"] = film_props(slug, script, cfg, allow_missing)
    if comedy:
        props["film"] = comedy_props(slug, script, allow_missing)[0]
    props_path = d / "props.json"
    write_json(props_path, props)

    dest = out_dir(fmt_name)  # out/cinematic, out/stickman, ...
    npx = which("npx.cmd" if IS_WINDOWS else "npx")
    outputs = []
    default_formats = (cfg.get("cinematic", {}).get("formats") if film
                       else ["Reel"] if comedy else None)
    for fmt in formats or default_formats or cfg["video"].get("formats", ["Short"]):
        out = dest / f"{slug}-{fmt.lower()}.mp4"
        comp = (f"Story{fmt}" if story else f"Film{fmt}" if film
                else "ComedyReel" if comedy else fmt)
        run([npx, "remotion", "render", "src/index.ts", comp, str(out),
             f"--props={props_path}", "--codec=h264", "--crf=20"]
            + ([f"--browser-executable={os.environ['REMOTION_BROWSER']}"] if os.environ.get("REMOTION_BROWSER") else []),
            cwd=ROOT)
        print(f"  video -> {out.relative_to(ROOT)}")
        if comedy:
            from comedy import ig_caption
            out.with_suffix(".txt").write_text(ig_caption(script), encoding="utf-8")
        outputs.append(str(out))
    return outputs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--format", action="append")
    ap.add_argument("--allow-missing", action="store_true", help="preview with placeholders for missing clips")
    a = ap.parse_args()
    render(a.slug, a.format, a.allow_missing)
    sys.exit(0)
