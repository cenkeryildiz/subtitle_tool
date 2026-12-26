"""Timing: known errors must be found, right subtitles left alone, wrong ones refused, odd input survived."""

import numpy as np

from harness import case, right, settings, speech, timing

SEEDS = [(n,) for n in range(12)]


@case("timing", *SEEDS)
def right_subtitles_are_left_alone(seed):
    cues, loud = speech(seed)
    rng = np.random.default_rng(seed)
    loose = [(a + d, b + d, t) for a, b, t in cues for d in [int(rng.normal(0, 70))]]
    match = timing.check(loose, loud)
    assert match.verdict == "fits" and match.lines == loose and not match.repeats, match


@case("timing", *[(s, r) for s in range(2) for r in range(len(timing.RATIOS))])
def speed_and_delay(seed, ratio):
    cues, loud = speech(seed)
    ratio, shift = timing.RATIOS[ratio], float(np.random.default_rng(seed + ratio).uniform(-100, 100))
    broken = [(round((a / 1000 - shift) / ratio * 1000), round((b / 1000 - shift) / ratio * 1000), t) for a, b, t in cues]
    broken = [c for c in broken if c[0] >= 0]
    match = timing.check(broken, loud)
    assert match.verdict == "fixable" and right(match.lines, cues) > 0.98, (shift, match.verdict, right(match.lines, cues))


@case("timing", *SEEDS)
def shift_changes_during_the_film(seed):
    cues, loud = speech(seed)
    rng = np.random.default_rng(100 + seed)
    cuts, shifts = sorted(rng.uniform(300, 1200, 2)), rng.choice([-5, -2, -1, -0.6, 0, 0.6, 1, 2, 5], 3, False)
    if cuts[1] - cuts[0] < 200:
        cuts[1] = cuts[0] + 200
    broken = [(a + d, b + d, t) for a, b, t in cues for d in [int(1000 * shifts[np.searchsorted(cuts, a / 1000)])] if a + d >= 0]
    match = timing.check(broken, loud)
    assert match.verdict == "fixable" and right(match.lines, cues) > 0.93, (cuts, shifts, right(match.lines, cues))


@case("timing", *[(s, d) for s in range(3) for d in (-0.004, -0.001, 0.0015, 0.005)])
def error_grows(seed, drift):
    cues, loud = speech(seed)
    broken = [(round(a * (1 + drift)), round(b * (1 + drift)), t) for a, b, t in cues]
    match = timing.check(broken, loud)
    assert match.verdict in ("fits", "fixable") and right(match.lines, cues) > 0.95, (match.verdict, right(match.lines, cues))


@case("timing", *SEEDS)
def another_film_is_refused(seed):
    match = timing.check(speech(seed + 500)[0], speech(seed)[1])
    assert match.verdict in ("no match", "different cut"), match


@case("timing", *[(s,) for s in range(6)])
def scene_missing_from_subtitles(seed):
    cues, loud = speech(seed)
    gone = 600_000, 640_000
    broken = [(a - 40_000 * (a >= gone[1]), b - 40_000 * (a >= gone[1]), t) for a, b, t in cues if not gone[0] <= a < gone[1]]
    match = timing.check(broken, loud)
    assert match.verdict == "fixable" and right(match.lines, cues) > 0.93, right(match.lines, cues)


@case("timing", *[(s, share) for s in range(4) for share in (0.3, 0.5)])
def only_part_of_the_film(seed, share):
    cues, loud = speech(seed)
    late = [(a + 4000, b + 4000, t) for a, b, t in cues]
    for lines, sound in ((late, loud[:int(len(loud) * share)]), (late[:int(len(late) * share)], loud)):
        match = timing.check(lines, sound)
        assert match.verdict == "fixable" and abs(match.shift + 4) < 0.15, (match.verdict, match.shift)


@case("timing", (0,), (1,), (2,), (3,))
def loud_background(seed):
    cues, loud = speech(seed, noise=0.7)
    match = timing.check([(a + 2500, b + 2500, t) for a, b, t in cues], loud)
    assert match.verdict == "fixable" and right(match.lines, cues) > 0.98, match.verdict


@case("timing", (130,), (-150,), (600,))
def too_far_off_is_never_guessed(shift):
    cues, loud = speech(5)
    match = timing.check([(a + shift * 1000, b + shift * 1000, t) for a, b, t in cues if a + shift * 1000 >= 0], loud)
    assert match.verdict in ("no match", "different cut"), match


@case("timing")
def odd_input_is_survived():
    cues, loud = speech(1, 200)
    for sound in (np.zeros(0), np.zeros(1), np.zeros(59), np.zeros(10_000), np.full(10_000, 3.0), loud[:100], loud[:3000],
                  loud.astype("f4")):
        for lines in ([], cues[:1], cues[:19], cues, [cues[0]] * 50, [(0, 1, "a")] * 30,
                      [(a + 10**8, b + 10**8, t) for a, b, t in cues], [(a, a + 1, "[door]") for a, _, _ in cues]):
            match = timing.check(lines, sound)
            assert all(b > a >= 0 for a, b, _ in match.lines)
            timing.missing_speech(lines, sound)


@case("timing", (0,), (1,), (2,), (3,))
def missing_part_is_noticed(seed):
    cues, loud = speech(seed, 2400)
    assert timing.missing_speech(cues, loud) == []
    cut = [c for c in cues if not 700_000 < c[0] < 1_500_000]
    found = timing.missing_speech(cut, loud)
    assert len(found) == 1 and abs(found[0][0] - 700) < 20, found
    silent, sound = speech(seed, 2400, quiet=[(700, 1500)])
    assert timing.missing_speech(silent, sound) == []


@case("timing", *[(s, d) for s in range(4) for d in (True, False)])
def unmatched_lines_follow_the_setting(seed, duplicates):
    """A scene the movie lacks, and lines before its start: all kept, or only those left out."""
    cues, loud = speech(seed)
    scene = [(t, t + 1500, f"gone {t}") for t in range(700_000, 750_000, 2500)]
    early = [(t, t + 900, f"early {t}") for t in range(1000, 13_000, 2000)]
    broken = early + [(a + 20_000 + 50_000 * (a >= 680_000), b + 20_000 + 50_000 * (a >= 680_000), t) for a, b, t in cues] + scene
    broken = sorted(broken)
    settings(REMOVE_DUPLICATE_LINES=duplicates, REMOVE_UNMATCHED_LINES=False)
    match = timing.check(broken, loud)
    assert match.verdict == "fixable" and match.no_scene and match.too_early == len(early), match
    assert sorted(t for *_, t in match.lines) == sorted(t for *_, t in broken)
    assert match.lines == sorted(match.lines, key=lambda c: c[0]) and all(0 <= a < b for a, b, _ in match.lines)
    settings(REMOVE_DUPLICATE_LINES=duplicates, REMOVE_UNMATCHED_LINES=True)
    less = timing.check(broken, loud)
    assert len(less.lines) == len(broken) - less.no_scene - less.too_early
    left = {t for *_, t in less.lines}
    assert not left & {t for *_, t in early}
    lost = [t for *_, t in cues if t not in left]
    assert len(lost) <= 12, lost         # around the cut a few real lines can be lost; that is why it is off by default
