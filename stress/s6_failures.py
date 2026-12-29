"""Things that go wrong: always a clear message, never a half-written file, never a changed original."""

import os

import numpy as np

import harness
from harness import case, cli, media, menu, settings, speech, timing
from s5_files import SECONDS, folder, moved, video


def unchanged(f, before, out):
    now = {p: p.read_bytes() for p in f.rglob("*") if p.is_file()}
    assert {p: now.get(p) for p in before} == before, "an original changed\n" + out
    return sorted(p.name for p in now if p not in before)


@case("failures", *[(n,) for n in range(4)])
def cut_or_damaged_videos(seed):
    """An unfinished or damaged download: a message or a playable result, no crash."""
    rng = np.random.default_rng(seed)
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        kind = ("mkv", "mp4")[seed % 2]
        video(f / f"good.{kind}", 1, inside=[(cues, "eng", ""), (moved(cues, 1), "tur", "")], kind="subrip" if kind == "mkv" else "mov_text")
        good = (f / f"good.{kind}").read_bytes()
        for n in range(5):
            data = bytearray(good)
            if n < 3:
                del data[int(len(data) * rng.uniform(0.001, 0.98)):]
            else:
                for at in rng.integers(0, len(data), 40):
                    data[at] = int(rng.integers(0, 256))
            bad = f / f"bad{n}.{kind}"
            bad.write_bytes(data)
            before = {p: p.read_bytes() for p in f.iterdir()}
            out = menu(1, bad, "", "")
            made = unchanged(f, before, out)
            assert "What to do" in out or "Saved as" in out or "othing" in out or "no subtitles" in out, out
            for name in made:
                assert name == f"edited_bad{n}.mkv" and media.inspect(f / name)["video"], (made, out)


@case("failures")
def stopping_at_every_question():
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        video(f / "a.mkv", 1, inside=[(cues, "eng", ""), (cues, "tur", "")])
        (f / "a.fr.srt").write_text(timing.format_srt(moved(cues, 1)))
        before = {p: p.read_bytes() for p in f.iterdir()}
        full = {1: [f / "a.mkv", f / "a.fr.srt"], 2: [f / "a.mkv", ""], 3: [f], 4: [f / "a.mkv"]}
        for option, answers in full.items():
            for upto in range(len(answers) + 1):
                for stop in ([], ["q"], ["cancel"]):
                    out = menu(option, *answers[:upto], *stop)
                    assert unchanged(f, before, out) == [] and "Traceback" not in out, out
        assert "Invalid choice" in menu("5", "", "x", "q")


@case("failures", ("write_video",), ("loudness",), ("read_tracks",), ("inspect",))
def every_step_can_fail(step):
    """ffmpeg missing, a full disk, a vanished file or Ctrl-C, in the middle of each step."""
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        video(f / "a.mkv", 1, inside=[(cues, "eng", ""), (moved(cues, 2), "tur", "")])
        before = {p: p.read_bytes() for p in f.iterdir()}
        real = getattr(media, step)
        for error in (FileNotFoundError(2, "gone", "a.mkv"), PermissionError(13, "no", "a.mkv"), OSError(28, "No space left on device"),
                      media.MediaError("It broke.", "Fix it."), KeyboardInterrupt()):
            def broken(*args, **kwargs):
                raise error
            setattr(media, step, broken)
            try:
                out = menu(1, f / "a.mkv", "", "")
            finally:
                setattr(media, step, real)
            assert "What to do" in out or "Cancelled" in out, out
            assert unchanged(f, before, out) == [], out


@case("failures")
def interrupted_while_writing():
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        video(f / "a.mkv", 1, inside=[(moved(cues, 2), "tur", "")])
        before = {p: p.read_bytes() for p in f.iterdir()}
        real = media._run

        def stop(tool, *args, **kwargs):
            done = real(tool, *args, **kwargs)
            if "-map" in args and "srt" not in args[-2:]:
                raise KeyboardInterrupt
            return done
        media._run = stop
        try:
            out = menu(4, f / "a.mkv")
        finally:
            media._run = real
        assert unchanged(f, before, out) == [], out


@case("failures")
def a_folder_that_cannot_be_written():
    if media.WINDOWS or os.geteuid() == 0:
        return
    with folder() as f:
        cues, _ = speech(1, SECONDS)
        video(f / "a.mkv", 1, inside=[(moved(cues, 2), "tur", "")])
        f.chmod(0o500)
        try:
            out = menu(1, f / "a.mkv", "")
        finally:
            f.chmod(0o700)
        assert "cannot be saved" in out and [p.name for p in f.iterdir()] == ["a.mkv"], out


@case("failures")
def settings_with_mistakes():
    for change in (dict(OUTPUT_FORMAT="avi"), dict(OUTPUT_FORMAT=None), dict(FALLBACK_ENCODING="klingon"), dict(FALLBACK_ENCODING=None),
                   dict(FALLBACK_LANGUAGE="English"), dict(FALLBACK_LANGUAGE=None), dict(FIRST_LANGUAGES="eng"), dict(FIRST_LANGUAGES=None),
                   dict(FIRST_LANGUAGES=("English",)), dict(FIRST_LANGUAGES=(1,)), dict(SHOW_OTHER_LANGUAGES="False"),
                   dict(REMOVE_DUPLICATE_LINES="False"), dict(REMOVE_UNMATCHED_LINES=None)):
        settings(**change)
        out = menu("q")
        assert "What to do" in out, (change, out)
    settings(FIRST_LANGUAGES=["eng"])
    assert "What to do" not in menu("q")
    for value in ("/no/such/file.mkv", "", 5, "~"):
        settings(MOVIE_FILE=value, SUBTITLE_FILE=value, MOVIE_FOLDER=value, OUTPUT_DIR=value)
        for option in (1, 2, 3, 4):
            menu(option)
