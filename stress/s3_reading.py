"""Subtitle files as they come: damaged, oddly saved, or not subtitles at all."""

import tempfile
from pathlib import Path

import numpy as np

from harness import case, media, sentence, settings, timing


def random_cues(rng, count):
    extra = ["1984", "00:01", "-->", "<i>x</i>", "İstanbul'da", "日本", "{\\an8}up", "♪", "a  b", "&amp;", "12\n13", "a\nb\nc"]
    cues, now = [], 0
    for _ in range(count):
        now += int(rng.integers(0, 90_000))
        cues.append((now, now + int(rng.integers(1, 9000)), str(rng.choice(extra)) if rng.random() < 0.4 else sentence(rng)))
    return cues


@case("reading", *[(n,) for n in range(4)])
def written_and_read_back(seed):
    rng = np.random.default_rng(seed)
    for _ in range(150):
        cues = random_cues(rng, int(rng.integers(0, 40)))
        text = timing.format_srt(cues)
        assert timing.parse_srt(text) == cues
        for data in (text.encode("utf-8"), text.encode("utf-8-sig"), text.encode("utf-16"), text.replace("\n", "\r\n").encode()):
            assert timing.parse_srt(timing.decode(data)) == cues


@case("reading", *[(n,) for n in range(4)])
def damaged_files(seed):
    """Random damage: only lines with sensible times may come out, and never a crash."""
    rng = np.random.default_rng(seed)
    for _ in range(400):
        data = bytearray(timing.format_srt(random_cues(rng, 12)).encode())
        for _ in range(int(rng.integers(1, 30))):
            at = int(rng.integers(0, len(data)))
            match rng.integers(3):
                case 0: data[at] = int(rng.integers(0, 256))
                case 1: del data[at:at + int(rng.integers(1, 40))]
                case 2: data[at:at] = bytes(rng.integers(0, 256, 5, "u1"))
            if not data:
                break
        cues = timing.parse_srt(timing.decode(bytes(data)))
        assert all(0 <= a < b and t.strip() for a, b, t in cues) and cues == sorted(cues, key=lambda c: c[0])
        timing.language_of(" ".join(t for *_, t in cues))


SAMPLES = {
    "no numbers.srt": ("00:00:01,000 --> 00:00:02,000\nOne\n\n00:00:03,000 --> 00:00:04,000\nTwo\n", ["One", "Two"]),
    "byte order mark.srt": ("\ufeff00:00:01,000 --> 00:00:02,000\nOne\n", ["One"]),
    "no blank lines.srt": ("1\n00:00:01,000 --> 00:00:02,000\nOne\n2\n00:00:03,000 --> 00:00:04,000\nTwo\n", ["One", "Two"]),
    "blank inside.srt": ("1\n00:00:01,000 --> 00:00:02,000\nOne\n\nmore\n\n2\n00:00:03,000 --> 00:00:04,000\nTwo", ["One\nmore", "Two"]),
    "positions.srt": ("1\n00:00:01.5 --> 00:00:02.75 X1:1 X2:2\nOne\n", ["One"]),
    "spaces.srt": ("  1  \n 0:00:01,000  -->  0:00:02,000 \n One \n", ["One"]),
    "no end.srt": ("1\n00:00:01,000 --> 00:00:01,000\nGone\n\n2\n00:00:03,000 --> 00:00:04,000\nTwo\n", ["Two"]),
    "unsorted.srt": ("2\n00:00:03,000 --> 00:00:04,000\nTwo\n\n1\n00:00:01,000 --> 00:00:02,000\nOne\n", ["One", "Two"]),
    "web.vtt": ("WEBVTT\n\nNOTE hi\n\n00:01.000 --> 00:02.000 align:start\n<v Ron>One\n\nid\n00:00:03.000 --> 00:00:04.000\nTwo\n",
                ["One", "Two"]),
    "styled.ass": ("[Script Info]\nScriptType: v4.00+\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, Alignment\n"
                   "Style: Default,Arial,16,&Hffffff,2\n\n"
                   "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                   "Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,One, two\n"
                   "Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,{\\i1}Three{\\i0}\\Nfour\n", ["One, two", "<i>Three</i>\nfour"]),
}


@case("reading", *[(name,) for name in SAMPLES])
def every_format(name):
    text, want = SAMPLES[name]
    with tempfile.TemporaryDirectory(suffix=".noindex") as folder:
        path = Path(folder, name)
        path.write_text(text, encoding="utf-8")
        got = [t.strip() for *_, t in media.load_cues(path)]
        assert [g.replace("<v Ron>", "") for g in got] == want, got


@case("reading", (b"",), (b"\n \n",), (b"PK\x03\x04zip",), (b"Rar!\x1a",), (b"\x1f\x8bgz",), (b"<!DOCTYPE html><html>",), (b"\x00" * 500,),
      (bytes(range(256)) * 20,), (b"just words",), (b"1\n00:00:05,000 --> 00:00:01,000\nback",), (b"{100}{200}MicroDVD",))
def not_subtitles(data):
    with tempfile.TemporaryDirectory(suffix=".noindex") as folder:
        for name in ("a.srt", "a.ass", "a.vtt"):
            path = Path(folder, name)
            path.write_bytes(data)
            try:
                cues = media.load_cues(path)
            except media.MediaError as e:
                assert str(e) and e.fix, "no advice"
            else:
                assert False, (name, cues)


@case("reading", ("cp1254", "Şimdi değil, İyi ığ"), ("cp1252", "où ça, déjà été"), ("utf-16-le", "naïve"), ("utf-8", "日本 ß"))
def encodings(encoding, text):
    settings(FALLBACK_ENCODING=encoding if encoding.startswith("cp") else "cp1254")
    data = f"1\n00:00:01,000 --> 00:00:02,000\n{text}\n".encode(encoding)
    data = b"\xff\xfe" + data if encoding == "utf-16-le" else data
    assert timing.parse_srt(timing.decode(data)) == [(1000, 2000, text)]
    settings()
