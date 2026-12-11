---
description: Make one comedy Instagram Reel end to end (script, AI clips with dialogue, captions, render)
argument-hint: [premise]
---
Make one comedy Reel. Premise: $ARGUMENTS (if empty, use the next blank-status row in ideas_comedy.csv).
Read config.json → `comedy` and `channels.comedy` first.

1. **Script**: `python scripts/generate.py --format comedy --topic "<premise>"`. Note the slug.
2. **Punch it up** (open `videos/<slug>/script.json`): shot 1 must hook in the first second; every shot escalates;
   the last line is the punchline. Max ~2.5 words of dialogue per second of clip. Character `look` texts detailed
   (with the voice) so every shot matches. Follow `comedy.content_rules`. Save, then `python scripts/comedy.py prompts <slug>`.
3. **Clips**: engine `flow` → follow `.claude/commands/film-clips.md` for this slug. Engine `fal` →
   `python scripts/fal_video.py <slug>` (check `--dry-run` cost first).
4. **Render**: `python scripts/render.py <slug>` → `out/comedy/<slug>-reel.mp4` + the Instagram caption in `.txt`.
   (`pip install faster-whisper` makes captions follow the real speech timing; without it they are spread evenly.)
5. Report the file, credits used, and any shot worth redoing. Comedy Reels are never uploaded to YouTube.
