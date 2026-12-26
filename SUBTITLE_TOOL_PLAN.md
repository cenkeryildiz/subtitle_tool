# Subtitle tool: plan and progress

## Checkpoint
- 2026-12-26 (Europe/Madrid). Published on GitHub.
- S1 to S4, the report, different shifts per part of the film, and slow drift verified. Staying with Python (user, 26 December 2026): the heavy work is already in ffmpeg and numpy. No running processes, no temporary files left.
- Next action: run the tests on a real Windows computer.

## Objective
One small terminal tool, run the same way as `pdf_creator/Config_PDF.py`, that:
- puts a subtitle file inside a movie and corrects its timing against the speech,
- says whether subtitles fit a movie,
- does the same for a whole folder,
- converts MP4 to MKV and MKV to MP4.

The result should be a file that can be sent to an iPhone by AirDrop and watched with subtitles that match.

Run with: `conda activate myproject`, then `python Config_Subtitles.py`.

## The menu

| Option | You give it | You get |
|---|---|---|
| 1. Add subtitles to a video | a video, a subtitle file (or Enter, to correct only the tracks inside the video) | `edited_<video name>.mkv` with corrected subtitles inside |
| 2. Check subtitle timing | a video, optionally a subtitle file | a report; no file is written. Without a subtitle file it checks the tracks inside the video |
| 3. Do a whole folder | a folder | option 1 for every video that has a subtitle file with a matching name, then a summary |
| 4. Convert MP4 / MKV | a video | the same movie in the other format, subtitles checked, corrected and kept |

`q` or `cancel` leaves at any prompt, as in the PDF tool.

### What options 1 and 2 show
A report for the subtitle file: the verdict first (green, yellow or red), then the movie, the subtitles with the time of their last line, what is wrong in words, how strong the match is, and the error left in each section of the film. When the error changes during the film, it also lists the shift found in each part. Folder mode and tracks inside a video get one line each.

### Every language is checked
Options 1, 3 and 4 compare every text track inside the video with the speech, in any language, because only the times of the lines are used. A kept track that needs it is corrected in the new video; its language, title and flags stay the same. A track that does not match, or has too few lines to check, is kept as it is if chosen.

Option 3 works on movies that have a subtitle file beside them. For a movie with only tracks inside, use option 1 and press Enter at the subtitle file.

### Choosing which subtitles to keep
Before options 1, 3 and 4 write a video, they list the subtitles it can have, in alphabetical order by language, and ask which to keep: `1,2`, `1-3`, Enter for all, `0` for none, `q` to stop.

- New subtitles are listed only after their timing was accepted. Tracks already inside the video show the result of their check, such as `fits` or `1.96 s too late; will be corrected`.
- Tracks MP4 cannot hold are not listed when the new video is an MP4.
- A track without a recognised language comes last, with a line of its text.
- In a folder, the answer is remembered. The tool asks again only when an episode has a subtitle that was not listed before.
- With only one subtitle there is nothing to choose, so it does not ask.
- `ASK_WHICH_SUBTITLES = False` turns this off.

### Which format to choose
- **MKV** is the default. VLC plays it, and it holds every subtitle type.
- **MP4** is for Apple's own apps (Photos, Files, TV). It cannot hold picture-based subtitles (PGS, VobSub).

## Paths in `Config_Subtitles.py`
These come first in the file. `None` means the tool asks when it runs. A path that no longer exists is reported, never silently ignored.

| Path | Used by | `None` means |
|---|---|---|
| `MOVIE_FILE` | options 1, 2, 4 | ask |
| `SUBTITLE_FILE` | options 1, 2 | ask |
| `MOVIE_FOLDER` | option 3 | ask |
| `SUBTITLE_FOLDER` | option 3 | the same folder as the movies |
| `OUTPUT_DIR` | options 1, 3, 4 | beside the original movie |

## Settings in `Config_Subtitles.py`

| Setting | Default | Meaning |
|---|---|---|
| `OUTPUT_FORMAT` | `"mkv"` | format written by options 1 and 3 |
| `ASK_WHICH_SUBTITLES` | `True` | list the subtitles and ask which to keep; `False` keeps them all |
| `KEEP_EXISTING_SUBTITLES` | `True` | keep the tracks already inside the video |
| `NAME_UNLABELLED_TRACKS` | `True` | write the language on tracks that have none |
| `FALLBACK_LANGUAGE` | `"eng"` | used when neither the file name nor the text shows the language |
| `FALLBACK_ENCODING` | `"cp1254"` | for old subtitle files that are not Unicode (Turkish Windows) |

## Rules
1. Originals are never changed, moved or deleted. An existing file is never overwritten; the new name gets ` (2)`.
2. Video is never re-encoded, so there is no picture quality loss. Audio is copied too, except when MP4 cannot hold it (DTS, TrueHD, FLAC and similar): then only the audio is converted to AAC, and the tool says so.
3. If the timing match is not convincing, the tool stops and writes nothing. In folder mode it skips that movie and continues.
4. Output is written to a temporary name, checked, and only then given its final name. A cancelled or failed run removes the temporary file.
5. No new packages: `ffmpeg`, `ffprobe` and `numpy` are already in `myproject`.

## Mac and Windows
The same files run on both. On Windows, install once with `conda create -n myproject -c conda-forge python numpy ffmpeg`, then run it the same way.

| Difference | How it is handled |
|---|---|
| Paths in the settings | on Windows write `r"C:\Users\me\Downloads\Dune.mp4"`; without the `r`, Python misreads the backslashes |
| Dragged files | quotes are removed on both; `\ ` is turned into a space only on a Mac |
| `ffmpeg` location | also looked for in conda's `Library\bin` |
| System errors | recognised by number, because Windows words them in the user's language |
| Consoles without `✓` | a `?` is printed; the word beside it (`ok`, `off`) still says the result |
| Advice in messages | file access advice matches the system |

Status: written and tested on a Mac with the Windows conditions imitated. Not yet run on a real Windows computer. To verify there: `python -m pytest -q tests`, then options 1 and 2 on one real movie.

## Error messages
Every failure prints `Problem:` (what went wrong, with the file name) and `What to do:`. In folder mode the movie is skipped and the reason is repeated in the summary.

| Where | Failures explained |
|---|---|
| Paths | missing file or folder, folder instead of file, wrong type, unfinished download, compressed file, `.sub`/`.idx` |
| Settings | unknown `OUTPUT_FORMAT`, `FALLBACK_ENCODING` or `FALLBACK_LANGUAGE`, unusable path |
| Video | empty, damaged or incomplete, no video, no sound, silent, unreadable format |
| Subtitle file | empty, compressed, a saved web page, no subtitle lines |
| Timing | another movie, a different cut that cannot be repaired, too few lines |
| Length | movie shorter than the subtitles (incomplete, or part 1 of 2); a missing beginning, middle or end, but only where people seem to be speaking; lines before the start or after the end; scenes the movie does not have |
| Writing | not enough space (needed and free GB), folder not writable, MP4 cannot hold the format, result too short or missing tracks |
| Computer | `numpy` or `ffmpeg` missing, access refused by macOS, disk disconnected |

An error not in this list shows ffmpeg's own last line. A programming error still shows Python's normal traceback.

## How timing is matched
The method was tried by hand on 25 December 2026 on four movies.

1. Decode the audio to 8 kHz mono in small pieces. Use the centre channel when there is one, because that is where dialogue sits. Keep the loudness of each 20 ms.
2. Take the start time of each spoken line. Lines that are only `[sound descriptions]` or music notes are left out.
3. Score a shift by how much the sound rises at the moment lines start (0.3 s after compared with 0.3 s before).
4. Try every shift within two minutes, at each speed ratio that occurs in practice: none, 23.976/25, 24/25, 23.976/24 and their inverses. One FFT correlation per ratio does this.
5. Accept the best result only if its score is high enough and clearly above every other shift.
6. Split the movie into sections and measure each one again. If they differ by more than 0.3 s, look for a shift that changes during the film (next section).
7. Leave timing alone when the error is under 0.25 s. Subtitles are normally written to appear slightly before or after speech.

### When the shift changes during the film
For example 0.5 s late for the first 30 minutes, on time in the middle, and 1 s early for the last 30 minutes.

1. Find the best shift for every line, with a price on each change of shift. It then changes only where many lines agree.
2. If the shifts lie on a straight line, the error grows steadily. One corrected speed is used instead of steps, also when it is not one of the usual speeds.
3. Otherwise each part gets its own shift. Neighbouring parts less than 0.2 s apart are joined, and so are short parts less than 0.5 s apart.
4. The result is used only if there are at most 10 parts, no second shift fits nearly as well, and parts that cannot be proven hold at most 10% of the lines. Those are marked `?` in the report.
5. When the movie lacks a scene, that scene's lines would overlap the next ones; the side that agrees less with the sound is left out.

The report for that example on Dune:
```
  Shifts found:
    0:00:52 - 0:06:24  0.28 s too late
    0:06:25 - 0:29:59  0.54 s too late
    0:30:00 - 1:57:49  on time
    1:59:39 - 2:20:51  1.02 s too early
```
The first half hour is in two parts because Dune's own subtitles are slightly looser in the first 6 minutes.

### Missing subtitles or a silent scene?
Films often open or end without speech, so the length alone says little. The tool looks at stretches of 5 minutes or more without subtitles and counts, minute by minute, how often the sound jumps up. Speech did this 16 to 33 times a minute in the test films; silent openings, music and credits 3 to 7 times. It warns when at least 8 of those minutes sound like speech. Start and end are the 1st and 99th percentile of the lines, so a single translator's credit does not hide a missing beginning.

Tested on four real films with nothing, the start, the middle or the end removed: 16 of 16 correct, including *2001* with its 26 silent minutes at the start. Less than about 8 missing minutes is not reported.

### Reference results

| Movie | Subtitles | Measured |
|---|---|---|
| Dune (25 fps copy) | separate `.srt` | speed 23.976/25, shift -0.50 s, score 0.54; other ratios 0.05 or less |
| Harry Potter S01E01 | separate `.srt` | shift -0.54 s, score 0.34 |
| 2001 | track inside | 0.14 s, fits, score 0.68 |
| 2001 | separate `.srt` | shift +1.36 s, score 0.63; stops at 1:05:56 of 2:28:52 |
| Harry Potter S01E02 | track inside | 0.10 s, fits, score 0.54 |

## Files
```
subtitle_tool/
  Config_Subtitles.py          settings; the only file you open and run
  subtitle_parts/
    __init__.py                what each file does
    sub_cli.py                 menu, questions, messages
    sub_timing.py              reading subtitles, measuring, retiming
    sub_media.py               every ffmpeg/ffprobe call: inspect, merge, convert
  tests/test_subtitles.py      small generated movies; no real films
  README.md                    install, use, settings and limits
  LICENSE                      MIT
  SUBTITLE_TOOL_PLAN.md        this file
```

## Steps

All commands run in the project folder, in the `myproject` conda environment.

### S1. Timing engine (`sub_timing.py`) - verified
- Depends on: nothing.
- Read `.srt` as UTF-8, UTF-16 or the fallback encoding. `.ass`, `.ssa` and `.vtt` are converted to `.srt` by ffmpeg first, which drops their styling.
- Measure and return speed ratio, shift, score, section errors and a verdict: `fits`, `fixable`, `different cut`, `no match`, `too few lines`.
- Pass: a generated movie with a known shift and speed change is recovered to within 0.1 s; unrelated subtitles give `no match`.
- On failure: compare with the reference results above before changing any threshold.

### S2. Media functions (`sub_media.py`) - verified
- Depends on: S1.
- Inspect tracks; merge; convert both ways; label languages.
- MP4 output marks HEVC as `hvc1`, which Apple players need, and moves the index to the front of the file.
- Check free disk space before writing. After writing, compare duration and track counts with what was planned.
- Pass: video data is identical before and after (stream hash), and subtitles survive MP4 to MKV to MP4.
- On failure: delete the temporary output and report ffmpeg's own message.

### S3. Menu (`Config_Subtitles.py`, `sub_cli.py`) - verified
- Depends on: S1, S2.
- The four options, accepting paths dragged into the terminal.
- Folder mode pairs `Movie.mkv` with `Movie.srt` or `Movie.en.srt`. It skips a movie whose own track in the same language already fits.
- Pass: every option finishes through the real menu; cancelling leaves no files behind.

### S4. One check pass - verified
- Depends on: S1 to S3.
- `python -m pytest -q tests`
- Read-only runs of option 2 on the movies in Downloads, compared with the reference table.
- A real merge of Dune, written to a temporary folder and removed afterwards.
- Budget: under 60 s to check a 2.5 hour movie and under 500 MB of memory.
- Fix what this finds, then record results here.

## Not included
- Downloading or translating subtitles, creating them from speech, burning them into the picture.
- Re-encoding video. If MP4 cannot hold the video format, the tool says so and stops.
- Reading picture-based subtitles.

## Stop and ask before
- adding a package, changing or deleting an original, committing or pushing.

## Results (26 December 2026)
- `python -m pytest -q tests`: 45 passed. Covers checking and correcting every language inside a video, choosing subtitles, small shifts per part, slow drift, missing parts, different cuts, different lengths, the Windows differences, the error messages, the report, paths taken from the settings, all seven speed ratios with two shifts each, a wrong file, a different cut, text encodings, every menu option, an interrupted write, and originals left unchanged.
- Option 2 on real movies: 2001 fits within 0.12 s; both Harry Potter episodes fit on all 42 tracks.
- Option 1 on Dune with its original wrong timing recreated: found 23.976/25 and -0.52 s (by hand: -0.50 s).
- Dune's subtitles against Harry Potter S01E01: `no reliable match`, as they should be.
- Option 4 on 2001 and Harry Potter S01E02, MKV to MP4: macOS reports both as playable, with subtitles.
- Cost: 26 to 30 s per movie and under 300 MB of memory (budget 60 s, 500 MB).

- Where the time goes (Dune, 2:28:56): ffmpeg decoding the sound about 18 s, all numpy work about 2.5 s, everything else under 1 s. A faster maths package would save 2 s at most. scipy's FFT was no faster, and neither was Apple's audio decoder (5.0 s against 4.2 s for 30 minutes).

- Choosing 3 of 42 tracks on both Harry Potter episodes, one with and one without language names: the new files held exactly those three.

- Harry Potter S01E01 with three of its 42 languages broken in different ways (Turkish 2 s late, Japanese at the wrong speed, French with two shifts): exactly those three were found, and all fit after correction. Checking 42 tracks and converting took 11 s in total.

### Changing shifts, different cuts and lengths, on four real films
Correct subtitles were broken on purpose; cases with scenes or cuts three times per film, at different places. "Right" means within 0.3 s.

| Case | Lines right |
|---|---|
| wrong speed and shift | 100% |
| +0.5 s first 30 min, 0, -1 s last 30 min | 98 to 100% |
| +0.3 / 0 / -0.3 s | 99 to 100% |
| +3 / 0 / -5 s | 98 to 100% |
| error growing to 2 s or 5 s at the end | 100% |
| 1 scene missing from the subtitles | 98 to 100% |
| 3 scenes missing, with or without wrong speed | 95 to 99% |
| 2 scenes missing from the movie | 96 to 100% |
| 8 changes | 93 to 99% |
| subtitles of another film (12 pairs) | all refused |
| half the movie, or half the subtitles | correct shift every time |
| a quarter of the movie | correct 3 of 4; 1 refused |

The matching itself takes a few seconds at most.

### Ideas from other projects
[ffsubsync](https://github.com/smacke/ffsubsync), [alass](https://github.com/kaegi/alass) and [LAPSE](https://github.com/Schwponaco-org/lapse) were read for their approach. The idea of a price on each change of shift comes from alass. No code was copied. They recognise speech with a voice detector; this tool compares loudness, which needs no extra package.

### Known limits
- Languages are recognised from the text only for English, Turkish, German, French, Spanish and Italian. Other unlabelled tracks stay unlabelled.
- Styled subtitle files (`.ass`, `.ssa`, `.vtt`) lose their styling when added from a separate file. Styled tracks inside a video lose it only when they are corrected; the tool says so. Reading `.ass` and `.vtt` was tested only on one-line samples.
- Different cuts were tested by breaking the correct subtitles of real films, not with a real alternative cut.
- Around each change, a few lines may be off. When the movie lacks a scene, about half of that scene's lines can remain, and up to 12 real lines were lost.
- Timing that jumps back and forth every few dozen lines is normally refused, but 2 of 16 such artificial files were accepted while only partly right.
- A shift of more than 2 minutes is not found.
- A shift cannot be measured where nobody speaks, such as the last 30 minutes of *2001*.
- Not yet run on a real Windows computer.
- Playback on the iPhone itself has not been tested.
