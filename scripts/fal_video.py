"""Generate missing clips through fal.ai: one API key for many video models (Veo 3.1, Gemini Omni Flash,
Kling, Seedance, Sora 2, Grok Imagine...). Fully automatic, paid per second of video.

Setup: create a key at https://fal.ai/dashboard/keys, add credit, then put it in secrets/fal_key.txt
(or set FAL_KEY). Pick the model in config.json -> comedy.fal_model (extra inputs: comedy.fal_params).

    python scripts/fal_video.py <slug>              # all missing shots
    python scripts/fal_video.py <slug> --shots 2,3
    python scripts/fal_video.py <slug> --dry-run    # prompts + cost estimate only

Exit code 3 = out of credit (run.py treats it like Flow running out).
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

from common import SECRETS, load_config, read_json, video_dir
from film import clip_status, write_prompts

# USD per second (720p, with audio), Dec 2026 list prices; only used for the estimate.
PRICES = {
    "fal-ai/veo3.1/lite": 0.05,
    "fal-ai/veo3.1/fast": 0.15,
    "fal-ai/veo3.1": 0.40,
    "google/gemini-omni-flash": 0.125,
    "xai/grok-imagine-video/text-to-video": 0.07,
}
# models that take duration as "8s" and only allow these lengths
VEO_SECONDS = (4, 6, 8)
QUOTA_WORDS = ("balance", "credit", "insufficient", "payment", "exhausted", "locked")


class CreditsExhausted(RuntimeError):
    pass


def api_key() -> str:
    key = os.environ.get("FAL_KEY")
    f = SECRETS / "fal_key.txt"
    if not key and f.exists():
        key = f.read_text(encoding="utf-8").strip()
    if not key:
        raise SystemExit("No fal.ai key. Put it in secrets/fal_key.txt or set FAL_KEY.")
    return key


def _req(url: str, key: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, method="POST" if body is not None else "GET",
                               headers={"Authorization": f"Key {key}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:500]
        if e.code in (402, 403) or any(w in msg.lower() for w in QUOTA_WORDS):
            raise CreditsExhausted(f"HTTP {e.code}: {msg}") from e
        raise RuntimeError(f"HTTP {e.code}: {msg}") from e


def model_args(model: str, prompt: str, seconds: float, aspect: str, extra: dict) -> dict:
    args = {"prompt": prompt, "aspect_ratio": aspect}
    if "veo3" in model:
        s = min(VEO_SECONDS, key=lambda v: abs(v - seconds))
        args.update(duration=f"{s}s", generate_audio=True)
    else:
        args["duration"] = int(round(min(max(seconds, 3), 10 if "omni" in model else 15)))
    args.update(extra or {})
    return args


def generate_clip(key: str, model: str, args: dict, dst) -> None:
    sub = _req(f"https://queue.fal.run/{model}", key, args)
    status_url, result_url = sub["status_url"], sub["response_url"]
    t0 = time.time()
    while True:
        st = _req(status_url, key)
        if st.get("status") == "COMPLETED":
            break
        if st.get("status") in ("FAILED", "ERROR") or time.time() - t0 > 900:
            raise RuntimeError(f"generation failed or timed out: {st}")
        time.sleep(6)
    res = _req(result_url, key)
    url = (res.get("video") or {}).get("url")
    if not url:
        raise RuntimeError(f"no video in result: {str(res)[:300]}")
    dst.parent.mkdir(exist_ok=True)
    urllib.request.urlretrieve(url, dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--shots", help="comma list, default: all missing")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    cfg = load_config()
    d = video_dir(a.slug)
    script = read_json(d / "script.json")
    sect = cfg.get(script.get("format", "comedy"), {}) or cfg.get("comedy", {})
    model = sect.get("fal_model", "fal-ai/veo3.1/lite")
    rows = write_prompts(a.slug)
    _, missing = clip_status(a.slug)
    todo = [int(x) for x in a.shots.split(",")] if a.shots else missing
    secs = sum(rows[i - 1]["seconds"] for i in todo)
    print(f"  {model}: {len(todo)} shots, ~{secs}s of video, est. ${secs * PRICES.get(model, 0.15):.2f}")
    if a.dry_run or not todo:
        return
    key = api_key()
    for i in todo:
        row = rows[i - 1]
        args = model_args(model, row["prompt"], row["seconds"], row["aspect"], sect.get("fal_params", {}))
        dst = d / "clips" / f"shot_{i:02d}.mp4"
        for attempt in range(2):
            try:
                print(f"  shot {i:02d}: generating...")
                generate_clip(key, model, args, dst)
                print(f"  shot {i:02d}: saved")
                break
            except CreditsExhausted:
                raise
            except Exception as e:  # noqa: BLE001
                print(f"  shot {i:02d}: attempt {attempt + 1} failed: {e}")
                if attempt == 1:
                    raise


if __name__ == "__main__":
    try:
        main()
    except CreditsExhausted as e:
        print(f"  fal.ai credit exhausted: {e}")
        sys.exit(3)
    sys.exit(0)
