"""
Reads subtitles, measures how well they fit the speech, and retimes them.

A line of dialogue makes the sound rise at the moment it starts. So the score
of a shift is the average rise in loudness at the start of every spoken line,
and the right shift is the one where that average peaks. When scenes were added
or removed, one shift cannot fit the whole film; then the best shift is found
for every line, with a price on each change of shift. No files are written and
no programs are run here.
"""

import re
from bisect import bisect_right
from dataclasses import dataclass, field

import numpy as np

import Config_Subtitles as cfg

RATE = 50                   # loudness values per second
WINDOW = 15                 # 0.3 s compared on each side of a line's start
MAX_SHIFT = 120             # seconds searched in each direction
FITS_WITHIN = 0.25          # seconds; subtitles are normally written slightly off the speech
LONG_STRETCH = 300          # seconds without subtitles before it is worth a look
SPEAKING_MINUTES = 8        # and minutes of it that must sound like speech; breathing and effects can fool a few
MAX_PIECES = 10             # a file that needs more corrections than this is not trusted
RIVAL = 0.4                 # a second shift this close to the best means many lines are still wrong
SAME_MOMENT = 300           # ms; nobody says a line again this soon after starting it
AT_ONCE = 500               # ms; a copy this soon after a line may be the same line shown twice
ENOUGH_COPIES = 5           # the sound cannot settle fewer than this; they are kept
SAID_AGAIN = 0.5            # extra speech behind doubled lines: 0 = said once, 1 = said twice
MIN_LINES = 20              # fewer spoken lines than this cannot be judged
FILM, PAL = 24000 / 1001, 25
RATIOS = (1, FILM / PAL, 24 / PAL, PAL / FILM, PAL / 24, FILM / 24, 24 / FILM)

_TIME = r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})"
_CUE = re.compile(rf"^[ \t]*(?:\d+[ \t]*\n[ \t]*)?{_TIME}[ \t]*-->[ \t]*{_TIME}[^\n]*\n?", re.M)
_NOT_WORDS = re.compile(r"\[[^\]]*\]|\([^)]*\)")
_NOT_SPOKEN = re.compile(r"\[[^\]]*\]|\([^)]*\)|<[^>]*>|\{[^}]*\}|[♪♫#\-\s]")

# Words common in one language and rare in the others.
_WORDS = {
    "eng": "the you and what that is this have it's",
    "tur": "bir ve bu ne için değil mi çok ben",
    "deu": "ich das nicht und ist sie wir ein du",
    "fra": "je vous est les pas une c'est des tu",
    "spa": "el los está pero muy eso usted y qué",
    "ita": "che non il sono è di per questo ho",
}
_WORDS = {code: set(words.split()) for code, words in _WORDS.items()}


@dataclass
class Match:
    verdict: str            # "fits", "fixable", "different cut", "no match", "too few lines"
    ratio: float = 1.0
    shift: float = 0.0      # seconds, applied after the ratio
    score: float = 0.0
    pieces: list = field(default_factory=list)      # different cut: (from this original time, shift), in seconds
    skip: list = field(default_factory=list)        # (first, last) original times of lines whose scene is missing
    sections: list = field(default_factory=list)    # (start, end, error left in seconds, "ok" / "wrong" / "unclear")
    lines: list = field(default_factory=list)       # from check(): the corrected subtitle lines
    doubled: int = 0        # from check(): lines written twice in one entry, where one copy was removed
    merged: int = 0         # from check(): entries merged into an earlier one with the same words
    no_scene: int = 0       # from check(): lines of scenes the movie does not have
    too_early: int = 0      # from check(): lines that would come before the movie starts

    @property
    def repeats(self):
        return self.doubled + self.merged

    @property
    def needs_work(self):
        return self.verdict == "fixable" or self.repeats > 0


def decode(data):
    """Subtitle bytes to text, whatever encoding the file was saved in."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode(cfg.FALLBACK_ENCODING, errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_srt(text):
    """[(start, end, text)] with times in milliseconds, in time order."""
    found = list(_CUE.finditer(text))
    cues = []
    for i, m in enumerate(found):
        end_of_text = found[i + 1].start() if i + 1 < len(found) else len(text)
        h, mi, s, ms, h2, mi2, s2, ms2 = m.groups()
        start = (int(h) * 3600 + int(mi) * 60 + int(s)) * 1000 + int(ms.ljust(3, "0"))
        end = (int(h2) * 3600 + int(mi2) * 60 + int(s2)) * 1000 + int(ms2.ljust(3, "0"))
        body = re.sub(r"\n\s*\n", "\n", text[m.end():end_of_text].strip())
        if body and end > start:
            cues.append((start, end, body))
    return sorted(cues, key=lambda c: c[0])


def _stamp(ms):
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def format_srt(cues):
    return "\n".join(f"{n}\n{_stamp(a)} --> {_stamp(b)}\n{t}\n" for n, (a, b, t) in enumerate(cues, 1))


def retime(cues, match):
    """Corrected lines, in time order."""
    return _place(cues, match)[0]


def _place(cues, match):
    """(corrected lines, how many are of scenes the movie does not have, how many come before it starts).

    Those two kinds are left out only with REMOVE_UNMATCHED_LINES.
    """
    begins = [start for start, _ in match.pieces]
    moved, no_scene, too_early = [], 0, 0
    for a, b, text in cues:
        if any(first <= a / 1000 <= last for first, last in match.skip):
            no_scene += 1
            if cfg.REMOVE_UNMATCHED_LINES:
                continue
        shift = match.pieces[max(0, bisect_right(begins, a / 1000) - 1)][1] if begins else match.shift
        a, b = (max(0, round(ms * match.ratio + shift * 1000)) for ms in (a, b))
        if b == 0:
            too_early += 1
            if cfg.REMOVE_UNMATCHED_LINES:
                continue
            a = too_early - 1       # there is no time before 0: they stay in the file, in order, 1 ms each
        moved.append((a, max(b, a + 1), text))
    return sorted(moved, key=lambda c: c[0]), no_scene, too_early


def _words(text):
    # Lowercase after splitting: "İ" becomes two characters, and the second one would split the word.
    return [word.lower() for word in re.findall(r"\w+", re.sub(r"<[^>]*>|\{[^}]*\}", "", text))]


def _once(text):
    """The text without a second copy of itself, as in "<i>Come in!</i> Come in!". Says nothing about the sound."""
    def single(part):
        for pattern in (r"(?P<start>[^<]*)(?P<styled><(\w+)[^>]*>[^<]+</\3>)(?P<plain>[^<]+)",
                        r"(?P<start>)(?P<plain>[^<]+)(?P<styled><(\w+)[^>]*>[^<]+</\4>)\s*"):
            m = re.fullmatch(pattern, part)
            if m and _words(m["styled"]) and _words(m["styled"]) == _words(m["plain"]):
                return m["start"] + m["styled"]
        return part
    around = re.fullmatch(r"(<(\w+)[^>]*>)(.+)(</\2>\s*)", text, re.S)
    if around and f"</{around[2]}" not in around[3]:         # all of it is inside one tag
        return around[1] + _once(around[3]) + around[4]
    whole = single(text)
    if whole == text:
        whole = "\n".join(single(line) for line in text.split("\n"))
    words = _words(whole)
    half = len(words) // 2
    # The same without formatting. A dash at the start of a line means two speakers.
    if half and words == words[:half] * 2 and not re.search(r"[<{]|^\s*[-–—]", whole, re.M):
        whole = whole[:list(re.finditer(r"\w+", whole))[half].start()].rstrip(" -\n\"'“„«(¡¿")
    return whole


def _syllables(loudness):
    """Running count of the peaks in the sound that stand out from the 20 s around them."""
    smooth = np.convolve(loudness, np.ones(3) / 3, "same")
    peak = np.zeros(len(loudness), bool)
    peak[1:-1] = (smooth[1:-1] > smooth[:-2]) & (smooth[1:-1] >= smooth[2:])
    around = np.pad(loudness, 10 * RATE, "edge")
    low, high = np.percentile(np.lib.stride_tricks.sliding_window_view(around, 20 * RATE)[::RATE], [10, 95], axis=1)
    limit = np.repeat(low + 0.45 * (high - low), RATE)[:len(loudness)]
    return np.concatenate([[0], np.cumsum(peak & (smooth > limit))])


def _without_copies(cues, loudness):
    """(lines, entries with a second copy removed, entries merged): text the sound shows is said once.

    One line cannot settle this, as music and other voices add sound. All doubled
    lines of a track together can: they are compared with its ordinary lines, which
    show how much speech goes with how much text.
    """
    once = [_once(text) for _, _, text in cues]
    kinds = {"styled": [], "plain": [], "next": []}         # each group: (first line, last line)
    n = 0
    while n < len(cues):
        last = n
        while (last + 1 < len(cues) and _words(cues[n][2]) and _words(cues[last + 1][2]) == _words(cues[n][2])
               and cues[last + 1][0] - cues[last][1] <= AT_ONCE):
            last += 1
        if last > n:
            kinds["next"].append((n, last))
        for k in range(n, last + 1):
            if once[k] != cues[k][2]:
                tags = [text.count("<") for text in (once[k], cues[k][2])]
                # A copy that differs in its formatting is one kind of fault, the same words again another.
                same = tags[0] == tags[1] and (not tags[0] or re.match(r"\s*<.*>\s*$", cues[k][2], re.S))
                kinds["plain" if same else "styled"].append((k, k))
        n = last + 1
    if all(len(group) < ENOUGH_COPIES for group in kinds.values()):
        return cues, 0, 0

    count = _syllables(loudness)
    at = lambda ms, more: min(max(0, ms * RATE // 1000 + more), len(loudness))
    heard = lambda a, b: int(count[at(b, 10)] - count[at(a, -5)])
    size = lambda text: len("".join(_words(_NOT_WORDS.sub("", text))))
    doubled = {k for group in kinds.values() for first, last in group for k in range(first, last + 1)}
    usual = [(size(text), heard(a, b)) for k, (a, b, text) in enumerate(cues) if k not in doubled and size(text)]
    if len(usual) < MIN_LINES or np.std([x for x, _ in usual]) < 1:
        return cues, 0, 0
    per_letter, start = np.polyfit(*np.array(usual, float).T, 1)
    if per_letter <= 0:
        return cues, 0, 0

    lines, doubled, merged = list(cues), 0, 0
    for group in kinds.values():
        group = [(first, last, size(once[first])) for first, last in group]
        expected = per_letter * sum(letters for *_, letters in group)
        if len(group) < ENOUGH_COPIES or not expected:
            continue
        extra = sum(heard(cues[first][0], cues[last][1]) - start for first, last, _ in group) / expected - 1
        if extra >= SAID_AGAIN:
            continue
        for first, last, _ in group:
            # The words stay on screen until the last copy would have ended.
            lines[first] = (cues[first][0], cues[last][1], lines[first][2] if last > first else once[first])
            lines[first + 1:last + 1] = [None] * (last - first)
            doubled += last == first
            merged += last - first
    return [line for line in lines if line], doubled, merged


def _join_copies(cues):
    """Join copies of a line that start at the same moment."""
    joined = []
    for a, b, text in cues:
        if joined and a - joined[-1][0] < SAME_MOMENT and _words(text) and _words(text) == _words(joined[-1][2]):
            joined[-1] = (joined[-1][0], max(joined[-1][1], b), joined[-1][2])
        else:
            joined.append((a, b, text))
    return joined


def check(cues, loudness):
    """measure(), with the corrected lines in .lines and what was removed or merged in the counts.

    loudness may be None; then the timing is not checked, and only copies at the same moment are taken out.
    """
    match = Match("not checked") if loudness is None else measure(cues, loudness)
    match.lines = cues
    if match.verdict == "fixable":
        match.lines, match.no_scene, match.too_early = _place(cues, match)
    if cfg.REMOVE_DUPLICATE_LINES:
        before = len(match.lines)
        match.lines = _join_copies(match.lines)
        match.merged = before - len(match.lines)
        if match.verdict in ("fits", "fixable"):
            match.lines, match.doubled, merged = _without_copies(match.lines, loudness)
            match.merged += merged
    return match


def language_of(text):
    """Three-letter code of the language, or None when it is not clear."""
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", re.sub(r"<[^>]*>", "", text).replace("’", "'").lower())
    if len(words) < 50:
        return None
    share = sorted(((sum(w in common for w in words) / len(words), code)
                    for code, common in _WORDS.items()), reverse=True)
    return share[0][1] if share[0][0] > 0.07 and share[0][0] > 1.6 * share[1][0] else None


def _scores(starts, rise):
    """Average rise at the line starts, for every shift from -MAX_SHIFT to +MAX_SHIFT."""
    hits = np.bincount(np.maximum(0, np.round(starts * RATE).astype(int)))
    reach = MAX_SHIFT * RATE
    size = 1 << (len(rise) + len(hits) + reach).bit_length()
    corr = np.fft.irfft(np.fft.rfft(rise, size) * np.conj(np.fft.rfft(hits, size)), size)
    return np.concatenate([corr[-reach:], corr[:reach + 1]]) / len(starts)


def _peak(scores):
    """(shift in seconds, score, best score more than 2 s away from it)"""
    top = int(np.argmax(scores))
    away = np.concatenate([scores[:max(0, top - 2 * RATE)], scores[top + 2 * RATE:]])
    return (top - MAX_SHIFT * RATE) / RATE, float(scores[top]), float(away.max())


def _price(rise):
    """Of a change of shift, or of an unusual speed: about what 15 to 20 well-placed lines earn."""
    return 25 * rise.std()


def _best_path(starts, rise):
    """The best shift for every line when each change of shift has a price: (total, shifts in steps)."""
    reach = MAX_SHIFT * RATE
    at = np.maximum(0, np.round(starts * RATE).astype(int))
    # Smoothed, as lines are not placed to the exact frame; limited, so one bang does not outweigh several lines.
    smooth = np.clip(np.convolve(rise, np.ones(5) / 5, "same"), -1, 1)
    room = np.zeros(max(len(rise), at.max() + 1) + 2 * reach + 1)
    room[reach:reach + len(rise)] = smooth
    price = _price(rise)
    best = np.zeros(2 * reach + 1)
    stay, came_from = np.empty((len(at), len(best)), bool), np.empty(len(at), int)
    for n, i in enumerate(at):
        came_from[n] = top = int(best.argmax())
        changed = best[top] - price
        stay[n] = best >= changed
        best = np.maximum(best, changed) + room[i:i + len(best)]
    path = np.empty(len(at), int)
    where = int(best.argmax())
    for n in range(len(at) - 1, -1, -1):
        path[n] = where
        if not stay[n, where]:
            where = came_from[n]
    return float(best.max()), path - reach


def _drift(starts, rise, ratio, path):
    """A Match for an error that grows steadily, at a speed that is not one of the usual ones."""
    slope = np.polyfit(starts * ratio, path / RATE, 1)[0]
    tries = {r: _scores(starts * r, rise) for r in ratio * (1 + slope + np.linspace(-2e-4, 2e-4, 21))}
    ratio = max(tries, key=lambda r: tries[r].max())
    shift, score, rival = _peak(tries[ratio])
    if score < 0.12 or score < 7 * tries[ratio].std() or rival > RIVAL * score:
        return None
    return Match("fixable", float(ratio), shift, score)


def _repair(starts, rise):
    """A Match with a steady drift or one shift per part of the film, or None unless it is convincing."""
    ratio, (_, path) = max(((r, _best_path(starts * r, rise)) for r in RATIOS),
                           key=lambda x: x[1][0] - (x[0] != 1) * _price(rise))
    parts = [list(lines) for lines in np.split(np.arange(len(path)), np.flatnonzero(np.diff(path)) + 1)]
    joined = [parts[0]]
    for lines in parts[1:]:         # tiny differences, or small ones over a few lines, are just loose timing
        apart = abs(path[lines].mean() - path[joined[-1]].mean()) / RATE
        if apart < 0.2 or (apart < 0.5 and min(len(lines), len(joined[-1])) < 2 * MIN_LINES):
            joined[-1] += lines
        else:
            joined.append(lines)
    drift = _drift(starts, rise, ratio, path) if len(joined) > 1 else None
    if drift:
        now = np.round((starts * ratio + path / RATE) * RATE).astype(int)
        if drift.score > 0.9 * rise[np.clip(now, 0, len(rise) - 1)].mean():      # simpler, and about as good
            _add_sections(drift, starts, rise)
            return drift
    if len(joined) > MAX_PIECES:
        return None
    pieces, skip, sections, before, placed, unproven = [], [], [], None, [], 0
    for lines in joined:
        shift = path[lines].mean() / RATE
        new = starts[lines] * ratio + shift
        found = _scores(new, rise)
        error, score, _ = _peak(found)
        proven = (len(lines) >= MIN_LINES and abs(error) <= 0.3
                  and score >= 0.2 and score >= 5 * rise.std() / len(lines) ** 0.5)
        unproven += 0 if proven else len(lines)
        if unproven > 0.1 * len(starts):        # a short part with little speech is reported, not refused
            return None
        if before is not None and new[0] <= before[1][-1]:
            # The pieces overlap: these lines belong to a scene this movie does not have.
            # Keep the side that agrees with the sound.
            old_side, new_side = before[1] >= new[0], new <= before[1][-1]
            heard = lambda t: rise[np.clip(np.round(t * RATE).astype(int), 0, len(rise) - 1)].mean()
            if heard(before[1][old_side]) < heard(new[new_side]):
                lost = starts[before[0]][old_side]
            else:
                lost = starts[lines][new_side]
            skip.append((float(lost[0]), float(lost[-1])))
        pieces.append((float(starts[lines[0]]), float(shift)))
        sections.append((float(new[0]), float(new[-1]), error if proven else 0.0, "ok" if proven else "unclear"))
        before = lines, new
        placed.append(new)
    _, score, rival = _peak(_scores(np.concatenate(placed), rise))
    if rival > RIVAL * score:
        return None
    return Match("fixable", ratio, pieces[0][1], score, pieces if len(pieces) > 1 else [],
                 skip, sections)


def _add_sections(match, starts, rise):
    """Measure up to eight sections of the film again, after correction."""
    fixed = starts * match.ratio + match.shift
    fixed = fixed[(fixed >= 0) & (fixed < len(rise) / RATE)]        # the file may be shorter than the subtitles
    for part in np.array_split(fixed, min(8, max(1, len(fixed) // 40))):
        scores = _scores(part, rise)
        error, best, _ = _peak(scores)
        # A weak section (music, noise) proves nothing; a clear peak elsewhere does.
        proof = best > 0.2 and best > 2 * scores[MAX_SHIFT * RATE]
        state = "ok" if abs(error) <= 0.5 else "wrong" if proof else "unclear"
        match.sections.append((float(part[0]), float(part[-1]), error, state))
    return len(fixed)


def _spoken(cues):
    """Start times in seconds, without sound descriptions and music."""
    return np.array([a / 1000 for a, _, t in cues if _NOT_SPOKEN.sub("", t)])


def _rise(loudness):
    """How much louder it gets at every moment: the 0.3 s after compared with the 0.3 s before."""
    total = np.concatenate([[0], np.cumsum(loudness, dtype=float)])
    rise = np.zeros(len(loudness))
    rise[WINDOW:-WINDOW] = (total[2 * WINDOW:-1] - 2 * total[WINDOW:-WINDOW - 1] + total[:-2 * WINDOW - 1]) / WINDOW
    return rise


def usual_span(cues):
    """Between the 1st and 99th percentile: one stray line, such as a translator's credit, does not count."""
    return tuple(float(x) for x in np.percentile([a / 1000 for a, _, _ in cues], [1, 99]))


def missing_speech(cues, loudness):
    """[(start, end)] of long stretches that have speech but no subtitles, in seconds.

    Speech makes the sound jump 16 to 33 times a minute in the films this was
    tried on; silent openings, music and credits do so 3 to 7 times.
    """
    if len(cues) < MIN_LINES or len(loudness) < 4 * WINDOW:
        return []
    rise = _rise(loudness)
    jumps = (np.flatnonzero((rise[1:-1] > 0.5) & (rise[1:-1] >= rise[:-2]) & (rise[1:-1] > rise[2:])) + 1) / RATE
    end = len(loudness) / RATE
    first, last = usual_span(cues)
    starts = [a / 1000 for a, _, _ in cues if first <= a / 1000 <= last]
    edges = [0, *starts, end]
    empty = [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= LONG_STRETCH]
    count = lambda a, b: int(((jumps >= a) & (jumps < b)).sum())
    covered = end - sum(b - a for a, b in empty)
    if covered < 60:
        return []
    usual = (len(jumps) - sum(count(a, b) for a, b in empty)) / covered
    # Minute by minute, so that a long silent opening does not hide missing dialogue after it.
    speaking = lambda a, b: sum(count(m, m + 60) > 0.55 * usual * 60 for m in np.arange(a, b - 59, 60))
    return [(a, b) for a, b in empty if speaking(a, b) >= SPEAKING_MINUTES]


def measure(cues, loudness):
    """Compare subtitle lines with the loudness of the soundtrack."""
    starts = _spoken(cues)
    if len(starts) < MIN_LINES or len(loudness) < 4 * WINDOW:
        return Match("too few lines")
    rise = _rise(loudness)

    results = {}
    for ratio in RATIOS:
        scores = _scores(starts * ratio, rise)
        results[ratio] = _peak(scores) + (float(scores.std()),)
    ratio = max(results, key=lambda r: results[r][1])
    if results[1][1] > 0.9 * results[ratio][1]:     # too close to call: assume normal speed
        ratio = 1
    shift, score, runner_up, spread = results[ratio]
    clear = 7 * spread
    if score < 0.12 or score < clear or runner_up > RIVAL * score:
        two_peaks = score >= 0.12 and score >= clear and runner_up >= clear
        return _repair(starts, rise) or Match("different cut" if two_peaks else "no match", ratio, shift, score)

    match = Match("fixable", ratio, shift, score)
    if _add_sections(match, starts, rise) < MIN_LINES:
        return Match("no match", ratio, shift, score)
    wrong = any(s[3] == "wrong" for s in match.sections)
    errors = [s[2] for s in match.sections if s[3] == "ok"]
    if wrong or (errors and max(errors) - min(errors) > 0.3):       # parts of the film disagree
        repaired = _repair(starts, rise)
        if repaired and (wrong or repaired.score > 1.05 * score):
            return repaired
    if wrong:
        match.verdict = "different cut"
    elif ratio == 1 and abs(shift) <= FITS_WITHIN:
        match.verdict = "fits"
        # Nothing will be moved, so the small shift is still part of each section's error.
        match.sections = [(a, b, error + shift, state) for a, b, error, state in match.sections]
    return match
