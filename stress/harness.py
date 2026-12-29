"""Shared parts of the stress suite: the list of cases, made-up speech, and a way to drive the menu."""

import builtins
import contextlib
import io
import subprocess
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import Config_Subtitles as cfg
from subtitle_parts import sub_cli as cli, sub_media as media, sub_timing as timing

CASES = []          # (family, name, function, arguments)


def case(family, *variants):
    """Register a function once, or once for every variant (a tuple of arguments)."""
    def add(function):
        for v in variants or [()]:
            CASES.append((family, " ".join([function.__name__, *map(str, v)]), function, v))
        return function
    return add


def settings(**changes):
    """Fixed settings for a test, so that the user's own never matter."""
    values = dict(MOVIE_FILE=None, SUBTITLE_FILE=None, MOVIE_FOLDER=None, SUBTITLE_FOLDER=None, OUTPUT_DIR=None,
                  OUTPUT_FORMAT="mkv", ASK_WHICH_SUBTITLES=True, KEEP_EXISTING_SUBTITLES=True,
                  NAME_UNLABELLED_TRACKS=True, FALLBACK_LANGUAGE="eng", FALLBACK_ENCODING="cp1254",
                  FIRST_LANGUAGES=("eng", "tur"), SHOW_OTHER_LANGUAGES=True, REMOVE_DUPLICATE_LINES=True, REMOVE_UNMATCHED_LINES=False)
    for name, value in (values | changes).items():
        setattr(cfg, name, value)


SYLLABLES = "ka lo mi ren tu sa vel do ni par ste gu li mon ta be".split()


def sentence(rng, shortest=1, longest=9):
    words = ["".join(rng.choice(SYLLABLES, rng.integers(1, 4))) for _ in range(rng.integers(shortest, longest + 1))]
    return " ".join(dict.fromkeys(words))       # no word twice, so that no line is doubled by chance


def speech(seed, seconds=1500, twice=(), noise=0.12, quiet=()):
    """(cues, loudness): people talking, with subtitles that are right.

    twice: numbers of the lines that are really said twice. quiet: (start, end) without anybody speaking.
    """
    rng = np.random.default_rng(seed)
    loud = 1.5 + rng.normal(0, noise, seconds * timing.RATE)
    cues, now = [], 3.0
    while True:
        now += float(rng.exponential(1.6)) + 0.35
        for a, b in quiet:
            now = b if a <= now < b else now
        text = sentence(rng)
        beats = max(1, round(len(text.replace(" ", "")) / 2.5)) * (2 if len(cues) in twice else 1)
        end = now + beats * 0.16
        if end > seconds - 3:
            return cues, loud
        for n in range(beats):
            i = round((now + n * 0.16) * timing.RATE)
            loud[i:i + 5] += 1.6 + rng.normal(0, 0.15)
        cues.append((round(now * 1000), round(end * 1000) + 250, text))
        now = end + 0.25


def right(fixed, cues, within=0.3):
    """Share of the original lines that end up at the right time."""
    want = {}
    for a, _, text in cues:
        want.setdefault(text, []).append(a)
    return np.mean([min(abs(a - w) for w in want[t]) < within * 1000 if t in want else False for a, _, t in fixed])


def menu(*answers):
    """Run the tool with these answers; returns everything it printed. Running out of answers is Ctrl-D."""
    given, screen = iter(answers), io.StringIO()

    def answer(prompt=""):
        print(prompt, end="")
        try:
            return str(next(given))
        except StopIteration:
            raise EOFError from None
    real, builtins.input = builtins.input, answer
    try:
        with contextlib.redirect_stdout(screen):
            cli.main()
    finally:
        builtins.input = real
    return screen.getvalue()


def ffmpeg(*args):
    done = subprocess.run([media._tool("ffmpeg"), "-v", "error", "-y", *map(str, args)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-400:]


def picture(path):
    """A fingerprint of the picture, the same for the same frames in any container."""
    return subprocess.run([media._tool("ffmpeg"), "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "hash", "-"],
                          capture_output=True, check=True).stdout


def tracks(path):
    info = media.inspect(Path(path))
    texts = media.read_tracks(info, media.text_tracks(info))
    return info, {i: timing.parse_srt(t) for i, t in texts.items()}
