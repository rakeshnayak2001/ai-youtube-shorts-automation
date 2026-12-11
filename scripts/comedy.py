"""Comedy Reels format: short, absurd, realistic-looking AI sketches for Instagram Reels.

Each Reel is 2-4 self-contained AI video clips (8-15 s each) in which the characters speak their own lines
(the video model generates the voices, lip sync and sound). No narrator. Captions are the dialogue.

    python scripts/comedy.py prompts <slug>   # (re)write videos/<slug>/shotlist.md + prompts.json
    python scripts/comedy.py status <slug>    # which clips exist / are missing

Clips come from Google Flow (/film-clips <slug>, Gemini Omni Flash) or from fal.ai (scripts/fal_video.py).
"""
import argparse
import json
import sys

from common import load_config, read_json, video_dir, write_json

NO_TEXT = "No on-screen text, no subtitles, no captions, no watermark, no logos."
MIN_SECONDS, MAX_SECONDS = 4, 15


def _cfg(cfg: dict | None = None) -> dict:
    return (cfg or load_config()).get("comedy", {})


def build_comedy_prompt(cfg: dict, topic: str, past_titles: list[str], error: str | None) -> str:
    ch = cfg["channel"]
    com = _cfg(cfg)
    lo, hi = com.get("shots_min", 2), com.get("shots_max", 4)
    secs = int(com.get("clip_seconds", 10))
    rules = "\n".join(f"- {r}" for r in com.get("content_rules", []))
    return f"""You write viral comedy sketches for an Instagram Reels page of realistic AI-generated videos
("AI slop" humour: absurd situations played completely straight, filmed like real footage).

Page: {ch['niche']}
Audience: {ch['audience']}
Language: {ch['language']}
Tone: {ch['style']}
Idea / premise: {topic}

THE SKETCH
- {lo} to {hi} shots, each ONE continuous {secs}-second take that the video model generates WITH sound and
  the characters' voices (lip-synced). There is no narrator: the jokes are in the dialogue and the visuals.
- Shot 1 is the hook: the most absurd image in the first second, and a line that makes people stop scrolling.
- Escalate each shot. The last shot is the punchline / twist. Total length 20-45 seconds.
- Dialogue: max 2 speakers per shot, max 22 words per shot in total (it must fit {secs} seconds at a natural pace).
  Short punchy lines. Write who says what.
- Realistic look: pick ONE believable "camera" for the whole Reel (phone vlog, news broadcast, doorbell cam,
  bodycam, CCTV, nature documentary, cooking show, street interview, podcast, dashcam...).
- Define every recurring character once in "characters" with an exact visual description (species/age, build,
  face, hair, clothes with colours, voice). This text is pasted into every shot so they look and sound the same.
  Max 3 characters. Animals and objects can talk.
- For each shot: "visual" = what happens on screen (one action, one place), "camera" = framing and movement,
  "sound" = ambient sound (no music unless it is part of the joke), "lines" = [{{"who": id, "say": "..."}}],
  "characters" = ids visible.
- "hook_text" = a 3-7 word on-screen hook shown in the first 2 seconds (e.g. "POV: your cat runs the HOA").
- No real, recognisable people or brands. Keep it funny for everyone.
{rules}

Output ONE JSON object exactly like this:
{{
  "title": "short internal title",
  "hook_text": "3-7 word hook",
  "caption": "Instagram caption: 1 punchy line + a question to drive comments",
  "hashtags": ["8-12 lowercase hashtags without #"],
  "style": "photorealistic vertical smartphone video, ... (one line, used unchanged in every shot)",
  "characters": [{{"id": "short_id", "name": "Name", "look": "exact visual + voice description"}}],
  "scenes": [
    {{"type": "shot", "visual": "...", "camera": "...", "sound": "...", "characters": ["short_id"],
      "lines": [{{"who": "short_id", "say": "..."}}], "seconds": {secs}}}
  ]
}}
Do not repeat these existing titles: {json.dumps(past_titles[-30:], ensure_ascii=False)}
Output ONLY the JSON object. No markdown fences, no commentary.""" + (
        f"\n\nYour previous attempt was invalid: {error}\nFix it and output only valid JSON." if error else "")


def validate_comedy(data: dict) -> None:
    for k in ("title", "style", "characters", "scenes"):
        if k not in data:
            raise ValueError(f"missing key '{k}'")
    ids = {c.get("id") for c in data["characters"]}
    if None in ids or len(data["characters"]) > 4:
        raise ValueError("characters need an 'id' each (max 4)")
    for c in data["characters"]:
        if len(c.get("look", "")) < 40:
            raise ValueError(f"character '{c['id']}' needs a detailed 'look' (40+ chars)")
    shots = data["scenes"]
    if not isinstance(shots, list) or not 1 <= len(shots) <= 6:
        raise ValueError("scenes must be a list of 1-6 shots")
    for i, s in enumerate(shots):
        s["type"] = "shot"
        if not s.get("visual"):
            raise ValueError(f"shot {i + 1}: missing 'visual'")
        lines = s.get("lines") or []
        for ln in lines:
            if ln.get("who") not in ids or not ln.get("say"):
                raise ValueError(f"shot {i + 1}: every line needs a known 'who' and a 'say'")
        words = sum(len(ln["say"].split()) for ln in lines)
        secs = s.get("seconds")
        if not isinstance(secs, (int, float)) or not MIN_SECONDS <= secs <= MAX_SECONDS:
            s["seconds"] = secs = int(_cfg().get("clip_seconds", 10))
        if words > secs * 2.6:
            raise ValueError(f"shot {i + 1}: {words} words of dialogue won't fit {secs} s (max ~{int(secs * 2.6)})")
        bad = [c for c in s.get("characters", []) if c not in ids]
        if bad:
            raise ValueError(f"shot {i + 1}: unknown character ids {bad}")


def shot_prompt(script: dict, shot: dict) -> str:
    chars = {c["id"]: c for c in script.get("characters", [])}
    parts = [script.get("style", "").strip().rstrip(".") + "."]
    for cid in shot.get("characters", []):
        c = chars.get(cid)
        if c:
            parts.append(f"{c['name']}: {c['look'].strip().rstrip('.')}.")
    parts.append(shot["visual"].strip().rstrip(".") + ".")
    if shot.get("camera"):
        parts.append(f"Camera: {shot['camera'].strip().rstrip('.')}.")
    lines = shot.get("lines") or []
    if lines:
        said = " Then ".join(f'{chars.get(ln["who"], {}).get("name", ln["who"])} says: "{ln["say"]}"'
                             for ln in lines)
        parts.append(f"Dialogue, spoken clearly with natural comic timing and lip sync. {said}")
    else:
        parts.append("No speech.")
    if shot.get("sound"):
        parts.append(f"Sound: {shot['sound'].strip().rstrip('.')}. No background music.")
    parts.append(NO_TEXT)
    return " ".join(p for p in parts if p.strip(" ."))


def write_prompts(slug: str) -> list[dict]:
    cfg = _cfg()
    d = video_dir(slug)
    script = read_json(d / "script.json")
    aspect = cfg.get("aspect", "9:16")
    rows = []
    lines = [f"# {script['title']}", "", f"Hook: **{script.get('hook_text', '')}**", "",
             f"Aspect ratio: **{aspect}** · {len(script['scenes'])} shots", "", "## Characters", ""]
    for c in script.get("characters", []):
        lines.append(f"- **{c['name']}** (`{c['id']}`): {c['look']}")
    lines += ["", "## Shots", ""]
    for i, s in enumerate(script["scenes"], 1):
        p = shot_prompt(script, s)
        rows.append({"shot": i, "file": f"shot_{i:02d}.mp4", "seconds": s.get("seconds", 10),
                     "aspect": aspect, "prompt": p})
        lines += [f"### Shot {i} ({s.get('seconds', 10)}s): save as `clips/shot_{i:02d}.mp4`", "", "```", p, "```", ""]
    write_json(d / "prompts.json", rows)
    (d / "shotlist.md").write_text("\n".join(lines), encoding="utf-8")
    return rows


def ig_caption(script: dict) -> str:
    tags = " ".join("#" + t.lstrip("#").replace(" ", "") for t in script.get("hashtags", []))
    return f"{script.get('caption', script['title'])}\n\n{tags}\n\n(AI-generated video)\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["prompts", "status"])
    ap.add_argument("slug")
    a = ap.parse_args()
    from film import clip_status
    if a.cmd == "prompts":
        rows = write_prompts(a.slug)
        print(f"wrote videos/{a.slug}/shotlist.md and prompts.json ({len(rows)} shots)")
    have, missing = clip_status(a.slug)
    print(f"clips present: {have or 'none'}")
    print(f"clips missing: {missing or 'none'}")
    sys.exit(0)
