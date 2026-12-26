# subtitle_tool

Adds subtitles to movies and corrects their timing by comparing them with the speech in the soundtrack. It also checks timing without writing anything, handles whole folders, and converts between MP4 and MKV.

It runs in the terminal on macOS and Windows, using Python, ffmpeg and NumPy. The Windows version has been tested only by imitating Windows on a Mac.

## Install

```sh
git clone https://github.com/cenkeryildiz/subtitle_tool.git
cd subtitle_tool
conda create -n myproject -c conda-forge python numpy ffmpeg
```

If the environment already exists, use `conda install -n myproject -c conda-forge numpy ffmpeg`.

## Run

```sh
conda activate myproject
python Config_Subtitles.py
```

The menu has four options:

1. Add subtitles to a video, with the timing corrected. Press Enter at the subtitle file to correct only the ones already inside the video.
2. Check subtitle timing. This writes no file.
3. Do a whole folder. `Movie.mkv` is paired with `Movie.srt` or `Movie.en.srt`.
4. Convert MP4 to MKV, or MKV to MP4.

Files can be dragged into the terminal. The tool lists the subtitles inside the video and the separate files, English and Turkish first, and asks which ones to keep. It then checks the chosen ones against the sound and corrects those that are off in the new video.

The original files are never changed, and the picture is never re-encoded. New videos are saved as `edited_<name>`.

## What it corrects

- subtitles that are early or late by up to 2 minutes
- subtitles made for another frame rate, or an error that grows during the film
- a different shift in each part of the film, up to 10 parts
- scenes that are missing from the subtitles or from the movie
- lines that are written twice, when a track has at least 5 and the sound shows they are said once

This is a report for subtitles that were 0.5 s late for the first 30 minutes and 1 s early for the last 30:

```
  CAN BE CORRECTED

  Video      Dune.mkv (2:28:56)
  Subtitles  Dune.en.srt (English), last line at 2:20:51
  Problem    the error changes during the film, 4 different shifts
  Match      strong (0.56)

  Shifts found:
    0:00:52 - 0:06:24  0.28 s too late
    0:06:25 - 0:29:59  0.54 s too late
    0:30:00 - 1:57:49  on time
    1:59:39 - 2:20:51  1.02 s too early
```

If the subtitles do not match the speech, the tool says so and writes nothing.

## Settings

Paths and settings are at the top of `Config_Subtitles.py`. A path left as `None` is asked for when the tool runs. On Windows, put an `r` before the quotes: `r"C:\Users\me\Downloads\Dune.mp4"`.

| Setting | Default | Meaning |
|---|---|---|
| `OUTPUT_FORMAT` | `"mkv"` | `"mkv"` for VLC, `"mp4"` for Apple's own apps |
| `ASK_WHICH_SUBTITLES` | `True` | ask which subtitles to keep; `False` keeps them all |
| `FIRST_LANGUAGES` | `("eng", "tur")` | listed first, above the other languages |
| `KEEP_EXISTING_SUBTITLES` | `True` | keep the tracks already inside the video |
| `NAME_UNLABELLED_TRACKS` | `True` | write the language on tracks that have none |
| `FALLBACK_LANGUAGE` | `"eng"` | used when the language cannot be recognised |
| `FALLBACK_ENCODING` | `"cp1254"` | for old subtitle files that are not Unicode |

## Limits

- A few lines around each change of shift can still be wrong.
- Timing cannot be measured where nobody speaks.
- Text that nobody says, such as a translated sign, is not removed.
- `.ass`, `.ssa` and `.vtt` files lose their styling when they are added.
- MP4 cannot hold picture-based subtitles (PGS, VobSub).

[SUBTITLE_TOOL_PLAN.md](SUBTITLE_TOOL_PLAN.md) explains the timing method and has the test results on four films.

## Tests

```sh
conda install -n myproject -c conda-forge pytest
python -m pytest -q tests
python stress/run_stress.py
```

The tests and the stress suite generate their own small videos. The plan describes what the stress suite covers.

## Licence

MIT, see [LICENSE](LICENSE).
