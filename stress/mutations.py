"""
Proves that the stress suite notices mistakes: python stress/mutations.py

Each entry breaks one thing in a temporary copy of the tool and runs the cases
that guard it. They must fail. A case that cannot fail proves nothing.
"""

import subprocess
import sys
import tempfile
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMING, MEDIA, CLI = "subtitle_parts/sub_timing.py", "subtitle_parts/sub_media.py", "subtitle_parts/sub_cli.py"

# (what is broken, file, text, replacement, family, cases)
MUTATIONS = [
    ("real repeats are cut", TIMING, "SAID_AGAIN = 0.5", "SAID_AGAIN = 9", "repeats", "said_twice_is_kept"),
    ("false doubles stay", TIMING, "SAID_AGAIN = 0.5", "SAID_AGAIN = -9", "repeats", "written_twice"),
    ("a few doubles are judged", TIMING, "ENOUGH_COPIES = 5", "ENOUGH_COPIES = 1", "repeats", "a_few"),
    ("copies at the same moment stay", TIMING, "SAME_MOMENT = 300", "SAME_MOMENT = -1", "repeats", "same_moment"),
    ("the Turkish capital splits words", TIMING, "[word.lower() for word in re.findall(r\"\\w+\", re.sub(r\"<[^>]*>|\\{[^}]*\\}\", \"\", text))]",
     "re.findall(r\"\\w+\", re.sub(r\"<[^>]*>|\\{[^}]*\\}\", \"\", text).lower())", "repeats", "any_text"),
    ("the shift goes the wrong way", TIMING, "ms * match.ratio + shift * 1000", "ms * match.ratio - shift * 1000", "timing", "speed_and_delay"),
    ("speed is ignored", TIMING, "ms * match.ratio + shift", "ms + shift", "timing", "speed_and_delay"),
    ("weak matches are accepted", TIMING, "score < 0.12 or score < clear or runner_up > RIVAL * score", "False", "timing", "another_film"),
    ("changes of shift are not repaired", TIMING, "MAX_PIECES = 10", "MAX_PIECES = 1", "timing", "shift_changes"),
    ("missing speech is not reported", TIMING, "SPEAKING_MINUTES = 8", "SPEAKING_MINUTES = 99", "timing", "missing_part"),
    ("lines with no length are read", TIMING, "if body and end > start:", "if body:", "reading", "no end"),
    ("byte order marks stay", TIMING, "utf-8-sig", "utf-8", "reading", "byte order"),
    ("gaps in the sound close up", MEDIA, "aresample=async=1:first_pts=0,", "", "files", "gap_in_the_sound"),
    ("files are overwritten", MEDIA, "output = free_name(output)", "pass", "files", "overwritten"),
    ("unfinished files stay", MEDIA, "partial.unlink(missing_ok=True)", "pass", "failures", "interrupted"),
    ("Apple's video tag is missing", MEDIA, "\"hvc1\"]", "\"hev1\"]", "files", "every_format mkv hevc ac3"),
    ("every number is one too high", CLI, "picked.update(range(first - 1, last))", "picked.update(range(first, last + 1))", "choice", "every_number"),
    ("English and Turkish are not first", CLI, "key=lambda r: (r[0] not in first, ", "key=lambda r: (", "choice", "every_number"),
    ("the choice is forgotten", CLI, "before[k] = n in picked", "pass", "choice", "remembered"),
    ("everything is checked, not only the choice", CLI, "if compare or any(t[\"index\"] == i for t in kept)", "if True", "files", "only_the_chosen"),
    ("duplicates are removed when switched off", TIMING, "    if cfg.REMOVE_DUPLICATE_LINES:", "    if True:", "repeats", "switched_off"),
    ("scenes are removed when switched off", TIMING, "no_scene += 1\n            if cfg.REMOVE_UNMATCHED_LINES:", "no_scene += 1\n            if True:", "timing", "unmatched_lines"),
    ("lines before the start are always removed", TIMING, "too_early += 1\n            if cfg.REMOVE_UNMATCHED_LINES:", "too_early += 1\n            if True:", "timing", "unmatched_lines"),
    ("lines after the end are always removed", CLI, "return inside if cfg.REMOVE_UNMATCHED_LINES else inside + after, notes", "return inside, notes", "files", "removal_settings"),
    ("a late subtitle counts as movie length", MEDIA, "    if movie:\n", "    if False:\n", "files", "removal_settings"),
    ("removals are not reported", CLI, "for note in _unmatched_notes(match) + notes:", "for note in []:", "files", "removal_settings"),
    ("wrong settings are not explained", CLI, "    first = cfg.FIRST_LANGUAGES\n    if not", "    first = ()\n    if not", "failures", "settings_with"),
]


def survives(mutation):
    what, file, old, new, family, only = mutation
    with tempfile.TemporaryDirectory(suffix=".noindex") as folder:
        copy = Path(folder, "tool")
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("__pycache__", ".git"))
        text = (copy / file).read_text(encoding="utf-8")
        if text.count(old) != 1:
            return f"{what}: the text to replace occurs {text.count(old)} times"
        (copy / file).write_text(text.replace(old, new), encoding="utf-8")
        done = subprocess.run([sys.executable, copy / "stress" / "run_stress.py", family, "--only", only], capture_output=True, text=True)
        if "FAILED" not in done.stdout:
            return f"{what}: not noticed by {family} / {only}\n{done.stdout[-300:]}{done.stderr[-300:]}"


if __name__ == "__main__":
    with ThreadPoolExecutor(2) as pool:
        missed = [m for m in pool.map(survives, MUTATIONS) if m]
    print("\n".join(missed + [f"{len(MUTATIONS) - len(missed)} of {len(MUTATIONS)} mistakes were noticed"]))
    sys.exit(bool(missed))
