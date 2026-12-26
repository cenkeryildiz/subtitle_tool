"""Real films: their own subtitles are broken on purpose and must come back. The films are only read."""

import os
from pathlib import Path

import numpy as np

from harness import case, media, right, timing

FOLDER = Path(os.environ.get("STRESS_FILMS", "."))
FILMS = sorted(p.name for p in FOLDER.glob("*.mkv") if not p.name.startswith("edited_"))


@case("films", *[(name,) for name in FILMS])
def every_track(name):
    info = media.inspect(FOLDER / name)
    texts = media.read_tracks(info, media.text_tracks(info))
    loud = media.loudness(info)
    rng = np.random.default_rng(0)
    problems, checked = [], 0
    for number, text in enumerate(texts.values(), 1):
        cues = timing.parse_srt(text)
        own = timing.check(cues, loud)
        if own.verdict != "fits":
            continue
        # A doubled line may only be cut where many lines are doubled in the same way.
        if own.repeats and own.repeats < timing.ENOUGH_COPIES:
            problems.append((number, "cut only", own.repeats))
        if number > 6 and number % 6:       # every sixth of the many languages is enough for the slow part
            continue
        checked += 1
        third = len(cues) // 3
        steps = [(a + d, b + d, t) for n, (a, b, t) in enumerate(cues) for d in [500 if n < third else 0 if n < 2 * third else -1000]]
        shift = float(rng.uniform(-60, 60))
        for what, broken in (("delay", [(a + round(shift * 1000), b + round(shift * 1000), t) for a, b, t in cues]),
                             ("speed", [(round(a * 25 / timing.FILM), round(b * 25 / timing.FILM), t) for a, b, t in cues]),
                             ("steps", steps)):
            broken = [c for c in broken if c[0] >= 0]
            match = timing.check(broken, loud)
            share = right(match.lines, cues, 0.35) if match.lines else 0
            if match.verdict != "fixable" or share < 0.93:
                problems.append((number, what, match.verdict, round(float(share), 2)))
    assert checked and not problems, problems
