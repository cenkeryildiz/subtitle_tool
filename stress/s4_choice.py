"""The list of subtitles: every number must lead to the subtitle it stands for."""

import re
from pathlib import Path

import numpy as np

import harness
from harness import case, cfg, cli, media, settings, timing

CODES = ["eng", "eng", "tur", "fra", "deu", "spa", "zho", "", "", "xyz", "por", "por"]


def ask(answer, *args):
    """_choose() with one answer: (what it returned, what it printed)."""
    import contextlib, io, builtins
    screen, real = io.StringIO(), builtins.input
    given = iter([answer] if isinstance(answer, str) else answer)
    builtins.input = lambda prompt="": print(prompt) or next(given)
    try:
        with contextlib.redirect_stdout(screen):
            return cli._choose(*args), screen.getvalue()
    finally:
        builtins.input = real


def random_video(rng):
    found, texts = [], {}
    for n in range(int(rng.integers(0, 45))):
        picture = rng.random() < 0.15
        found.append({"index": n + 2, "codec": "hdmv_pgs_subtitle" if picture else "subrip", "language": str(rng.choice(CODES)),
                      "title": str(rng.choice(["", "SDH", "Forced", "English", "a (b) 1."])), "flags": set()})
        if not picture:
            texts[n + 2] = timing.format_srt([(0, 900, f"text of {n + 2}")]) if rng.random() < 0.9 else ""
    new = [(Path(f"new{n}.srt"), [], str(rng.choice(["eng", "tur", "fra"]))) for n in range(int(rng.integers(0, 3)))]
    return found, new, texts, {t["index"]: t["language"] for t in found if t["index"] in texts}


@case("choice", *[(n,) for n in range(6)])
def every_number_is_right(seed):
    rng = np.random.default_rng(seed)
    for _ in range(60):
        found, new, texts, languages = random_video(rng)
        total = len(found) + len(new)
        if total < 2:
            assert ask([], found, new, texts, languages, "Keep?")[0] == (new, None)
            continue
        picks = sorted(rng.choice(np.arange(1, total + 1), int(rng.integers(1, total + 1)), False).tolist())
        (kept_new, kept), out = ask(",".join(map(str, picks)), found, new, texts, languages, "Keep?")
        rows = re.findall(r"^\s+(\d+)\. (.+?)\s{2,}(separate file: .+|embedded.*)$", out, re.M)
        assert [int(r[0]) for r in rows] == list(range(1, total + 1)), out
        first = [r for r in rows if r[1].startswith(("English", "Turkish"))]
        assert first == rows[:len(first)], out                      # English and Turkish have the first numbers
        assert all((f"{name} " in out.split("Other languages:")[0]) for name in ("English", "Turkish")), out
        if len(picks) == total:
            assert (kept_new, kept) == (new, None)
            continue
        assert len(kept_new) + len(kept) == len(picks)
        want_files = sorted(r[2][15:] for n, r in enumerate(rows, 1) if n in picks and r[2].startswith("separate"))
        assert sorted(p.name for p, *_ in kept_new) == want_files
        name = lambda t: cli._language_name(languages.get(t["index"], t["language"]))
        want = sorted(re.split(r" \(", r[1])[0] for n, r in enumerate(rows, 1) if n in picks and r[2].startswith("embedded"))
        assert sorted(name(t) for t in found if t["index"] in kept) == want


@case("choice")
def answers():
    for count in (1, 2, 9, 42):
        for answer, want in (("", list(range(count))), ("0", []), ("1", [0]), (f"1-{count}", list(range(count))), (" 1 ", [0]),
                             ("1,1,1", [0]), (f"{count};1", sorted({0, count - 1})), ("1 - 1", [0]), ("1,", [0])):
            assert cli._picked(answer, count) == want, (answer, count)
        for bad in (str(count + 1), "0,1", "-1", "x", "1-", "2-1", "1.5", "¹", "٣٣٣", "1--1", ",", "1,,1x", "0-1", "99999999999999999999"):
            assert cli._picked(bad, count) is None, (bad, count)


@case("choice")
def a_wrong_answer_is_asked_again():
    found = [{"index": n, "codec": "subrip", "language": c, "title": "", "flags": set()} for n, c in enumerate(("eng", "fra", "tur"))]
    texts = {n: "" for n in range(3)}
    result, out = ask(["7", "abc", "2"], found, [], texts, {n: t["language"] for n, t in enumerate(found)}, "Keep?")
    assert result == ([], [2]) and out.count("Warning") == 2
    assert ask("q", found, [], texts, {}, "Keep?")[0] is None


@case("choice", *[(n,) for n in range(3)])
def remembered_between_episodes(seed):
    """The same languages are kept in the next episode, whatever their order; something new is asked about."""
    rng = np.random.default_rng(seed)
    make = lambda codes: [{"index": n + 1, "codec": "subrip", "language": c, "title": "", "flags": set()} for n, c in enumerate(codes)]
    for _ in range(50):
        codes = [str(c) for c in rng.permutation(["eng", "tur", "fra", "deu", "spa"])]
        first, before = make(codes), {}
        texts = {n: "" for n in range(1, 9)}
        (_, kept), _ = ask("1,2", first, [], texts, {}, "Keep?", before)
        assert {codes[i - 1] for i in kept} == {"eng", "tur"}
        second = make([str(c) for c in rng.permutation(codes)])
        (_, kept), out = ask([], second, [], texts, {}, "Keep?", before)
        assert {second[i - 1]["language"] for i in kept} == {"eng", "tur"} and "chose before" in out
        (_, kept), out = ask("3", make(codes + ["por"]), [], texts, {}, "Keep?", before)
        assert "chose before" not in out and len(kept) == 1


@case("choice", ((),), (("eng",),), (("jpn", "tur", "eng"),))
def other_first_languages(first):
    settings(FIRST_LANGUAGES=first)
    found = [{"index": n, "codec": "subrip", "language": c, "title": "", "flags": set()} for n, c in enumerate(("deu", "eng", "fra"))]
    result, out = ask("1", found, [], {n: "" for n in range(3)}, {}, "Keep?")
    assert result == ([], [1]), out         # English is also first in the alphabet
