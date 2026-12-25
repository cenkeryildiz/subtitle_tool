"""
Reads subtitles, measures how well they fit the speech, and retimes them.

A line of dialogue makes the sound rise at the moment it starts. So the score
of a shift is the average rise in loudness at the start of every spoken line,
and the right shift is the one where that average peaks. No files are written
and no programs are run here.
"""

import re
from dataclasses import dataclass, field

import numpy as np

import Config_Subtitles as cfg

RATE = 50                   # loudness values per second
WINDOW = 15                 # 0.3 s compared on each side of a line's start
MAX_SHIFT = 120             # seconds searched in each direction
FITS_WITHIN = 0.25          # seconds; subtitles are normally written slightly off the speech
MIN_LINES = 20              # fewer spoken lines than this cannot be judged
FILM, PAL = 24000 / 1001, 25
RATIOS = (1, FILM / PAL, 24 / PAL, PAL / FILM, PAL / 24, FILM / 24, 24 / FILM)

_TIME = r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})"
_CUE = re.compile(rf"^[ \t]*(?:\d+[ \t]*\n[ \t]*)?{_TIME}[ \t]*-->[ \t]*{_TIME}[^\n]*\n?", re.M)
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
    sections: list = field(default_factory=list)    # (start, end, error left in seconds, "ok" / "wrong" / "unclear")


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
    move = lambda ms: max(0, round(ms * match.ratio + match.shift * 1000))
    return [(move(a), move(b), t) for a, b, t in cues if move(b) > move(a)]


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


def measure(cues, loudness):
    """Compare subtitle lines with the loudness of the soundtrack."""
    starts = np.array([a / 1000 for a, _, t in cues if _NOT_SPOKEN.sub("", t)])
    if len(starts) < MIN_LINES or len(loudness) < 4 * WINDOW:
        return Match("too few lines")
    total = np.concatenate([[0], np.cumsum(loudness, dtype=float)])
    rise = np.zeros(len(loudness))
    rise[WINDOW:-WINDOW] = (total[2 * WINDOW:-1] - 2 * total[WINDOW:-WINDOW - 1] + total[:-2 * WINDOW - 1]) / WINDOW

    results = {}
    for ratio in RATIOS:
        scores = _scores(starts * ratio, rise)
        results[ratio] = _peak(scores) + (float(scores.std()),)
    ratio = max(results, key=lambda r: results[r][1])
    if results[1][1] > 0.9 * results[ratio][1]:     # too close to call: assume normal speed
        ratio = 1
    shift, score, runner_up, spread = results[ratio]
    clear = 7 * spread
    if score < 0.12 or score < clear or score < 1.6 * runner_up:
        two_peaks = score >= 0.12 and score >= clear and runner_up >= clear
        return Match("different cut" if two_peaks else "no match", ratio, shift, score)

    sections = []
    fixed = starts * ratio + shift
    for part in np.array_split(fixed, min(8, max(1, len(fixed) // 40))):
        scores = _scores(part, rise)
        error, best, _ = _peak(scores)
        # A weak section (music, noise) proves nothing; a clear peak elsewhere does.
        proof = best > 0.2 and best > 2 * scores[MAX_SHIFT * RATE]
        state = "ok" if abs(error) <= 0.5 else "wrong" if proof else "unclear"
        sections.append((float(part[0]), float(part[-1]), error, state))
    if any(s[3] == "wrong" for s in sections):
        verdict = "different cut"
    elif ratio == 1 and abs(shift) <= FITS_WITHIN:
        verdict = "fits"
        # Nothing will be moved, so the small shift is still part of each section's error.
        sections = [(a, b, error + shift, state) for a, b, error, state in sections]
    else:
        verdict = "fixable"
    return Match(verdict, ratio, shift, score, sections)
