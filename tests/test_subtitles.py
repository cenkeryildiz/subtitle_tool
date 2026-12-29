"""Small generated movies: noise bursts stand in for speech. No real films needed."""

import builtins
import errno
import io
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Config_Subtitles as cfg
from subtitle_parts import sub_cli as cli, sub_media as media, sub_timing as timing

LENGTH = 600


@pytest.fixture(autouse=True)
def no_saved_paths(monkeypatch):
    """The user's own paths in the settings must never be used by a test."""
    for name in ("MOVIE_FILE", "SUBTITLE_FILE", "MOVIE_FOLDER", "SUBTITLE_FOLDER", "OUTPUT_DIR"):
        monkeypatch.setattr(cfg, name, None)
    monkeypatch.setattr(cfg, "OUTPUT_FORMAT", "mkv")
    monkeypatch.setattr(cfg, "ASK_WHICH_SUBTITLES", False)
    monkeypatch.setattr(cfg, "SHOW_OTHER_LANGUAGES", True)
    monkeypatch.setattr(cfg, "KEEP_EXISTING_SUBTITLES", True)
    monkeypatch.setattr(cfg, "REMOVE_DUPLICATE_LINES", True)
    monkeypatch.setattr(cfg, "REMOVE_UNMATCHED_LINES", False)


def lines(seed, count=120):
    starts = np.sort(np.random.default_rng(seed).uniform(5, LENGTH - 5, count))
    return [(int(s * 1000), int(s * 1000) + 900, f"you and the one that is what it was {n}") for n, s in enumerate(starts)]


def undo(cues, ratio, shift):
    """Break timing so that (ratio, shift) is the right correction."""
    return [(round((a / 1000 - shift) / ratio * 1000), round((b / 1000 - shift) / ratio * 1000), t) for a, b, t in cues]


@pytest.fixture(scope="module")
def movie(tmp_path_factory):
    folder = tmp_path_factory.mktemp("movie.noindex")
    rng = np.random.default_rng(0)
    sound = rng.normal(0, 30, LENGTH * 8000)
    for a, b, _ in lines(1):
        sound[a * 8:b * 8] += rng.normal(0, 4000, (b - a) * 8)
    (folder / "s.raw").write_bytes(sound.clip(-32000, 32000).astype("<i2").tobytes())
    path = folder / "My Movie.mkv"
    subprocess.run([media._tool("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", f"color=black:s=64x64:r=5:d={LENGTH}",
                    "-f", "s16le", "-ar", "8000", "-ac", "1", "-i", folder / "s.raw",
                    "-c:v", "libx264", "-c:a", "flac", path], check=True)
    return path


@pytest.fixture(scope="module")
def sound(movie):
    return media.loudness(media.inspect(movie))


@pytest.mark.parametrize("ratio", timing.RATIOS)
@pytest.mark.parametrize("shift", [0.6, -40.0])
def test_known_error_is_recovered(sound, ratio, shift):
    right = lines(1)
    broken = [c for c in undo(right, ratio, shift) if c[0] >= 0]
    match = timing.measure(broken, sound)
    assert match.verdict == "fixable"
    fixed = timing.retime(broken, match)
    assert max(abs(a[0] - b[0]) for a, b in zip(fixed, right[-len(fixed):])) < 100


def test_verdicts(sound):
    right = lines(1)
    assert timing.measure(right, sound).verdict == "fits"
    assert timing.measure(lines(2), sound).verdict == "no match"
    assert timing.measure(right[:5], sound).verdict == "too few lines"
    restless = [(a + n // 12 % 2 * 9000, b + n // 12 % 2 * 9000, t) for n, (a, b, t) in enumerate(right)]
    assert timing.measure(sorted(restless), sound).verdict in ("different cut", "no match")


@pytest.mark.parametrize("ratio", [1, timing.FILM / 25])
def test_scene_missing_from_subtitles(sound, ratio):
    right = lines(1)
    broken = undo([c if c[0] < 300_000 else (c[0] - 20_000, c[1] - 20_000, c[2]) for c in right], ratio, 0)
    match = timing.measure(broken, sound)
    assert match.verdict == "fixable" and len(match.pieces) == 2
    off = [abs(a[0] - b[0]) > 300 for a, b in zip(timing.retime(broken, match), right)]
    # Only lines near the change itself may be off.
    assert sum(off) <= 8 and all(abs(a - 300_000) < 45_000 for (a, _, _), wrong in zip(right, off) if wrong)


def test_small_shift_per_part_and_slow_drift(sound):
    right = lines(1)
    broken = [(a + d, b + d, t) for a, b, t in right for d in [500 if a < 200_000 else 0 if a < 400_000 else -1000]]
    match = timing.measure(broken, sound)
    assert [round(s, 1) for _, s in match.pieces] == [-0.5, 0, 1]
    fixed = timing.retime(broken, match)
    assert np.mean([abs(a[0] - b[0]) < 200 for a, b in zip(fixed, right)]) > 0.9

    drifting = [(round(a * 1.005), round(b * 1.005), t) for a, b, t in right]       # 3 s off at the end
    match = timing.measure(drifting, sound)
    assert match.verdict == "fixable" and not match.pieces and "grows by" in cli.describe(match)
    assert max(abs(a[0] - b[0]) for a, b in zip(timing.retime(drifting, match), right)) < 300


def test_scene_missing_from_movie(sound, monkeypatch):
    right = lines(1)
    extra = [(t, t + 900, "gone") for t in range(301_000, 339_000, 2_000)]
    broken = [c for c in right if c[0] < 300_000] + extra + [(a + 40_000, b + 40_000, t) for a, b, t in right if a >= 300_000]
    match = timing.measure(broken, sound)
    assert match.verdict == "fixable" and match.skip
    kept = timing.check(broken, sound)
    assert kept.no_scene and sorted(t for *_, t in kept.lines) == sorted(t for *_, t in broken)
    monkeypatch.setattr(cfg, "REMOVE_UNMATCHED_LINES", True)
    fixed = timing.retime(broken, match)
    assert len(fixed) == len(broken) - kept.no_scene
    found = {a for a, _, t in fixed if t != "gone"}
    assert sum(any(abs(a - f) < 300 for f in found) for a, _, _ in right) >= 115
    assert fixed == sorted(fixed, key=lambda c: c[0])


def test_movie_and_subtitles_of_different_length(sound, monkeypatch):
    right = lines(1)
    late = right + [(601_000, 602_000, "x")]
    kept, notes = cli._fit_length(late, LENGTH)
    assert kept == late and "1 line after the end of the movie: kept" in notes[0]
    monkeypatch.setattr(cfg, "REMOVE_UNMATCHED_LINES", True)
    # Half a movie with whole subtitles, and the reverse, still match where both exist.
    half = sound[:len(sound) // 2]
    match = timing.measure(undo(right, 1, 3), half)
    assert match.verdict == "fixable" and abs(match.shift - 3) < 0.1
    kept, notes = cli._fit_length(right, LENGTH / 2)
    assert kept[-1][1] <= LENGTH * 500 and "part 1 of 2" in notes[0]
    early = [c for c in right if c[0] < 250_000]
    assert timing.measure(early, sound).verdict == "fits"
    assert cli._fit_length(right, LENGTH) == (right, [])
    said = lambda cues, length: " ".join(cli._fit_length(cues, length)[1])
    assert "1 line after the end of the movie: left out" in said(late, LENGTH)
    assert cli._fit_length([(700_000, 701_000, "x")], LENGTH)[0] == []
    assert "probably not for this file" in cli._length_hint(right, 7200)
    assert cli._length_hint(right, LENGTH) == ""


def test_missing_lines_are_noticed_only_where_people_speak(sound, monkeypatch):
    monkeypatch.setattr(timing, "LONG_STRETCH", 120)
    monkeypatch.setattr(timing, "SPEAKING_MINUTES", 2)
    right = lines(1)
    said = lambda cues, heard=sound: " ".join(cli._missing_notes(cues, heard))
    assert said(right) == ""
    assert "after 0:0" in said([c for c in right if c[0] < 300_000])
    assert "before 0:0" in said([c for c in right if c[0] > 300_000])
    assert "between" in said([c for c in right if not 200_000 < c[0] < 400_000])
    silent = sound.copy()
    silent[300 * timing.RATE:] = sound.min()        # credits: nothing is missing here
    assert said([c for c in right if c[0] < 300_000], silent) == ""
    # A translator's credit at the very start does not hide a missing beginning.
    assert "before" in said([(1000, 2000, "by someone")] + [c for c in right if c[0] > 300_000])


def test_report(sound, capsys):
    info = {"path": Path("Film.mkv"), "duration": LENGTH}

    def shown(cues):
        cli.report(info, Path("Film.en.srt"), "eng", cues, timing.measure(cues, sound))
        return capsys.readouterr().out

    fits = shown(lines(1))
    assert "FITS" in fits and fits.count("✓") == 3 and "Problem" not in fits
    late = shown(undo(lines(1), timing.FILM / 25, -3))
    assert "CAN BE CORRECTED" in late and "video runs at 25, 3.0" in late and late.count("✓") == 3
    assert f"last line at {cli._clock(lines(1)[-1][0] / 1000)}" in late     # the corrected time
    assert "NO MATCH" in shown(lines(2))
    cut = shown([c if c[0] < 300_000 else (c[0] - 20_000, c[1] - 20_000, c[2]) for c in lines(1)])
    assert "2 different shifts" in cut and "Shifts found" in cut and "20.0" in cut and "\033" not in cut


def test_finding_text_that_is_written_twice():
    """Only finds candidates; whether they are cut is decided by the sound (stress/s2_repeats.py)."""
    once = timing._once
    assert once("<i>Come in!</i> Come in!") == once("Come in! <i>Come in!</i>") == "<i>Come in!</i>"
    assert once("<i>- What?</i> -What?\n<i>- Who?</i> -Who?") == "<i>- What?</i>\n<i>- Who?</i>"
    assert once("Password, <i>caput draconis.</i> caput draconis.") == "Password, <i>caput draconis.</i>"
    assert once("<font size=\"57\"><i>İyi!</i> İyi!</font>") == "<font size=\"57\"><i>İyi!</i></font>"
    for kept in ("- Bye.\n- Bye.", "<i>Come</i> in!", "<i>No!</i> No, no!", "<i>No!</i>\n<i>No!</i>", "[man] Go!\nGo!"):
        assert once(kept) == kept


def test_reading():
    text = "1\r\n00:00:01,500 --> 00:00:02,000\r\nİyi günler\r\n\r\n2\r\n0:00:03.5 --> 0:00:04.000\r\nşöyle\r\n"
    for data in (text.encode("utf-8-sig"), text.encode("utf-16"), text.encode("cp1254")):
        cues = timing.parse_srt(timing.decode(data))
        assert cues == [(1500, 2000, "İyi günler"), (3500, 4000, "şöyle")]
    assert timing.parse_srt(timing.format_srt(cues)) == cues


def picture_hash(path):
    return subprocess.run([media._tool("ffmpeg"), "-v", "error", "-i", path, "-map", "0:v", "-c", "copy", "-bsf:v",
                           "h264_mp4toannexb", "-f", "hash", "-"], capture_output=True, check=True).stdout


def run_menu(monkeypatch, *answers):
    given = iter(answers)
    monkeypatch.setattr(builtins, "input", lambda _: str(next(given)))
    cli.main()


def test_menu_merge_convert_and_folder(movie, tmp_path, monkeypatch, capsys):
    video, srt = tmp_path / movie.name, tmp_path / "My Movie.en.srt"
    video.write_bytes(movie.read_bytes())
    srt.write_text(timing.format_srt(undo(lines(1), 1, -3)))
    before = {p: p.read_bytes() for p in (video, srt)}

    # A path dragged into the terminal has its spaces escaped.
    run_menu(monkeypatch, 1, str(video).replace(" ", "\\ "), srt)
    merged = tmp_path / "edited_My Movie.mkv"
    info = media.inspect(merged)
    assert [t["language"] for t in info["subtitle"]] == ["eng"]
    cues = timing.parse_srt(next(iter(media.read_tracks(info, info["subtitle"]).values())))
    assert abs(cues[0][0] - lines(1)[0][0]) < 100 and len(cues) == 120

    run_menu(monkeypatch, 4, merged)                                # to MP4: FLAC sound must become AAC
    run_menu(monkeypatch, 4, tmp_path / "edited_My Movie.mp4")      # and back, without overwriting
    back = media.inspect(tmp_path / "edited_My Movie (2).mkv")
    assert back["audio"][0]["codec"] == "aac" and back["subtitle"][0]["codec"] == "subrip"
    again = timing.parse_srt(next(iter(media.read_tracks(back, back["subtitle"]).values())))
    assert len(again) == 120 and max(abs(a[0] - b[0]) for a, b in zip(again, cues)) <= 2
    assert picture_hash(video) == picture_hash(tmp_path / "edited_My Movie.mp4") == picture_hash(back["path"])

    capsys.readouterr()
    run_menu(monkeypatch, 3, tmp_path)
    assert "already done earlier" in capsys.readouterr().out
    merged.unlink()
    run_menu(monkeypatch, 3, tmp_path)
    assert merged.exists()
    run_menu(monkeypatch, 2, merged, "")
    assert "Track 1 (English): fits" in capsys.readouterr().out

    assert {p: p.read_bytes() for p in before} == before
    assert not list(tmp_path.glob(".*"))


def test_kept_tracks_are_named(movie, tmp_path):
    """VLC on the iPhone shows a track without a title as "Track 1"."""
    srt, source = tmp_path / "a.srt", tmp_path / "a.mkv"
    srt.write_text(timing.format_srt(lines(1)))
    media._run("ffmpeg", "-i", movie, "-i", srt, "-i", srt, "-i", srt, "-map", "0", "-map", "1", "-map", "2", "-map", "3", "-c", "copy",
               "-metadata:s:s:0", "language=eng", "-metadata:s:s:1", "language=tur", "-metadata:s:s:1", "title=Forced", source, about="a")
    info = media.inspect(source)
    last = info["subtitle"][2]["index"]
    for kind in ("mp4", "mkv"):         # the MKV is made from the MP4: names survive both ways
        path, _ = media.write_video(info, tmp_path / f"b.{kind}", labels={last: "fra"} if kind == "mp4" else None,
                                    corrected={info["subtitle"][0]["index"]: lines(1)})
        info = media.inspect(path)
        assert [t["title"] for t in info["subtitle"]] == ["English", "Forced", "French"]


def test_only_my_languages(movie, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cfg, "SHOW_OTHER_LANGUAGES", False)
    srt, source = tmp_path / "a.srt", tmp_path / "a.mkv"
    srt.write_text(timing.format_srt(lines(1)))
    codes = ("fra", "eng", "deu", "tur")
    media._run("ffmpeg", "-i", movie, *["-i", srt] * 4, *[x for n in range(5) for x in ("-map", n)], "-c", "copy",
               *[x for n, c in enumerate(codes) for x in (f"-metadata:s:s:{n}", f"language={c}")], source, about="a")
    kept = lambda name: [t["language"] for t in media.inspect(tmp_path / name)["subtitle"]]
    run_menu(monkeypatch, 4, source)                                    # without the question
    assert kept("a.mp4") == ["eng", "tur"] and "Left out: French, German." in capsys.readouterr().out
    monkeypatch.setattr(cfg, "ASK_WHICH_SUBTITLES", True)
    run_menu(monkeypatch, 4, source, "")                                # Enter = all that are listed
    run_menu(monkeypatch, 4, source, "2")
    assert kept("a (2).mp4") == ["eng", "tur"] and kept("a (3).mp4") == ["tur"]

    track = lambda n, code: {"index": n, "language": code}
    pick = lambda codes, new=(): [t["language"] for t in cli._my_languages([track(n, c) for n, c in enumerate(codes)], new, {})[0]]
    assert pick(["fra", "deu"]) == ["fra", "deu"]                       # none of mine: nothing is hidden
    assert pick(["fra", None, "eng"]) == [None, "eng"]                  # unknown: the user decides
    assert pick(["fra", "deu", "eng"], [(srt, [], "fra")]) == ["fra", "eng"]


def test_paths_from_settings(movie, tmp_path, monkeypatch, capsys):
    movies, subs, out = (tmp_path / n for n in ("movies", "subs", "out"))
    for folder in (movies, subs, out):
        folder.mkdir()
    video, srt = movies / "a.mkv", subs / "a.en.srt"
    video.write_bytes(movie.read_bytes())
    srt.write_text(timing.format_srt(undo(lines(1), 1, -3)))
    for name, value in dict(MOVIE_FILE=video, SUBTITLE_FILE=srt, MOVIE_FOLDER=movies,
                            SUBTITLE_FOLDER=subs, OUTPUT_DIR=out).items():
        monkeypatch.setattr(cfg, name, str(value))
    made = out / "edited_a.mkv"
    run_menu(monkeypatch, 1)                    # only the menu choice is asked
    assert made.exists()
    made.unlink()
    run_menu(monkeypatch, 3)
    assert made.exists()
    run_menu(monkeypatch, 4)
    assert (out / "a.mp4").exists() and [p.name for p in movies.iterdir()] == ["a.mkv"]

    monkeypatch.setattr(cfg, "MOVIE_FILE", str(movies / "gone.mkv"))    # a stale path: say so, then ask
    monkeypatch.setattr(cfg, "OUTPUT_DIR", str(tmp_path / "gone"))
    run_menu(monkeypatch, 1, video)
    said = capsys.readouterr().out
    assert "MOVIE_FILE in Config_Subtitles.py is not usable" in said and "OUTPUT_DIR" in said


def said_by(monkeypatch, capsys, *answers):
    capsys.readouterr()
    run_menu(monkeypatch, *answers)
    return capsys.readouterr().out


@pytest.mark.parametrize("name, content, expected", [
    ("gone.srt", None, "There is no file called gone.srt"),
    ("a.sub", b"x", "Look for an .srt version"),
    ("a.zip", b"PK", "Unpack it"),
    ("a.mkv", b"x", "is a video, but this needs"),
    ("a.pdf", b"x", "not a supported type"),
    ("a.crdownload", b"x", "has not finished downloading"),
])
def test_wrong_file_is_explained(tmp_path, name, content, expected):
    if content is not None:
        (tmp_path / name).write_bytes(content)
    assert expected in cli._wrong_file(tmp_path / name, cfg.SUBTITLE_EXTS)
    assert "is a folder" in cli._wrong_file(tmp_path, cfg.SUBTITLE_EXTS)


@pytest.mark.parametrize("content, expected", [
    (b"", "is empty"), (b"PK\x03\x04", "compressed file"), (b"<!DOCTYPE html><html>", "web page"),
    (b"just some notes", "No subtitle lines were found"),
])
def test_bad_subtitle_is_explained(tmp_path, content, expected):
    (tmp_path / "a.srt").write_bytes(content)
    with pytest.raises(media.MediaError, match=expected) as problem:
        media.load_cues(tmp_path / "a.srt")
    assert problem.value.fix


def test_bad_video_is_explained(movie, tmp_path, monkeypatch, capsys):
    video = tmp_path / "a.mkv"
    video.write_bytes(b"")
    assert "0 bytes" in said_by(monkeypatch, capsys, 4, video)
    video.write_bytes(b"not a movie" * 500)
    assert "damaged, incomplete" in said_by(monkeypatch, capsys, 4, video)

    def make(*args):
        subprocess.run([media._tool("ffmpeg"), "-v", "error", "-y", *args, video], check=True)
    make("-i", movie, "-an", "-c", "copy")
    srt = tmp_path / "a.srt"
    srt.write_text(timing.format_srt(lines(1)))
    assert "has no sound" in said_by(monkeypatch, capsys, 2, video, srt)
    make("-i", movie, "-vn", "-c", "copy")
    assert "contains no video, only sound" in said_by(monkeypatch, capsys, 4, video)
    make("-f", "lavfi", "-i", "color=black:s=64x64:d=2", "-f", "lavfi", "-i", "anullsrc=d=2", "-c:v", "ffv1")
    assert "is silent" in said_by(monkeypatch, capsys, 2, video, srt)
    said = said_by(monkeypatch, capsys, 4, video)
    assert "video format (ffv1)" in said and "What to do: Keep it as MKV" in said and "not changed" in said


def test_bad_surroundings_are_explained(movie, tmp_path, monkeypatch, capsys):
    video = tmp_path / "a.mkv"
    video.write_bytes(movie.read_bytes())
    if not media.WINDOWS:           # chmod does not lock anything on Windows
        locked = tmp_path / "locked"
        locked.mkdir(mode=0o500)
        with monkeypatch.context() as m:
            m.setattr(cfg, "OUTPUT_DIR", str(locked))
            assert "cannot be saved" in said_by(m, capsys, 4, video)
        video.chmod(0)
        assert "did not allow access" in said_by(monkeypatch, capsys, 4, video)
        video.chmod(0o600)
    with monkeypatch.context() as m:
        m.setattr(media.shutil, "disk_usage", lambda _: type("Disk", (), {"free": 1e6}))
        assert "Not enough free space" in said_by(m, capsys, 4, video)
    with monkeypatch.context() as m:
        m.setattr(media.shutil, "which", lambda *a, **k: None)
        assert "conda activate myproject" in said_by(m, capsys, 4, video)
    for name, value in dict(OUTPUT_FORMAT="avi", FALLBACK_ENCODING="turkish1", FALLBACK_LANGUAGE="en").items():
        with monkeypatch.context() as m:
            m.setattr(cfg, name, value)
            assert name in said_by(m, capsys)       # stops before asking anything
    (tmp_path / "empty").mkdir()
    assert "No videos in" in said_by(monkeypatch, capsys, 3, tmp_path / "gone", tmp_path / "empty")
    assert "does not exist" in cli._wrong_folder(tmp_path / "gone")


def test_windows_differences(tmp_path, monkeypatch):
    # System errors are recognised by number: Turkish Windows says "Erişim engellendi".
    refused = media.explain_os(PermissionError(errno.EACCES, "Erişim engellendi", "a.mkv"))
    assert "did not allow access to" in str(refused) and "a.mkv" in str(refused)
    assert "disappeared" in str(media.explain_os(FileNotFoundError(errno.ENOENT, "Dosya bulunamadı", "a.mkv")))

    # Conda on Windows keeps ffmpeg in Library/bin beside python.
    tools = tmp_path / "Library" / "bin"
    tools.mkdir(parents=True)
    program = tools / ("ffmpeg.exe" if media.WINDOWS else "ffmpeg")
    program.write_bytes(b"")
    program.chmod(0o755)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python.exe"))
    assert Path(media._tool("ffmpeg")) == program

    # A backslash in a Windows path is never taken for an escaped space.
    monkeypatch.setattr(media, "WINDOWS", True)
    assert str(cli.clean_path('"C:\\Users\\me\\My Film.mkv"')).endswith("C:\\Users\\me\\My Film.mkv")
    monkeypatch.setenv("FILMS", str(tmp_path))
    assert cli.clean_path("$FILMS/Library") == tmp_path / "Library"


@pytest.mark.parametrize("encoding", ["cp1254", "cp437"])
def test_old_console_does_not_stop_the_report(sound, monkeypatch, encoding):
    screen = io.TextIOWrapper(io.BytesIO(), encoding=encoding)
    monkeypatch.setattr(sys, "stdout", screen)
    run_menu(monkeypatch, "q")
    cues = lines(1)
    cli.report({"path": Path("İyi 日本.mkv"), "duration": LENGTH}, Path("a.srt"), "eng", cues, timing.measure(cues, sound))
    screen.flush()
    assert b"? ok" in screen.buffer.getvalue()


def test_picking_numbers():
    assert cli._picked("", 3) == [0, 1, 2] and cli._picked("0", 3) == []
    assert cli._picked("1,3", 3) == cli._picked(" 3 1 ", 3) == cli._picked("1, 3,", 3) == [0, 2]
    assert cli._picked("1 - 3", 3) == [0, 1, 2]
    assert all(cli._picked(bad, 3) is None for bad in ("4", "0,1", "a", "3-1", "1,,x", "-1"))


def test_choosing_subtitles(movie, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cfg, "ASK_WHICH_SUBTITLES", True)
    good = [(c, "") for c in ("tur", "fra", "", "eng")]
    many = tmp_path / "a.mkv"
    media.write_video(media.inspect(movie), many, [(lines(1), code or "und") for code, _ in good])
    srt = tmp_path / "a.de.srt"
    srt.write_text(timing.format_srt(lines(1)))
    kept = lambda name: [t["language"] for t in media.inspect(tmp_path / name)["subtitle"]]

    said = said_by(monkeypatch, capsys, 1, many, srt, "9", "3,5")       # 9 is not in the list: asked again
    order = [re.match(r"\s*\d\. (\w+)", line)[1] for line in said.splitlines() if line.strip()[:2] in
             ("1.", "2.", "3.", "4.", "5.")][-5:]
    # English and Turkish first, then the others; the unlabelled track is recognised from its text.
    assert order == ["English", "English", "Turkish", "French", "German"]
    listed = said[said.index("English and Turkish:"):]
    assert re.search(r"5\. German +separate file: a\.de\.srt", listed) and re.search(r"3\. Turkish +embedded\n", listed)
    assert listed.index("Turkish  ") < listed.index("Other languages:") < listed.index("French") < listed.index("Reading the sound")
    assert "French" not in listed[listed.index("Reading the sound"):] and "Turkish: fits" in listed     # only the chosen ones
    assert "numbers from 1 to 5" in said
    assert len(kept("edited_a.mkv")) == 2 and "tur" in kept("edited_a.mkv")

    said_by(monkeypatch, capsys, 4, many, "4")
    assert kept("a.mp4") == ["fra"]
    assert "Reading the sound" not in said_by(monkeypatch, capsys, 4, many, "0")
    assert kept("a (2).mp4") == []
    before = sorted(tmp_path.iterdir())
    assert "Nothing was written" in said_by(monkeypatch, capsys, 4, many, "q")
    assert sorted(tmp_path.iterdir()) == before


def test_every_language_inside_is_checked_and_corrected(movie, tmp_path, monkeypatch, capsys):
    right, late = lines(1), undo(lines(1), 1, -3)
    video, srt = tmp_path / "a.mkv", tmp_path / "a.de.srt"
    media.write_video(media.inspect(movie), video, [(right, "tur"), (late, "fra"), (lines(2), "spa"), (right[:5], "ita")])
    srt.write_text(timing.format_srt(late))
    before = video.read_bytes()

    def off(name):
        """{language: error in steps of 0.3 s} for every track in a new video."""
        info = media.inspect(tmp_path / name)
        texts = media.read_tracks(info, info["subtitle"])
        return {t["language"]: round((timing.parse_srt(texts[t["index"]])[0][0] - right[0][0]) / 1000 / 0.3)
                for t in info["subtitle"]}

    said = said_by(monkeypatch, capsys, 4, video)                           # converting, without the question
    assert re.search(r"Correcting French: [23]\.\d+ s too late", said) and "Correcting Turkish" not in said
    assert off("a.mp4")["fra"] == off("a.mp4")["tur"] == 0
    monkeypatch.setattr(cfg, "ASK_WHICH_SUBTITLES", True)
    said = said_by(monkeypatch, capsys, 2, video, "", "1,3")                # checking only the chosen ones
    assert re.search(r"English +not available", said) and "Track 1 (Turkish): fits" in said
    assert "Track 4 (Italian): has fewer than" in said and "Track 2" not in said
    said = said_by(monkeypatch, capsys, 1, video, "", "")                   # all: what cannot be corrected is kept
    assert "Spanish: does not match the speech; kept" in said and "Italian: too few lines" in said
    (tmp_path / "edited_a.mkv").unlink()
    said_by(monkeypatch, capsys, 1, video, srt, "2,3")
    assert off("edited_a.mkv") == {"deu": 0, "fra": 0}
    (tmp_path / "edited_a.mkv").unlink()
    said_by(monkeypatch, capsys, 1, video, "", "1,2")                       # no file: only the tracks inside
    assert off("edited_a.mkv") == {"fra": 0, "tur": 0}
    (tmp_path / "edited_a.mkv").unlink()
    said_by(monkeypatch, capsys, 3, tmp_path, "2")
    assert off("edited_a.mkv") == {"fra": 0}
    # The title and the flags of a corrected track are kept; a track left out of the choice is not touched.
    (tmp_path / "good").mkdir()
    media.write_video(media.inspect(movie), tmp_path / "good" / "b.mkv", [(right, "tur")])
    assert "Nothing to add or correct" in said_by(monkeypatch, capsys, 1, tmp_path / "good" / "b.mkv", "")
    marked = tmp_path / "good" / "c.mkv"
    subprocess.run([media._tool("ffmpeg"), "-v", "error", "-i", video, "-map", "0", "-c", "copy", "-disposition:s:1",
                    "hearing_impaired", "-metadata:s:s:1", "title=SDH", marked], check=True)
    said_by(monkeypatch, capsys, 4, marked, "")
    said_by(monkeypatch, capsys, 1, marked, "", "")
    track = media.inspect(marked.with_name("edited_c.mkv"))["subtitle"][1]
    assert track["title"] == "SDH" and "hearing_impaired" in track["flags"] and track["language"] == "fra"
    assert video.read_bytes() == before


def test_choice_is_remembered_in_a_folder(movie, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cfg, "ASK_WHICH_SUBTITLES", True)
    for name in ("e1", "e2"):
        media.write_video(media.inspect(movie), tmp_path / f"{name}.mkv", [(lines(1), "tur"), (lines(1), "fra")])
        (tmp_path / f"{name}.en.srt").write_text(timing.format_srt(undo(lines(1), 1, -3)))
    said = said_by(monkeypatch, capsys, 3, tmp_path, "1,2")             # asked once, for the first episode
    assert "you chose before: English, Turkish" in said
    for name in ("e1", "e2"):
        assert [t["language"] for t in media.inspect(tmp_path / f"edited_{name}.mkv")["subtitle"]] == ["eng", "tur"]


def test_failure_leaves_nothing(movie, tmp_path, monkeypatch, capsys):
    video, srt = tmp_path / "a.mkv", tmp_path / "a.srt"
    video.write_bytes(movie.read_bytes())
    srt.write_text(timing.format_srt(lines(2)))
    run_menu(monkeypatch, 1, video, srt)
    assert "Nothing was written" in capsys.readouterr().out

    def interrupted(*args, **kwargs):
        real(*args, **kwargs)
        raise KeyboardInterrupt
    real = media._run
    info = media.inspect(video)
    monkeypatch.setattr(media, "_run", interrupted)
    with pytest.raises(KeyboardInterrupt):
        media.write_video(info, tmp_path / "b.mkv")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.mkv", "a.srt"]
