# =============================================================================
# SUBTITLE TOOL SETTINGS
# =============================================================================
#
# The only file you open. Change what you need here, then run it:
#
#     conda activate myproject
#     python Config_Subtitles.py
#
#   1. Add subtitles to a video .... corrects their timing first
#   2. Check subtitle timing ....... writes nothing
#   3. Do a whole folder ........... option 1 for every matching pair
#   4. Convert MP4 / MKV ........... either direction
#
# Your original files are never changed or deleted, and the picture is never
# re-encoded.


# =============================================================================
# 1. PATHS -- None = ask me when it runs
# =============================================================================

# On Windows put r before the quotes: r"C:\Users\me\Downloads\Dune.mp4"

MOVIE_FILE = None               # options 1, 2, 4: e.g. "/Users/me/Downloads/Dune.mp4"
SUBTITLE_FILE = None            # options 1, 2: e.g. "/Users/me/Downloads/Dune.en.srt"

MOVIE_FOLDER = None             # option 3: e.g. "/Users/me/Downloads"
SUBTITLE_FOLDER = None          # option 3: None = the same folder as the movies

OUTPUT_DIR = None               # where new videos go; None = beside the original movie


# =============================================================================
# 2. SETTINGS
# =============================================================================

OUTPUT_FORMAT = "mkv"           # options 1 and 3: "mkv" for VLC, "mp4" for Apple's Photos / Files / TV
ASK_WHICH_SUBTITLES = True      # True = list the subtitles and let me pick (1,2); False = keep all of my languages
FIRST_LANGUAGES = ("eng", "tur")  # my languages: English and Turkish
SHOW_OTHER_LANGUAGES = False    # False = use only my languages; True = list the others too, below mine
REMOVE_DUPLICATE_LINES = True   # take out second copies of lines that the sound shows are said once
REMOVE_UNMATCHED_LINES = False  # leave out lines of scenes this movie does not have, or outside its length
KEEP_EXISTING_SUBTITLES = True  # keep the subtitle tracks already inside the video
NAME_UNLABELLED_TRACKS = True   # write the language on tracks that have none
FALLBACK_LANGUAGE = "eng"       # used when neither the file name nor the text shows the language
FALLBACK_ENCODING = "cp1254"    # for old subtitle files that are not Unicode (cp1254 = Turkish Windows)


# =============================================================================
# 3. RESOLVED -- fixed by the formats, not meant to be edited
# =============================================================================

CANCEL_WORDS = {"q", "cancel"}
VIDEO_EXTS = {".mkv", ".mp4", ".m4v", ".mov"}
SUBTITLE_EXTS = {".srt", ".ass", ".ssa", ".vtt"}


if __name__ == "__main__":
    import os, sys
    sys.dont_write_bytecode = True      # leave no __pycache__ behind
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    try:
        import numpy
    except ImportError:
        sys.exit("Problem: numpy is not available in this Python.\n"
                 "What to do: run 'conda activate myproject' first, then start the tool again.")
    from subtitle_parts import sub_cli
    sub_cli.main()
