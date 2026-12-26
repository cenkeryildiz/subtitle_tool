"""Real video files, made with ffmpeg: containers, formats, names and every menu option."""

import contextlib
import itertools
import re
import tempfile
from pathlib import Path

import numpy as np

import harness
from harness import case, ffmpeg, media, menu, picture, right, settings, speech, timing, tracks

SECONDS = 240


@contextlib.contextmanager
def folder():
    with tempfile.TemporaryDirectory(suffix=".noindex") as name:
        yield Path(name).resolve()


def video(path, seed=1, codec="h264", audio="aac", inside=(), kind="subrip", seconds=SECONDS):
    """Write a small movie; returns its right subtitles. inside: [(cues, language, title)]."""
    cues, loud = speech(seed, seconds)
    rng = np.random.default_rng(seed)
    with tempfile.TemporaryDirectory(suffix=".noindex") as work:
        work = Path(work)
        wave = rng.normal(0, 1, len(loud) * 160) * np.repeat(10 ** loud, 160)
        (work / "s.raw").write_bytes(wave.clip(-32000, 32000).astype("<i2").tobytes())
        args = ["-f", "lavfi", "-i", f"testsrc=s=96x64:r=5:d={seconds}"]
        if audio:
            args += ["-f", "s16le", "-ar", 8000, "-ac", 1, "-i", work / "s.raw"]
        for n, (lines, *_) in enumerate(inside):
            (work / f"{n}.srt").write_text(timing.format_srt(lines), encoding="utf-8")
            args += ["-i", work / f"{n}.srt"]
        first = 2 if audio else 1
        args += ["-map", "0"] + (["-map", "1"] if audio else [])
        if str(path).endswith(".mov"):          # QuickTime knows German only by its old code
            inside = [(lines, code.replace("deu", "ger"), title) for lines, code, title in inside]
        for n, (_, language, title) in enumerate(inside):
            args += ["-map", first + n, f"-metadata:s:s:{n}", f"language={language}", f"-metadata:s:s:{n}", f"title={title}"]
        args += ["-c:v", {"h264": "libx264", "hevc": "libx265"}[codec], "-preset", "ultrafast", "-c:s", kind]
        if codec == "hevc":
            args += ["-x265-params", "log-level=none"]
        args += {"aac": ["-c:a", "aac"], "flac": ["-c:a", "flac"], "opus": ["-c:a", "libopus", "-ar", 48000], "mp3": ["-c:a", "libmp3lame", "-ar", 48000],
                 "ac3 5.1": ["-c:a", "ac3", "-ar", 48000, "-af", "pan=5.1|FC=c0"], "": []}[audio]
        ffmpeg(*args, path)
    return cues


def moved(cues, seconds):
    return [(a + round(seconds * 1000), b + round(seconds * 1000), t) for a, b, t in cues]


FORMATS = [("mkv", "h264", "aac", "subrip"), ("mkv", "hevc", "ac3 5.1", "ass"), ("mkv", "h264", "opus", "webvtt"),
           ("mkv", "h264", "flac", "subrip"), ("mp4", "h264", "aac", "mov_text"), ("mp4", "hevc", "ac3 5.1", "mov_text"),
           ("mov", "h264", "aac", "mov_text"), ("m4v", "h264", "aac", "mov_text"), ("mkv", "hevc", "mp3", "subrip")]


@case("files", *FORMATS)
def every_format(container, codec, audio, kind):
    with folder() as f:
        movie, srt = f / f"a.{container}", f / "a.en.srt"
        cues, _ = speech(1, SECONDS)
        video(movie, 1, codec, audio, [(cues, "tur", ""), (moved(cues, 2), "fra", ""), (cues, "deu", "")], kind)
        srt.write_text(timing.format_srt(moved(cues, -1.5)), encoding="utf-8")
        before, look = {p: p.read_bytes() for p in (movie, srt)}, picture(movie)

        out = menu(1, movie, srt, "1-3")                                # English file, Turkish, French
        assert "Saved as" in out, out
        info, texts = tracks(f / "edited_a.mkv")
        assert [t["language"] for t in info["subtitle"]] == ["eng", "tur", "fra"], info["subtitle"]
        for lines in texts.values():
            plain = [(a, b, re.sub(r"<[^>]*>|\{[^}]*\}", "", t)) for a, b, t in lines]
            assert len(plain) == len(cues) and right(plain, cues) == 1, out
        assert picture(f / "edited_a.mkv") == look

        out = menu(4, movie, "")                                        # to the other container, all three kept
        other = f / ("a.mp4" if container == "mkv" else "a.mkv")
        info, texts = tracks(other)
        assert [t["language"] for t in info["subtitle"]] == ["tur", "fra", "deu"], out
        assert all(abs(lines[0][0] - cues[0][0]) < 300 for lines in texts.values()), out
        assert picture(other) == look
        if codec == "hevc" and other.suffix == ".mp4":
            assert b"hvc1" in other.read_bytes(), "Apple players refuse this file"
        assert "German" not in menu(2, movie, "", "1,2").split("Reading the sound")[1]
        assert {p: p.read_bytes() for p in before} == before


NAMES = ["it's 100% [x] (1) & ;$HOME.mkv", "İyi 日本 é.mkv", "-dash.mkv", " two  spaces .mkv", "a.b.c.mkv", "%d %s.mkv", "#1!?.mkv",
         "\"quoted\".mkv", "tilde~`tick`.mkv", "back\\slash.mkv", "x" * 200 + ".mkv", "file:odd.mkv"]


@case("files", *[(n,) for n in range(len(NAMES))])
def odd_names(n):
    if media.WINDOWS and set(NAMES[n]) & set('"?\\:'):
        return
    with folder() as f:
        movie = f / NAMES[n]
        cues = video(f / "plain.mkv", 2)
        (f / "plain.mkv").rename(movie)
        srt = movie.with_suffix(".srt")
        srt.write_text(timing.format_srt(moved(cues, 1)), encoding="utf-8")
        out = menu(1, movie, srt)
        assert "Saved as" in out, out
        info, texts = tracks(f / f"edited_{movie.stem}.mkv")
        assert right(next(iter(texts.values())), cues) == 1
        dragged = re.sub(r"([^\w/.\-])", r"\\\1", str(movie))          # what a Mac terminal types for a dragged file
        if not media.WINDOWS:
            assert "Track 1" in menu(2, dragged, "", "") or "no subtitles inside" in menu(2, dragged, "")


@case("files", *itertools.product(("mkv", "mp4"), (0, 1.5, 4)))
def sound_that_starts_late(kind, late):
    with folder() as f:
        cues = video(f / f"b.{kind}", 3)
        ffmpeg("-i", f / f"b.{kind}", "-itsoffset", late, "-i", f / f"b.{kind}", "-map", "0:v", "-map", "1:a", "-c", "copy", f / f"a.{kind}")
        (f / "a.srt").write_text(timing.format_srt(moved(cues, late)), encoding="utf-8")
        out = menu(2, f / f"a.{kind}", f / "a.srt")
        assert "\n  FITS" in out, out[out.index("Reading"):]


@case("files", ("mkv",), ("mp4",))
def gap_in_the_sound(kind):
    """Lost sound packets: the sound after the gap must not move forward."""
    with folder() as f:
        cues = video(f / f"b.{kind}", 3)
        ffmpeg("-i", f / f"b.{kind}", "-c", "copy", "-bsf:a", "noise=drop='between(pts*tb,100,108)'", f / f"a.{kind}")
        (f / "a.srt").write_text(timing.format_srt(cues), encoding="utf-8")
        out = menu(2, f / f"a.{kind}", f / "a.srt")
        assert "\n  FITS" in out, out[out.index("Reading"):]


@case("files", ("mkv",), ("mp4",))
def video_that_starts_late(kind):
    """The clock of the file does not start at zero, as in recordings from television."""
    with folder() as f:
        cues = video(f / "b.mkv", 3, inside=[(speech(3, SECONDS)[0], "tur", "")])
        ffmpeg("-i", f / "b.mkv", "-map", "0", "-c:v", "copy", "-c:a", "copy", "-c:s", "srt" if kind == "mkv" else "mov_text",
               "-output_ts_offset", 7, f / f"a.{kind}")
        out = menu(2, f / f"a.{kind}", "")
        assert "Track 1 (Turkish): fits" in out, out[out.index("Reading"):]


@case("files")
def a_whole_folder():
    with folder() as f:
        (f / "subs").mkdir()
        for n in (1, 2, 3, 4):
            cues = video(f / f"e{n}.mkv", n, inside=[(speech(n, SECONDS)[0], "tur", ""), (speech(n, SECONDS)[0], "fra", "")])
            if n != 4:
                (f / "subs" / f"e{n}.en.srt").write_text(timing.format_srt(moved(cues if n != 3 else speech(9, SECONDS)[0], 2)))
        (f / "notes.txt").write_text("x")
        (f / "e5.mkv").write_bytes(b"broken")
        (f / "subs" / "e5.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nx\n")
        settings(MOVIE_FOLDER=str(f), SUBTITLE_FOLDER=str(f / "subs"))
        out = menu(3, "1,2")
        for name in ("e1", "e2"):
            info, texts = tracks(f / f"edited_{name}.mkv")
            assert [t["language"] for t in info["subtitle"]] == ["eng", "tur"], out
        summary = out[out.index("Summary"):]
        assert "e4.mkv: no subtitle file" in summary and "e5.mkv: skipped" in summary, out
        assert "e3.mkv: nothing to add" in summary and not (f / "edited_e3.mkv").exists(), out
        assert menu(3).count("already done earlier") == 2


@case("files", *itertools.product((True, False), (True, False)))
def settings_combinations(ask, keep):
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        video(f / "a.mkv", 1, inside=[(cues, "eng", ""), (moved(cues, 3), "tur", "")])
        (f / "a.fr.srt").write_text(timing.format_srt(moved(cues, 1)))
        settings(ASK_WHICH_SUBTITLES=ask, KEEP_EXISTING_SUBTITLES=keep, OUTPUT_FORMAT="mp4", OUTPUT_DIR=str(f / "out"))
        assert "not usable" in menu(1, f / "a.mkv", f / "a.fr.srt")
        (f / "out").mkdir()
        out = menu(1, f / "a.mkv", f / "a.fr.srt", "")
        info, texts = tracks(f / "out" / "edited_a.mp4")
        assert sorted(t["language"] for t in info["subtitle"]) == (["eng", "fra", "tur"] if keep else ["fra"]), out
        assert all(right(lines, cues) == 1 for lines in texts.values()), out


@case("files")
def false_doubles_in_a_video():
    """A track with doubled lines inside a video is repaired, and one with real repeats is not."""
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        faulty = [(a, b, f"<i>{t}</i> {t}" if n % 4 == 0 else t) for n, (a, b, t) in enumerate(cues)]
        video(f / "a.mkv", 1, inside=[(cues, "eng", "SDH"), (faulty, "tur", "")])
        out = menu(1, f / "a.mkv", "", "1,2")
        _, texts = tracks(f / "edited_a.mkv")
        assert [[timing._words(t) for *_, t in lines] for lines in texts.values()] == [[timing._words(t) for *_, t in cues]] * 2, out


@case("files")
def nothing_is_overwritten():
    with folder() as f:
        cues = video(f / "a.mkv", 1)
        (f / "a.srt").write_text(timing.format_srt(moved(cues, 1)))
        for _ in range(3):
            menu(1, f / "a.mkv", f / "a.srt")
        assert sorted(p.name for p in f.iterdir()) == ["a.mkv", "a.srt", "edited_a (2).mkv", "edited_a (3).mkv", "edited_a.mkv"]


@case("files")
def only_the_chosen_are_checked():
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        video(f / "a.mkv", 1, inside=[(cues, "eng", ""), (moved(cues, 2), "fra", ""), (moved(cues, 2), "deu", "")])
        out = menu(4, f / "a.mkv", "1,2")
        assert out.index("Which ones") < out.index("Reading the sound") and "Checking 2 subtitle tracks" in out, out
        assert "German" not in out.split("Reading the sound")[1] and "Reading the sound" not in menu(4, f / "a.mkv", "0")


@case("files", *itertools.product((True, False), (True, False), ("mkv", "mp4")))
def removal_settings_in_a_video(duplicates, unmatched, kind):
    """Separate file and embedded track: each setting does only its own part, and says what it did."""
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        faulty = [(a, b, f"<i>{t}</i> {t}" if n % 4 == 0 else t) for n, (a, b, t) in enumerate(cues)]
        doubled = len(faulty[::4])
        lines = moved(faulty, 2) + [((SECONDS + n) * 1000, (SECONDS + n) * 1000 + 800, f"after {n}") for n in (10, 12)]
        video(f / "a.mkv", 1, inside=[(lines, "tur", "")])
        (f / "a.en.srt").write_text(timing.format_srt(lines), encoding="utf-8")
        before = (f / "a.mkv").read_bytes(), (f / "a.en.srt").read_bytes()
        settings(REMOVE_DUPLICATE_LINES=duplicates, REMOVE_UNMATCHED_LINES=unmatched, OUTPUT_FORMAT=kind)
        out = menu(1, f / "a.mkv", f / "a.en.srt", "")
        _, texts = tracks(f / f"edited_a.{kind}")
        want = [timing._words(t) for *_, t in (cues if duplicates else faulty)] + ([] if unmatched else [["after", "10"], ["after", "12"]])
        assert len(texts) == 2 and all([timing._words(t) for *_, t in got] == want for got in texts.values()), out
        assert out.count(f"{doubled} lines written twice but said once: second copy removed") == 2 * duplicates, out
        assert out.count("2 lines after the end of the movie: " + ("left out" if unmatched else "kept")) == 2, out
        assert ((f / "a.mkv").read_bytes(), (f / "a.en.srt").read_bytes()) == before
