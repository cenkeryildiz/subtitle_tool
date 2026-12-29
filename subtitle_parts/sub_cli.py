"""
The terminal front end: the menu, every question and every message.
"""

import codecs
import os
import re
import sys
from pathlib import Path

import Config_Subtitles as cfg
from subtitle_parts import sub_media as media
from subtitle_parts import sub_timing as timing

SPEEDS = {timing.FILM / timing.PAL: "made for 23.976 fps, video runs at 25", 24 / timing.PAL: "made for 24 fps, video runs at 25",
          timing.PAL / timing.FILM: "made for 25 fps, video runs at 23.976", timing.PAL / 24: "made for 25 fps, video runs at 24",
          timing.FILM / 24: "made for 23.976 fps, video runs at 24", 24 / timing.FILM: "made for 24 fps, video runs at 23.976"}


# ----------------------------- problems -----------------------------

def _show_problem(error):
    """Print a problem and what to do about it; returns the problem in one line."""
    if isinstance(error, OSError):
        error = media.explain_os(error)
    print(f"\n  Problem: {error}")
    if error.fix:
        print(f"  What to do: {error.fix}")
    return str(error)


def _check_settings():
    """Catch typing mistakes in Config_Subtitles.py before any work starts."""
    where = " in Config_Subtitles.py"
    if cfg.OUTPUT_FORMAT not in ("mkv", "mp4"):
        raise media.MediaError(f"OUTPUT_FORMAT{where} is {cfg.OUTPUT_FORMAT!r}.", 'Set it to "mkv" or "mp4".')
    try:
        codecs.lookup(cfg.FALLBACK_ENCODING)
    except (LookupError, TypeError):
        raise media.MediaError(f"FALLBACK_ENCODING{where} is not a known encoding: {cfg.FALLBACK_ENCODING!r}.",
                               'Use "cp1254" for Turkish or "cp1252" for Western European files.') from None
    for name in ("SHOW_OTHER_LANGUAGES", "REMOVE_DUPLICATE_LINES", "REMOVE_UNMATCHED_LINES"):
        if not isinstance(getattr(cfg, name), bool):
            raise media.MediaError(f"{name}{where} is {getattr(cfg, name)!r}.", "Set it to True or False, without quotes.")
    first = cfg.FIRST_LANGUAGES
    if not isinstance(first, (tuple, list)) or not all(re.fullmatch("[a-z]{3}", str(code)) for code in first):
        raise media.MediaError(f"FIRST_LANGUAGES{where} is {first!r}.",
                               'Use three-letter codes in brackets, such as ("eng", "tur").')
    if not re.fullmatch("[a-z]{3}", str(cfg.FALLBACK_LANGUAGE)):
        raise media.MediaError(f"FALLBACK_LANGUAGE{where} is {cfg.FALLBACK_LANGUAGE!r}.",
                               'Use a three-letter code, such as "eng" or "tur".')


def _wrong_file(path, extensions):
    """Why this path cannot be used, or None when it can."""
    wanted = ", ".join(sorted(extensions))
    kind = path.suffix.lower()
    if not path.exists():
        if not path.parent.exists():
            return f"The folder {path.parent} does not exist."
        return f"There is no file called {path.name} in {path.parent}. Check the name, or drag the file in."
    if path.is_dir():
        return f"{path.name} is a folder, but one file is needed here. Option 3 handles folders."
    if kind in extensions:
        return None
    if kind in (".crdownload", ".part", ".download"):
        return f"{path.name} has not finished downloading. Wait for it to finish."
    if kind in (".sub", ".idx", ".sup"):
        return f"{path.name} holds pictures of text, or a format this tool cannot read. Look for an .srt version."
    if kind in (".zip", ".rar", ".7z", ".gz"):
        return f"{path.name} is compressed. Unpack it and use the file inside."
    if kind in cfg.VIDEO_EXTS | cfg.SUBTITLE_EXTS:
        return f"{path.name} is a {'video' if kind in cfg.VIDEO_EXTS else 'subtitle file'}, but this needs one of: {wanted}."
    return f"{path.name} is not a supported type. This needs one of: {wanted}."


def _wrong_folder(path):
    if not path.exists():
        return f"The folder {path} does not exist. Check the name, and that its disk is connected."
    return None if path.is_dir() else f"{path.name} is a file, but a folder is needed here."


# ----------------------------- questions -----------------------------

def _prompt(msg):
    """input() with a typed cancel command; None means the user cancelled."""
    try:
        val = input(msg)
    except (KeyboardInterrupt, EOFError):
        val = "q"
        print()
    if val.strip().lower() in cfg.CANCEL_WORDS:
        print("Cancelled.")
        return None
    return val.strip()


def clean_path(raw):
    """A typed, pasted or dragged path. Dragging into a Mac terminal writes '\\ ' for a space.

    That is undone only on a Mac: on Windows the backslash separates folders.
    """
    raw = raw.strip()
    if len(raw) > 1 and raw[0] == raw[-1] and raw[0] in "'\"":
        raw = raw[1:-1]
    path = Path(raw).expanduser()
    if not path.exists():
        path = Path(os.path.expandvars(raw)).expanduser()       # %USERPROFILE%, $HOME
    if not media.WINDOWS and not path.exists():
        path = Path(re.sub(r"\\(.)", r"\1", raw)).expanduser()
    return path.absolute()


def _from_settings(name, whats_wrong):
    """The path set in Config_Subtitles.py, or None (not set, or not usable) to ask instead."""
    value = getattr(cfg, name)
    if not value:
        return None
    path = clean_path(str(value))
    wrong = whats_wrong(path)
    if not wrong:
        print(f"{name}: {path}")
        return path
    print(f"Warning: {name} in Config_Subtitles.py is not usable. {wrong}")
    return None


def _ask_file(msg, extensions, setting, optional=False):
    """A path from the settings or the user, None if cancelled, or "" if skipped."""
    if path := _from_settings(setting, lambda p: _wrong_file(p, extensions)):
        return path
    while True:
        raw = _prompt(msg)
        if raw is None or (optional and raw == ""):
            return raw
        wrong = _wrong_file(clean_path(raw), extensions) if raw else "Type or drag in a file, or type q to stop."
        if not wrong:
            return clean_path(raw)
        print(f"Warning: {wrong}")


# ----------------------------- shared steps -----------------------------

def _language_name(code):
    return media.LANGUAGE_NAMES.get(code, code or "Unknown language")


def _title(track, language):
    """The track's title, unless it only repeats the language."""
    return "" if track["title"].lower() == _language_name(language).lower() else track["title"]


def _language(path, cues):
    """From the file name (Movie.en.srt), else the text, else the setting."""
    ending = path.stem.rpartition(".")[2].lower()
    known = media.language_code(ending)
    if known in media.LANGUAGE_NAMES:
        return known
    return timing.language_of("\n".join(t for _, _, t in cues)) or cfg.FALLBACK_LANGUAGE


def _count(number):
    return f"{number} line{'' if number == 1 else 's'}"


def _repeats(match):
    """What was done about repeated lines and why, or ""."""
    return "; ".join(filter(None, (
        match.doubled and f"{_count(match.doubled)} written twice but said once: second copy removed",
        match.merged and f"{_count(match.merged)} shown again but said once: merged with the first")))


def _unmatched_notes(match):
    """What was done with lines that have no place in this movie, and why."""
    out = cfg.REMOVE_UNMATCHED_LINES
    return [note for number, note in (
        (match.no_scene, "of scenes this movie does not have: " + ("left out." if out else "kept, and may overlap other lines.")),
        (match.too_early, "before the movie starts: " + ("left out." if out else "kept in the file at 0:00:00, too short to see.")),
    ) if number for note in [f"Note: {_count(number)} {note}"]]


def describe(match):
    return "; ".join(filter(None, (_describe_timing(match), _repeats(match))))


def _describe_timing(match):
    if match.verdict == "fits":
        return f"fits the speech (within {max(abs(match.shift), 0.05):.2f} s)"
    if match.verdict == "different cut":
        return "belongs to a different cut of this movie, with too many or too short pieces to correct"
    if match.verdict == "no match":
        return "no reliable match with the speech; probably for another movie or episode"
    if match.verdict == "too few lines":
        return f"has fewer than {timing.MIN_LINES} spoken lines, too few to judge the timing"
    return "can be corrected: " + _problem(match)


def _off(shift):
    return f"{abs(shift):.2f} s too {'early' if shift > 0 else 'late'}" if abs(shift) >= 0.05 else "on time"


def _problem(match):
    parts = []
    if match.ratio in SPEEDS:
        parts.append(SPEEDS[match.ratio])
    elif match.ratio != 1:
        parts.append(f"the error grows by {abs(match.ratio - 1) * 3600:.1f} s per hour")
    if match.pieces:
        parts.append(f"the error changes during the film, {len(match.pieces)} different shifts")
    elif abs(match.shift) >= 0.05:
        parts.append(_off(match.shift) + (" at the start" if match.ratio != 1 else ""))
    return ", ".join(parts)


ADVICE = {
    "different cut": "look for subtitles made for this exact release (compare the full file names)",
    "no match": "check the title, season and episode; subtitles more than 2 minutes off are not matched either",
    "too few lines": "use the complete subtitle file, not a 'forced' one with only foreign-language lines",
}


def _clock(seconds):
    return f"{int(seconds) // 3600}:{int(seconds) // 60 % 60:02}:{int(seconds) % 60:02}"


def _fit_length(cues, duration):
    """Lines after the end of the movie, left out only with REMOVE_UNMATCHED_LINES: (lines, notes)."""
    notes, end = [], round(duration * 1000)
    inside = [(a, min(b, end), t) for a, b, t in cues if a < end - 100]
    after = cues[len(inside):]
    done = "left out" if cfg.REMOVE_UNMATCHED_LINES else "kept, which makes the new video longer than its picture"
    if len(after) > 0.1 * len(cues):
        notes.append(f"Warning: {len(after)} of {_count(len(cues))} after the movie ends ({_clock(duration)}): {done}. "
                     "The movie file may be incomplete, or only part 1 of 2.")
    elif after:
        notes.append(f"Note: {_count(len(after))} after the end of the movie: {done}.")
    return inside if cfg.REMOVE_UNMATCHED_LINES else inside + after, notes


def _missing_notes(cues, sound):
    """Warn about long stretches without subtitles, but only where people seem to be speaking."""
    end = len(sound) / timing.RATE
    cues = [c for c in cues if c[0] < end * 1000]
    notes = []
    for start, stop in timing.missing_speech(cues, sound):
        if start == 0:
            where, why = f"before {_clock(stop)}", "The beginning of the subtitle file may be missing."
        elif stop == end:
            where, why = f"after {_clock(start)}", "The file is probably incomplete, or only for part 1."
        else:
            where, why = f"between {_clock(start)} and {_clock(stop)}", "Lines are probably missing there."
        notes.append(f"Warning: (almost) no subtitles {where}, although people seem to be speaking. {why}")
    return notes


def _length_hint(cues, duration):
    """For subtitles that do not match: lengths that differ a lot are a likely reason."""
    last = timing.usual_span(cues)[1]
    if 0.7 * duration < last < 1.1 * duration:
        return ""
    return f"the subtitles run to {_clock(last)} but the movie to {_clock(duration)}, so they are probably not for this file"


def report(info, path, language, cues, match):
    """The full result for one subtitle file: verdict first, then what supports it."""
    title, colour = {"fits": ("FITS", 32), "fixable": ("CAN BE CORRECTED", 33),
                     "different cut": ("DIFFERENT CUT", 31), "no match": ("NO MATCH", 31),
                     "too few lines": ("TOO FEW LINES", 31)}[match.verdict]
    if sys.stdout.isatty() and "NO_COLOR" not in os.environ:
        title = f"\033[1;{colour}m{title}\033[0m"
    placed = timing.retime(cues, match) if match.verdict == "fixable" else cues
    if match.verdict in ("fits", "fixable"):
        placed = _fit_length(placed, info["duration"])[0]
    last = placed[-1][0] / 1000
    print(f"\n  {title}\n")
    print(f"  Video      {info['path'].name} ({_clock(info['duration'])})")
    print(f"  Subtitles  {path.name} ({_language_name(language)}), last line at {_clock(last)}")
    if match.verdict in ADVICE:
        print(f"  Problem    {_describe_timing(match)}")
        if match.verdict != "too few lines" and (hint := _length_hint(cues, info["duration"])):
            print(f"  Lengths    {hint}")
        print(f"  What to do {ADVICE[match.verdict]}")
    else:
        if match.verdict == "fixable":
            print(f"  Problem    {_problem(match)}")
        print(f"  Match      {'strong' if match.score >= 0.3 else 'good enough'} ({match.score:.2f})")
    if match.repeats:
        print(f"  Repeats    {_repeats(match)}")
    if match.pieces:
        print("\n  Shifts found:")
        for (_, shift), (start, end, *_) in zip(match.pieces, match.sections):
            print(f"    {_clock(start)} - {_clock(min(end, info['duration']))}  {_off(shift)}")
    if match.sections:
        print("\n  Timing by section:" if match.verdict == "fits" else "\n  After correction:")
        for start, end, error, state in match.sections:
            mark = {"ok": "✓ ok", "wrong": "✗ off", "unclear": "?  too little clear speech to be sure"}[state]
            print(f"    {_clock(start)} - {_clock(min(end, info['duration']))}  {error:+7.2f} s  {mark}")
    print()


def _sound(info):
    print("  Reading the sound (up to a minute for a long movie)...")
    return media.loudness(info)


def _inside(info):
    """Text tracks inside the video: (srt text by index, language by index, new labels)."""
    texts = media.read_tracks(info, media.text_tracks(info))
    languages, labels = {}, {}
    for t in media.text_tracks(info):
        languages[t["index"]] = t["language"] or timing.language_of(texts[t["index"]])
        if not t["language"] and languages[t["index"]] and cfg.NAME_UNLABELLED_TRACKS:
            labels[t["index"]] = languages[t["index"]]
    return texts, languages, labels


def _check_inside(info, texts, sound):
    """Compare every text track inside the video with the speech: {track index: Match}. sound may be None."""
    if texts:
        print(f"  Checking {len(texts)} subtitle track{'s' if len(texts) > 1 else ''} inside the video...")
    matches = {i: timing.check(timing.parse_srt(text), sound) for i, text in texts.items()}
    for t in info["subtitle"]:      # styled tracks repeat lines on purpose, for outlines and effects
        if t["index"] in matches and t["codec"] in ("ass", "ssa") and matches[t["index"]].verdict != "fixable":
            matches[t["index"]].doubled = matches[t["index"]].merged = 0
    return matches


def _already_fits(languages, matches, wanted):
    return any(languages[i] == wanted and match.verdict == "fits" for i, match in matches.items())


def _status(match):
    """The result for a track inside the video that is kept as it is."""
    if match is None:
        return "picture-based, cannot be checked"
    return {"fits": "fits", "different cut": "for a different cut, cannot be corrected; kept as it is",
            "no match": "does not match the speech; kept as it is",
            "too few lines": "too few lines to check; kept as it is", "not checked": "timing not checked"}[match.verdict]


def _load(path):
    """(path, cues, language) of a separate subtitle file."""
    cues = media.load_cues(path)
    return path, cues, _language(path, cues)


def _prepare(path, cues, language, info, sound, full=True):
    """Measure one subtitle file and show the result: the corrected cues, or None."""
    match = timing.check(cues, sound)
    if full:
        report(info, path, language, cues, match)
    else:
        print(f"  {path.name} ({_language_name(language)}): {describe(match)}")
    if match.verdict not in ("fits", "fixable"):
        return None
    if match.verdict == "fixable":
        if match.pieces:
            print("  Note: a few lines around each change of shift may still be off.")
    cues, notes = _fit_length(match.lines, info["duration"])
    for note in _unmatched_notes(match) + notes + _missing_notes(cues, sound):
        print(f"  {note}")
    return cues or None


def _picked(answer, count):
    """'1,3' or '1-3 5' to positions counted from 0; None when it makes no sense."""
    if answer == "":
        return list(range(count))
    if answer == "0":
        return []
    picked = set()
    for part in re.split(r"[,;\s]+", re.sub(r"\s*-\s*", "-", answer).strip(",; ")):
        ends = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not ends:
            return None
        first, last = int(ends[1]), int(ends[2] or ends[1])
        if not 1 <= first <= last <= count:
            return None
        picked.update(range(first - 1, last))
    return sorted(picked)


def _my_languages(tracks, new, languages):
    """The tracks in the user's languages, and the names of the other languages.

    Tracks of unknown language stay, and so does everything when none is in the user's languages.
    """
    language = lambda t: languages.get(t["index"], t["language"])
    mine = {*cfg.FIRST_LANGUAGES, *(code for _, _, code in new)}        # a file the user gives is wanted too
    if cfg.SHOW_OTHER_LANGUAGES or not (new or any(language(t) in mine for t in tracks)):
        return tracks, []
    others = [t for t in tracks if language(t) and language(t) not in mine]
    return [t for t in tracks if t not in others], sorted({_language_name(language(t)) for t in others})


def _choose(tracks, new, texts, languages, question, before=None):
    """List the subtitles and let the user pick: (new ones, track indexes), or None if cancelled.

    None instead of the track indexes means all of them. new is [(path, cues, language)].
    before remembers the answers in folder mode, so the same subtitles are not
    asked about again for every episode.
    """
    tracks, hidden = _my_languages(tracks, new, languages)
    if hidden:
        print(f"  Left out: {', '.join(hidden)}. To see them, set SHOW_OTHER_LANGUAGES = True in Config_Subtitles.py.")
    everything = [t["index"] for t in tracks] if hidden else None
    if not cfg.ASK_WHICH_SUBTITLES or len(new) + len(tracks) < 2:
        return new, everything

    rows = [(language, "", f"separate file: {path.name}", ("new", n)) for n, (path, _, language) in enumerate(new)]
    for t in tracks:
        language = languages.get(t["index"], t["language"])
        about = _title(t, language)
        if not language and t["index"] in texts:        # no name to show: let the user recognise the text
            cues = timing.parse_srt(texts[t["index"]])
            about = f'"{" ".join(cues[len(cues) // 2][2].split())[:50]}"' if cues else "empty"
        where = "embedded" if t["index"] in texts else "embedded, picture-based"
        rows.append((language, about, where, ("old", t["index"])))
    first = cfg.FIRST_LANGUAGES
    rows.sort(key=lambda r: (r[0] not in first, not r[0], _language_name(r[0]).lower(), r[3][0] == "old", r[1].lower()))

    # The text shown for an unknown language differs in every episode, so it is not part of what is remembered.
    known = [(language, about if language else "", kind) for language, about, _, (kind, _) in rows]
    if before and all(k in before for k in known):
        picked = [n for n, k in enumerate(known) if before[k]]
        print("  Using the ones you chose before: " + (", ".join(_language_name(rows[n][0]) for n in picked) or "none"))
    else:
        show = lambda number, name, where: print(f"  {number:>5} {name:32}  {where}")
        lines = [(f"{n}.", _language_name(language) + (f" ({about})" if about else ""), where, language)
                 for n, (language, about, where, _) in enumerate(rows, 1)]
        lines += [("-", _language_name(code), "not available", code) for code in first if code not in {r[0] for r in rows}]
        print("\n  " + " and ".join(_language_name(code) for code in first) + ":" if first else "")
        for number, name, where, _ in sorted((x for x in lines if x[3] in first), key=lambda x: x[1].split(" (")[0]):
            show(number, name, where)
        others = [x for x in lines if x[3] not in first]
        if others:
            print("\n  Other languages:")
        for number, name, where, _ in others:
            show(number, name, where)
        while True:
            answer = _prompt(f"\n  {question} (for example 1,2 or 1-3; Enter = all, 0 = none): ")
            if answer is None:
                return None
            picked = _picked(answer, len(rows))
            if picked is not None:
                break
            print(f"  Warning: type numbers from 1 to {len(rows)}, separated by commas.")
    if before is not None:
        for n, k in enumerate(known):
            before[k] = n in picked
    if len(picked) == len(rows):
        return new, everything
    ids = [rows[n][3] for n in picked]
    return [new[n] for kind, n in ids if kind == "new"], [n for kind, n in ids if kind == "old"]


def _make(info, output, files=(), before=None, convert=False):
    """Ask what to keep, check only that, correct it and write the new video. Returns the result in words.

    before is given in folder mode. convert writes the video even when nothing needs correcting.
    """
    texts, languages, labels = _inside(info)
    new = [_load(path) for path in files]
    keep_old = cfg.KEEP_EXISTING_SUBTITLES or not (files or convert)
    tracks = info["subtitle"] if keep_old else []
    if output.suffix.lower() == ".mp4":
        pictures = [t for t in tracks if t["codec"] not in media.TEXT_SUBTITLES]
        tracks = [t for t in tracks if t not in pictures]
        if pictures:
            print(f"  Note: {len(pictures)} picture-based subtitle track(s) left out: MP4 cannot hold them.")
    chosen = _choose(tracks, new, texts, languages, "Which ones to keep?", before)
    if chosen is None:
        return "stopped by you"
    new, keep = chosen
    if keep is None and not keep_old:
        keep = []
    kept = [t for t in info["subtitle"] if keep is None or t["index"] in keep]
    # Without the question, a new file is compared with what the video already has.
    compare = new and not cfg.ASK_WHICH_SUBTITLES and (keep_old or before is not None)
    checked = {i: text for i, text in texts.items() if compare or any(t["index"] == i for t in kept)}

    sound = None
    if new or checked:
        try:
            sound = _sound(info)
        except media.MediaError as e:
            if not convert:
                raise
            print(f"  Note: the timing of the subtitles is not checked. {e}")
    ready = []
    for path, cues, language in new:
        cues = _prepare(path, cues, language, info, sound, full=before is None)
        if cues:
            ready.append((cues, language))
        elif before is None:
            return "nothing was written"
    matches = _check_inside(info, checked, sound)
    if compare:
        for cues, language in list(ready):
            if not _already_fits(languages, matches, language):
                continue
            print(f"  Note: the video already has {_language_name(language)} subtitles that fit.")
            if before is None and (_prompt("  Add these too? (y/n): ") or "").lower() in ("y", "yes"):
                continue
            ready.remove((cues, language))
            if before is None:
                return "nothing was written"

    corrected = {}
    for t in kept:
        match = matches.get(t["index"])
        language = languages.get(t["index"], t["language"])
        title = _title(t, language)
        name = _language_name(language) + (f" ({title})" if title else "")
        if not match or not match.needs_work:
            print(f"  {name}: {_status(match)}")
            continue
        corrected[t["index"]], notes = _fit_length(match.lines, info["duration"])
        what = ", ".join(filter(None, (match.verdict == "fixable" and _problem(match),
                                       _repeats(match))))
        print(f"  Correcting {name}: {what}")
        for note in _unmatched_notes(match) + notes:
            print(f"  {note}")
        if match.verdict not in ("fits", "fixable"):
            print(f"  Note: the timing of {name} could not be checked.")
        if t["codec"] in ("ass", "ssa"):
            print("  Note: this track had its own styling, which is lost by correcting it.")
    fewer = keep is not None and len(ready) == len(new)         # the user wants a video with only these
    if not (ready or corrected or convert or fewer):
        return "nothing to add or correct, so nothing was written"
    print("  Writing the new video...")
    path, notes = media.write_video(info, output, ready, keep, labels, corrected)
    for note in notes:
        print(f"  Note: {note}")
    return f"saved as {path}"


def _finish(result):
    print(f"  {result[0].upper()}{result[1:]}" + ("" if result.startswith("saved") or "written" in result
                                                  else ". Nothing was written."))


def _output(video, name):
    """Where a new video goes: OUTPUT_DIR, or beside the original."""
    folder = clean_path(str(cfg.OUTPUT_DIR)) if cfg.OUTPUT_DIR else video.parent
    if not folder.is_dir():
        raise media.MediaError(f"OUTPUT_DIR in Config_Subtitles.py is not usable. {_wrong_folder(folder)}",
                               "Create the folder, correct the path, or set OUTPUT_DIR = None.")
    return folder / name


def _edited_name(video):
    return _output(video, f"edited_{video.stem}.{cfg.OUTPUT_FORMAT}")


# ----------------------------- the four options -----------------------------

def add_subtitles():
    print("\n--- Add subtitles to a video ---")
    video = _ask_file("Video: ", cfg.VIDEO_EXTS, "MOVIE_FILE")
    if video is None:
        return
    subtitle = _ask_file("Subtitle file (press Enter to correct only the ones inside the video): ",
                         cfg.SUBTITLE_EXTS, "SUBTITLE_FILE", optional=True)
    if subtitle is None:
        return
    output = _edited_name(video)
    print(f"\n{video.name}")
    _finish(_make(media.inspect(video), output, [subtitle] if subtitle else []))


def check_timing():
    print("\n--- Check subtitle timing ---")
    video = _ask_file("Video: ", cfg.VIDEO_EXTS, "MOVIE_FILE")
    if video is None:
        return
    subtitle = _ask_file("Subtitle file (press Enter to check the ones inside the video): ",
                         cfg.SUBTITLE_EXTS, "SUBTITLE_FILE", optional=True)
    if subtitle is None:
        return
    print(f"\n{video.name}")
    info = media.inspect(video)
    if subtitle:
        path, cues, language = _load(subtitle)
        _prepare(path, cues, language, info, _sound(info))
        return
    if not info["subtitle"]:
        print("  There are no subtitles inside this video.")
        return
    texts, languages, _ = _inside(info)
    chosen = _choose(info["subtitle"], [], texts, languages, "Which ones to check?")
    if chosen is None:
        return
    tracks = [(n, t) for n, t in enumerate(info["subtitle"], 1) if chosen[1] is None or t["index"] in chosen[1]]
    texts = {t["index"]: texts[t["index"]] for _, t in tracks if t["index"] in texts}
    matches = _check_inside(info, texts, _sound(info)) if texts else {}
    for n, t in tracks:
        match = matches.get(t["index"])
        language = languages.get(t["index"], t["language"])
        title = _title(t, language)
        print(f"  Track {n} ({_language_name(language)}{f', {title}' if title else ''}): "
              + (describe(match) if match else "picture-based, cannot be checked"))


def _files(folder):
    return sorted(f for f in folder.iterdir() if f.is_file() and not f.name.startswith((".", "edited_")))


def do_folder():
    print("\n--- Do a whole folder ---")
    folder = _from_settings("MOVIE_FOLDER", _wrong_folder)
    while not folder:
        raw = _prompt("Folder: ")
        if raw is None:
            return
        wrong = _wrong_folder(clean_path(raw)) if raw else "Type or drag in a folder, or type q to stop."
        if wrong:
            print(f"Warning: {wrong}")
        else:
            folder = clean_path(raw)
    subtitle_folder = _from_settings("SUBTITLE_FOLDER", _wrong_folder)
    if cfg.SUBTITLE_FOLDER and not subtitle_folder:
        return
    files = _files(folder)
    subtitles = [f for f in _files(subtitle_folder or folder) if f.suffix.lower() in cfg.SUBTITLE_EXTS]
    summary, before = [], {}
    for video in (f for f in files if f.suffix.lower() in cfg.VIDEO_EXTS):
        own = [s for s in subtitles if s.stem == video.stem or s.name.startswith(video.stem + ".")]
        if not own:
            summary.append((video.name, f"no subtitle file found; expected a name like {video.stem}.en.srt"))
            continue
        try:
            if _edited_name(video).exists():
                summary.append((video.name, "skipped: already done earlier"))
                continue
            print(f"\n{video.name}")
            result = _make(media.inspect(video), _edited_name(video), own, before)
            summary.append((video.name, result))
            if result == "stopped by you":
                break
        except (media.MediaError, OSError) as e:
            summary.append((video.name, f"skipped: {_show_problem(e)}"))
    print("\nSummary" if summary else f"\nNo videos in {folder}. Looked for: {', '.join(sorted(cfg.VIDEO_EXTS))}.")
    for name, result in summary:
        print(f"  {name}: {result}")


def convert():
    print("\n--- Convert MP4 / MKV ---")
    video = _ask_file("Video: ", cfg.VIDEO_EXTS, "MOVIE_FILE")
    if video is None:
        return
    target = ".mp4" if video.suffix.lower() == ".mkv" else ".mkv"
    print(f"\n{video.name}: converting to {target[1:].upper()}")
    _finish(_make(media.inspect(video), _output(video, video.stem + target), convert=True))


def main():
    """Run a single task, then exit (run Config_Subtitles.py again for another)."""
    # Older Windows consoles cannot show every character (✓, 日本); print a ? instead of stopping.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if media.WINDOWS:
        os.system("")       # switches on colours in the classic Windows console
    print("\n--- Subtitle Tool ---")
    try:
        _check_settings()
    except media.MediaError as e:
        _show_problem(e)
        return
    print("What would you like to do?")
    print("  1. Add subtitles to a video (timing corrected)")
    print("  2. Check subtitle timing")
    print("  3. Do a whole folder")
    print("  4. Convert MP4 to MKV, or MKV to MP4")
    options = {"1": add_subtitles, "2": check_timing, "3": do_folder, "4": convert}
    while (choice := _prompt("Choose an option (1-4, or type 'q' or 'cancel' to exit): ")) is not None:
        if choice in options:
            try:
                options[choice]()
            except (media.MediaError, OSError) as e:
                _show_problem(e)
                print("  Your original files were not changed.")
            except KeyboardInterrupt:
                print("\nCancelled. No unfinished file was left behind.")
            return
        print("Invalid choice. Please choose 1, 2, 3 or 4.")
