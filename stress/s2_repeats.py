"""Doubled lines: the sound decides. A line that is really said twice must never be cut."""

import re

import numpy as np

from harness import SYLLABLES, case, settings, speech, timing

KINDS = {"styled": lambda t: f"<i>{t}</i> {t}", "plain": lambda t: f"{t}. {t}.", "two rows": lambda t: f"{t}\n{t}",
         "in a font": lambda t: f"<font size=\"57\"><i>{t}</i> {t}</font>", "all italic": lambda t: f"<i>{t}. {t}.</i>"}


def planted(seed, kind, size, said_twice):
    rng = np.random.default_rng(seed)
    base, _ = speech(seed)
    pick = sorted(rng.choice(np.arange(5, len(base) - 60), size, False).tolist())
    cues, loud = speech(seed, twice=pick if said_twice else ())
    return cues, [(a, b, KINDS[kind](t) if n in pick else t) for n, (a, b, t) in enumerate(cues)], loud


@case("repeats", *[(s, k, n) for s in range(3) for k in KINDS for n in (8, 20)])
def written_twice_said_once(seed, kind, size):
    cues, broken, loud = planted(seed, kind, size, False)
    match = timing.check(broken, loud)
    assert match.repeats == size, match.repeats
    assert [timing._words(t) for *_, t in match.lines] == [timing._words(t) for *_, t in cues]
    assert [c[:2] for c in match.lines] == [c[:2] for c in broken]


@case("repeats", *[(s, k, n) for s in range(6) for k in KINDS for n in (5, 20)])
def said_twice_is_kept(seed, kind, size):
    _, broken, loud = planted(seed, kind, size, True)
    match = timing.check(broken, loud)
    assert match.verdict == "fits" and match.repeats == 0 and match.lines == broken, match.repeats


@case("repeats", *[(s, k) for s in range(4) for k in KINDS])
def a_few_are_always_kept(seed, kind):
    _, broken, loud = planted(seed, kind, 4, False)
    assert timing.check(broken, loud).lines == broken


@case("repeats", (0,), (1,), (2,))
def also_when_the_timing_is_wrong(seed):
    cues, broken, loud = planted(seed, "styled", 20, False)
    match = timing.check([(a + 3000, b + 3000, t) for a, b, t in broken], loud)
    assert match.verdict == "fixable" and match.repeats == 20
    assert max(abs(x[0] - y[0]) for x, y in zip(match.lines, cues)) < 150


@case("repeats", (0,), (1,), (2,), (3,))
def one_line_shown_in_two_parts(seed):
    cues, loud = speech(seed)
    long = [n for n, (a, b, _) in enumerate(cues) if b - a > 1200][:20]
    broken = []
    for n, (a, b, t) in enumerate(cues):
        broken += [(a, (a + b) // 2 - 40, t), ((a + b) // 2 + 40, b, t)] if n in long else [(a, b, t)]
    match = timing.check(broken, loud)
    assert match.lines == cues and match.repeats == len(long), match.repeats


@case("repeats", (0,), (1,), (2,), (3,))
def the_next_line_says_it_again(seed):
    cues, loud = speech(seed)
    out, n = list(cues), 5
    for n in range(5, len(cues) - 1, 9):        # two spoken lines with the same words
        out[n] = (out[n][0], out[n + 1][0] - 80, "kalo mi")
        out[n + 1] = (*out[n + 1][:2], "Kalo mi!")
    match = timing.check(out, loud)
    assert match.repeats == 0 and match.lines == out, match.repeats


@case("repeats")
def same_moment():
    cues, loud = speech(3)
    match = timing.check(sorted(cues + cues[10:12]), loud)
    assert match.lines == cues and match.repeats == 2


@case("repeats")
def without_sound_nothing_is_guessed():
    _, broken, _ = planted(1, "styled", 20, False)
    match = timing.check(broken, None)
    assert match.lines == broken and match.verdict == "not checked"


@case("repeats", *[(n,) for n in range(4)])
def any_text(seed):
    """Taking out a copy never crashes, never loses a word, and has nothing left to do the second time."""
    rng = np.random.default_rng(seed)
    parts = SYLLABLES + ["İ", "Işık", "İİ", "ß", "ﬁ", "नमस्ते", "สวัสดี", "ダドリー", "\u202bלא", "é", "e\u0301", "😀", "...", "-", "–", "'",
                         "\"", "<i>", "</i>", "<b>", "</b>", "<font color=\"#fff\">", "</font>", "{\\an8}", "[x]", "(y)", "♪",
                         "\n", "\n-", "<", ">", "{", "}", "1", "¿", "«", "»"]
    for _ in range(4000):
        text = " ".join(rng.choice(parts, rng.integers(1, 7)))
        for t in (text, f"{text} {text}", f"<i>{text}</i> {text}", f"{text}\n{text}", f"{text} <b>{text}</b>"):
            once = timing._once(t)
            assert set(timing._words(once)) == set(timing._words(t)), (t, once)
            assert len(once) <= len(t) and re.sub(r"\s", "", once) in re.sub(r"\s", "", t) or "\n" in t, (t, once)


@case("repeats", *[(k, u) for k in KINDS for u in (True, False)])
def switched_off_no_text_changes(kind, unmatched):
    """REMOVE_DUPLICATE_LINES = False keeps every copy, whatever the other setting is."""
    _, broken, loud = planted(1, kind, 20, False)
    broken = sorted(broken + broken[30:33])
    for shift in (0, 3000):
        moved = [(a + shift, b + shift, t) for a, b, t in broken]
        settings(REMOVE_DUPLICATE_LINES=False, REMOVE_UNMATCHED_LINES=unmatched)
        off = timing.check(moved, loud)
        assert not off.repeats and [t for *_, t in off.lines] == [t for *_, t in broken]
        settings(REMOVE_DUPLICATE_LINES=True, REMOVE_UNMATCHED_LINES=unmatched)
        on = timing.check(moved, loud)
        assert (on.doubled, on.merged) == (20, 3), (on.doubled, on.merged)
