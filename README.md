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

Every track with a known language gets a title, because VLC otherwise shows it as "Track 1". Files can be dragged into the terminal. The tool lists the English and Turkish subtitles inside the video, and the separate files, and asks which ones to keep. Other languages are left out of the new video unless `SHOW_OTHER_LANGUAGES` is on. They are also listed when the video has no English or Turkish subtitles and no separate file is added. Tracks whose language is unknown are always listed. It then checks the chosen ones against the sound and corrects those that are off in the new video.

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

## How it works

1. ffmpeg decodes the soundtrack, using the centre channel when there is one, because dialogue sits there. The tool keeps the loudness of every 20 ms.
2. Speech makes the sound rise at the moment a line starts. Every shift within two minutes is scored by how much the sound rises at the line starts, at the seven speed ratios that occur between 23.976, 24 and 25 fps.
3. The best result is used only if it is clearly better than every other shift.
4. The film is measured again in sections. If they disagree, the tool looks for a steady drift or for a separate shift in each part.
5. Subtitles within 0.25 s of the speech are left as they are.

Only the times of the lines are compared, so it works in any language.

For repeated lines, the tool compares the amount of speech behind all doubled lines of a track with the amount behind its ordinary lines. One copy is removed only when there is too little speech for saying them twice.

## Settings

Paths and settings are at the top of `Config_Subtitles.py`. A path left as `None` is asked for when the tool runs. On Windows, put an `r` before the quotes: `r"C:\Users\me\Downloads\Dune.mp4"`.

| Setting | Default | Meaning |
|---|---|---|
| `OUTPUT_FORMAT` | `"mkv"` | `"mkv"` for VLC, `"mp4"` for Apple's own apps |
| `ASK_WHICH_SUBTITLES` | `True` | ask which subtitles to keep; `False` keeps all that would be listed |
| `FIRST_LANGUAGES` | `("eng", "tur")` | your languages, as three-letter codes |
| `SHOW_OTHER_LANGUAGES` | `False` | `False` uses only your languages; `True` lists the others too, below yours |
| `REMOVE_DUPLICATE_LINES` | `True` | remove or merge second copies of lines that the sound shows are said once |
| `REMOVE_UNMATCHED_LINES` | `False` | leave out lines of scenes the movie does not have, and lines before its start or after its end |
| `KEEP_EXISTING_SUBTITLES` | `True` | keep the tracks already inside the video, in the languages chosen above |
| `NAME_UNLABELLED_TRACKS` | `True` | write the language on tracks that have none |
| `FALLBACK_LANGUAGE` | `"eng"` | used when the language cannot be recognised |
| `FALLBACK_ENCODING` | `"cp1254"` | for old subtitle files that are not Unicode |

With both `REMOVE_` settings off, only the timing is corrected and every line stays. The tool prints how many lines it removed, merged or kept, and why.

## Limits

- With `REMOVE_UNMATCHED_LINES` on, a few real lines near a missing scene can be left out too. With it off, lines of a missing scene stay and can overlap others, lines before the start stay in the file at 0:00:00 but are too short to see, and lines after the end make the video longer than its picture.
- A few lines around each change of shift can still be wrong.
- Timing cannot be measured where nobody speaks.
- Text that nobody says, such as a translated sign, is not removed.
- `.ass`, `.ssa` and `.vtt` files lose their styling when they are added.
- MP4 cannot hold picture-based subtitles (PGS, VobSub).

- A shift of more than 2 minutes is not found.
- Fewer than 5 doubled lines in a track are always kept, and a copy shown just after the line has been said is often missed.
- Playback on an iPhone has not been tested.

## Results on four real films

Correct subtitles were broken on purpose. "Right" means within 0.3 s after correction.

| Problem | Lines right |
|---|---|
| wrong speed and shift | 100% |
| three different shifts during the film | 98 to 100% |
| error growing to 5 s at the end | 100% |
| 3 scenes missing from the subtitles | 95 to 99% |
| 2 scenes missing from the movie | 96 to 100% |
| subtitles of another film (12 pairs) | all refused |

A film took 26 to 30 s and under 300 MB of memory on a MacBook Air. Most of that is ffmpeg reading the sound.

## Tests

```sh
conda install -n myproject -c conda-forge pytest
python -m pytest -q tests
python stress/run_stress.py
```

The tests and the stress suite generate their own small videos. `python stress/run_stress.py --films FOLDER` breaks and repairs the subtitles of your own films, which are only read. `python stress/mutations.py` breaks the tool in a temporary copy, one mistake at a time, and checks that the suite notices.

## Licence

MIT, see [LICENSE](LICENSE).
