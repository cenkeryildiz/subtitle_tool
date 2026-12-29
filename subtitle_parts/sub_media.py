"""
Every ffmpeg and ffprobe call: looking inside a video, reading its sound and
subtitles, and writing a new one. Pictures are always copied, never re-encoded.
"""

import errno
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from subtitle_parts import sub_timing

TEXT_SUBTITLES = {"subrip", "srt", "ass", "ssa", "mov_text", "webvtt", "text"}
MP4_VIDEO = {"h264", "hevc", "av1", "mpeg4"}
MP4_AUDIO = {"aac", "ac3", "eac3", "mp3", "alac"}
# Three-letter code, two-letter code, name, and the older spelling Matroska files use where it differs.
_LANGUAGES = [line.split() for line in """
    ara ar Arabic|bul bg Bulgarian|cat ca Catalan|ces cs Czech cze|dan da Danish|deu de German ger|ell el Greek gre
    eng en English|est et Estonian|fas fa Persian per|fin fi Finnish|fra fr French fre|glg gl Galician|heb he Hebrew
    hin hi Hindi|hrv hr Croatian|hun hu Hungarian|ind id Indonesian|isl is Icelandic ice|ita it Italian|jpn ja Japanese
    kor ko Korean|lav lv Latvian|lit lt Lithuanian|mkd mk Macedonian mac|mon mn Mongolian|msa ms Malay may
    nld nl Dutch dut|nob nb Norwegian|nor no Norwegian|pol pl Polish|por pt Portuguese|ron ro Romanian rum
    rus ru Russian|slk sk Slovak slo|slv sl Slovenian|spa es Spanish|srp sr Serbian|swe sv Swedish|tha th Thai
    tur tr Turkish|ukr uk Ukrainian|vie vi Vietnamese|zho zh Chinese chi""".replace("\n", "|").split("|") if line.strip()]
LANGUAGE_NAMES = {code: name for code, _, name, *_ in _LANGUAGES}
_CODES = {other.lower(): code for code, *others in _LANGUAGES for other in others}


class MediaError(Exception):
    """A problem to show the user: what went wrong, and what to do about it."""

    def __init__(self, problem, fix=""):
        super().__init__(problem)
        self.fix = fix


WINDOWS = os.name == "nt"
_NO_ACCESS = ("Windows did not allow access to {name}, or to the folder for the new video.",
              "Close other programs that use the file, or set OUTPUT_DIR to a folder you can save in, such as Videos."
              ) if WINDOWS else (
              "macOS did not allow access to {name}.",
              "Allow your terminal (or VS Code) under System Settings > Privacy & Security > Files and Folders.")

# What ffmpeg says, and what it means. The first match wins.
_FFMPEG_SAYS = [
    (("no space left",), "The disk became full while working on {name}.",
     "Free some space, or set OUTPUT_DIR to another disk, then try again."),
    (("operation not permitted", "permission denied"), *_NO_ACCESS),
    (("read-only file system",), "The disk holding {name} cannot be written to.",
     "Set OUTPUT_DIR to a folder on this computer, such as your Desktop."),
    (("no such file",), "{name} disappeared while it was being used.",
     "Check that it was not moved or renamed, and that its disk is still connected."),
    (("moov atom not found", "ebml header parsing failed", "invalid data found", "end of file"),
     "{name} is damaged, incomplete, or not really this type of file.",
     "If it is still downloading, wait for it to finish. Otherwise download it again."),
    (("decoder not found", "unknown decoder", "no decoder"), "{name} uses a format this ffmpeg cannot read.",
     "Try another version of the file."),
]


def explain(message, name, who="ffmpeg"):
    """ffmpeg's or the system's own words, turned into a MediaError."""
    said = message.lower()
    for signs, problem, fix in _FFMPEG_SAYS:
        if any(sign in said for sign in signs):
            return MediaError(problem.format(name=name), fix)
    lines = message.strip().splitlines()
    return MediaError(f"{who} could not process {name}. It said: {lines[-1] if lines else 'nothing'}",
                      "Check that the file plays in VLC. If it does, keep this message: it shows the cause.")


def explain_os(error):
    """The same for a system error. Goes by its number: Windows words it in the user's own language."""
    signs = {errno.ENOSPC: "no space left", errno.EACCES: "permission denied", errno.EPERM: "permission denied",
             errno.EROFS: "read-only file system", errno.ENOENT: "no such file"}
    name = Path(error.filename).name if error.filename else "a file"
    return explain(signs.get(error.errno) or error.strerror or str(error), name, "The system")


def language_code(label):
    """'en', 'ENG' or 'ger' to one spelling; None when there is no label."""
    label = (label or "").lower()
    return None if label in ("", "und") else _CODES.get(label, label)


def _tool(name):
    # Beside python as well: running myproject's python without activating it leaves ffmpeg off PATH.
    # Conda keeps it in Library\\bin on Windows.
    beside = Path(sys.executable).parent
    found = shutil.which(name) or shutil.which(name, path=os.pathsep.join([str(beside), str(beside / "Library" / "bin")]))
    if not found:
        raise MediaError(f"{name} was not found on this computer.",
                         "Run 'conda activate myproject' first, then start the tool again.")
    return found


def _run(name, *args, about, data=None):
    done = subprocess.run([_tool(name), "-v", "error", *map(str, args)], capture_output=True,
                          **({"input": data} if data is not None else {"stdin": subprocess.DEVNULL}))
    if done.returncode:
        raise explain(done.stderr.decode(errors="replace"), about)
    return done.stdout


def _seconds(stream):
    """Length of one stream, or 0 when the file does not say. MKV keeps it in a tag, as 01:02:03.45."""
    if "duration" in stream:
        return float(stream["duration"])
    for name, value in stream.get("tags", {}).items():
        parts = re.fullmatch(r"(\d+):(\d\d):(\d\d(?:\.\d+)?)", value) if name.upper().startswith("DURATION") else None
        if parts:
            return int(parts[1]) * 3600 + int(parts[2]) * 60 + float(parts[3])
    return 0


def inspect(video):
    """Duration and tracks. Cover pictures and data tracks are left out."""
    name = Path(video).name
    if not Path(video).stat().st_size:
        raise MediaError(f"{name} is empty (0 bytes).", "The download probably failed. Download it again.")
    raw = json.loads(_run("ffprobe", "-show_format", "-show_streams", "-of", "json", video, about=name))
    info = {"path": Path(video), "duration": float(raw["format"].get("duration", 0)),
            "start": float(raw["format"].get("start_time", 0)), "video": [], "audio": [], "subtitle": [],
            "attachment": []}
    for s in raw["streams"]:
        kind = s.get("codec_type")
        if kind in info and not s.get("disposition", {}).get("attached_pic"):
            info[kind].append({"index": s["index"], "codec": s.get("codec_name", "unknown"),
                               "language": language_code(s.get("tags", {}).get("language")),
                               # MP4 keeps the title as "name", and so does an MKV made from one.
                               "title": next((s["tags"][k] for k in ("title", "name", "NAME") if s.get("tags", {}).get(k)), ""),
                               "flags": {k for k, on in s.get("disposition", {}).items() if on},
                               "channels": s.get("channels", 0), "layout": s.get("channel_layout", ""),
                               "start": float(s.get("start_time") or 0)})
    # A subtitle after the last picture makes the file longer, but not the movie.
    movie = max((_seconds(s) for s in raw["streams"] if s.get("codec_type") in ("video", "audio")
                 and not s.get("disposition", {}).get("attached_pic")), default=0)
    if movie:
        info["duration"] = min(info["duration"], movie) or movie
    if not info["video"]:
        raise MediaError(f"{name} contains no video, only {'sound' if info['audio'] else 'other data'}.",
                         "Choose the movie file itself.")
    return info


def loudness(info):
    """Loudness of the first audio track, sub_timing.RATE values per second."""
    if not info["audio"]:
        raise MediaError(f"{info['path'].name} has no sound, so subtitles cannot be compared with the speech.",
                         "Use a version of the movie that has sound.")
    track = info["audio"][0]
    # Dialogue sits in the centre channel; fall back to the full mix if that is silent.
    mixes = (["pan=mono|c0=FC,"] if track["channels"] > 2 and track["layout"] != "2.1" else []) + [""]
    for mix in mixes:
        values = _decode_loudness(info["path"], track["index"], mix)
        if len(values) and values.max() > 1:
            break
    else:
        raise MediaError(f"The sound track of {info['path'].name} is silent, so there is no speech to compare with.",
                         "Play the file to check its sound, or use another version of the movie.")
    return values


def _decode_loudness(video, index, mix):
    frame = 8000 // sub_timing.RATE
    values = []
    with tempfile.TemporaryFile() as errors:
        ffmpeg = subprocess.Popen(
            [_tool("ffmpeg"), "-v", "error", "-i", str(video), "-map", f"0:{index}", "-vn", "-sn", "-dn",
             # First: silence where the sound starts late or has a gap, so that what follows keeps its time.
             "-af", "aresample=async=1:first_pts=0," + mix + "highpass=f=200,lowpass=f=3500", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=errors)
        try:
            while block := ffmpeg.stdout.read(frame * 2 * 3000):    # one minute at a time
                sound = np.frombuffer(block[:len(block) // (frame * 2) * frame * 2], "<i2").astype(np.float32)
                values.append(np.log10(np.sqrt((sound.reshape(-1, frame) ** 2).mean(axis=1)) + 1))
            failed = ffmpeg.wait()
        finally:
            ffmpeg.kill()
            ffmpeg.stdout.close()
            ffmpeg.wait()
        if failed:
            errors.seek(0)
            raise explain(errors.read().decode(errors="replace"), f"the sound of {video.name}")
    return np.concatenate(values) if values else np.zeros(0)


def text_tracks(info):
    return [t for t in info["subtitle"] if t["codec"] in TEXT_SUBTITLES]


def read_tracks(info, tracks):
    """{track index: srt text}, all read in one pass over the file."""
    if not tracks:
        return {}
    with tempfile.TemporaryDirectory() as folder:
        args = []
        for t in tracks:
            args += ["-map", f"0:{t['index']}", "-f", "srt", f"{folder}/{t['index']}.srt"]
        _run("ffmpeg", "-i", info["path"], *args, about=f"the subtitles inside {info['path'].name}")
        return {t["index"]: sub_timing.decode(Path(folder, f"{t['index']}.srt").read_bytes()) for t in tracks}


def load_cues(path):
    """Lines of a subtitle file. Styled formats are turned into plain .srt first."""
    data, name = Path(path).read_bytes(), Path(path).name
    if not data.strip():
        raise MediaError(f"{name} is empty.", "Download the subtitles again.")
    if data[:2] == b"PK" or data[:4] == b"Rar!" or data[:2] == b"\x1f\x8b":
        raise MediaError(f"{name} is a compressed file, not subtitles.",
                         "Unpack it first, then use the subtitle file inside.")
    if data.lstrip()[:200].lower().startswith((b"<!doctype", b"<html")):
        raise MediaError(f"{name} is a web page, not subtitles.",
                         "The site saved its page instead of the file. Download the subtitles again.")
    text = sub_timing.decode(data)
    kind = {".ass": "ass", ".ssa": "ass", ".vtt": "webvtt"}.get(Path(path).suffix.lower())
    if kind:
        text = sub_timing.decode(_run("ffmpeg", "-f", kind, "-i", "pipe:0", "-f", "srt", "-", about=name, data=text.encode()))
    cues = sub_timing.parse_srt(text)
    if not cues:
        raise MediaError(f"No subtitle lines were found in {name}.",
                         "Open it in a text editor. An .srt file has times like 00:01:02,500 --> 00:01:04,000.")
    return cues


def free_name(path):
    """The path itself, or with ' (2)', ' (3)' ... so nothing is overwritten."""
    path, n = Path(path), 2
    candidate = path
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return candidate


def write_video(info, output, new_subtitles=(), keep=None, labels=None, corrected=None):
    """Write a new video beside nothing else; returns (path, notes for the user).

    new_subtitles is [(cues, language)]; they come first. keep lists the track
    indexes to keep from the video, None for all. When either is given, the first
    subtitle is the one shown by default. labels is {track index: language} for tracks that have none.
    corrected is {track index: cues} for tracks whose timing is replaced.
    """
    output, labels, corrected, notes = Path(output), labels or {}, corrected or {}, []
    mp4 = output.suffix.lower() == ".mp4"
    kept = [t for t in info["subtitle"] if keep is None or t["index"] in keep]
    if mp4:
        bad = [v["codec"] for v in info["video"] if v["codec"] not in MP4_VIDEO]
        if bad:
            raise MediaError(f"MP4 cannot hold this movie's video format ({bad[0]}) without re-encoding it.",
                             "Keep it as MKV (OUTPUT_FORMAT = \"mkv\") and play it in VLC.")
        kept = [t for t in kept if t["codec"] in TEXT_SUBTITLES]        # MP4 cannot hold the others
    needed, free = info["path"].stat().st_size * 1.1 + 50e6, shutil.disk_usage(output.parent).free
    if free < needed:
        raise MediaError(f"Not enough free space in {output.parent}: "
                         f"{needed / 1e9:.1f} GB needed, {free / 1e9:.1f} GB free.",
                         "Free some space, or set OUTPUT_DIR to another disk.")
    if not os.access(output.parent, os.W_OK):
        raise MediaError(f"New files cannot be saved in {output.parent}.",
                         "Set OUTPUT_DIR to a folder you can save in, such as your Desktop.")

    with tempfile.TemporaryDirectory() as folder:
        inputs, maps, codecs = ["-i", info["path"]], [], ["-c", "copy"]
        replaced = [t["index"] for t in kept if t["index"] in corrected]
        for n, cues in enumerate([cues for cues, _ in new_subtitles] + [corrected[i] for i in replaced]):
            srt = Path(folder, f"{n}.srt")
            srt.write_text(sub_timing.format_srt(cues), encoding="utf-8")
            inputs += ["-i", srt]
        for t in info["video"] + info["audio"]:
            maps += ["-map", f"0:{t['index']}"]
        if mp4:
            for n, v in enumerate(info["video"]):
                if v["codec"] == "hevc":
                    codecs += [f"-tag:v:{n}", "hvc1"]       # Apple players refuse the other tag, hev1
            for n, a in enumerate(info["audio"]):
                if a["codec"] not in MP4_AUDIO:
                    codecs += [f"-c:a:{n}", "aac", f"-b:a:{n}", "640k" if a["channels"] > 2 else "192k"]
                    notes.append(f"Audio track {n + 1} converted from {a['codec']} to AAC: MP4 cannot hold it.")
        for n, (_, language) in enumerate(new_subtitles):
            maps += ["-map", f"{n + 1}:0"]
            codecs += [f"-metadata:s:s:{n}", f"language={language}",
                       f"-metadata:s:s:{n}", f"title={LANGUAGE_NAMES.get(language, language)}",
                       f"-disposition:s:{n}", "default" if n == 0 else "0"]
        for n, t in enumerate(kept, len(new_subtitles)):
            i, language = t["index"], labels.get(t["index"], t["language"])
            if i in corrected:
                maps += ["-map", f"{len(new_subtitles) + replaced.index(i) + 1}:0"]
            else:
                maps += ["-map", f"0:{i}"]
                if not mp4 and t["codec"] == "mov_text":
                    codecs += [f"-c:s:{n}", "srt"]
            if language and (i in corrected or i in labels):
                codecs += [f"-metadata:s:s:{n}", f"language={language}"]
            # Without a title, VLC on the iPhone shows only "Track 1", even when the language is set.
            codecs += [f"-metadata:s:s:{n}", f"title={t['title'] or LANGUAGE_NAMES.get(language, language or '')}"]
            flags = set(t["flags"])
            if new_subtitles or keep is not None:
                flags = flags - {"default"} | ({"default"} if n == 0 else set())
            codecs += [f"-disposition:s:{n}", "+".join(sorted(flags)) or "0"]
        if mp4:
            codecs += ["-c:s", "mov_text", "-movflags", "+faststart"]
        elif info["path"].suffix.lower() == ".mkv":
            for t in info["attachment"]:                    # fonts used by styled subtitles
                maps += ["-map", f"0:{t['index']}"]

        partial = output.with_name(f".{output.stem}.{os.getpid()}.partial{output.suffix}")
        try:
            _run("ffmpeg", "-y", *inputs, *maps, *codecs, partial, about=info["path"].name)
            made = inspect(partial)
            want = [len(info["video"]), len(info["audio"]), len(new_subtitles) + len(kept)]
            have = [len(made[k]) for k in ("video", "audio", "subtitle")]
            again = "Check that the original plays to the end in VLC. If it stops early, download it again."
            if have != want:
                raise MediaError("The new video was discarded because tracks are missing: it has "
                                 "{} video, {} sound and {} subtitle tracks instead of {}, {} and {}.".format(*have, *want),
                                 again)
            if made["duration"] < info["duration"] - 2:
                raise MediaError("The new video was discarded because it is too short: "
                                 f"{made['duration']:.0f} s instead of {info['duration']:.0f} s.", again)
            output = free_name(output)
            os.replace(partial, output)
        finally:
            partial.unlink(missing_ok=True)
    return output, notes
