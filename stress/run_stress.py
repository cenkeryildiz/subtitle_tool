"""
Runs the stress suite: python stress/run_stress.py [family ...] [--films FOLDER] [--only WORD]

Everything is generated, except with --films, which breaks the subtitles of real
films on purpose and checks the repair. The films are only read. Exit code 1 on a failure.
"""

import importlib
import os
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True
os.environ["OPENBLAS_NUM_THREADS"] = os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness

MODULES = {"timing": "s1_timing", "repeats": "s2_repeats", "reading": "s3_reading", "choice": "s4_choice",
           "files": "s5_files", "failures": "s6_failures", "films": "s7_films"}


def load(families):
    for family in families:
        importlib.import_module(MODULES[family])


def option(args, name):
    """Take "name value" out of the arguments."""
    if name not in args:
        return None
    at = args.index(name)
    value = args[at + 1]
    del args[at:at + 2]
    return value


def run(n, families):
    if not harness.CASES:
        load(families)
    family, name, function, arguments = harness.CASES[n]
    harness.settings()
    begin = time.perf_counter()
    try:
        function(*arguments)
        problem = ""
    except KeyboardInterrupt:
        problem = "a Ctrl-C was not handled"
    except BaseException as e:
        where = traceback.extract_tb(e.__traceback__)[-1]
        problem = f"{type(e).__name__} at {Path(where.filename).name}:{where.lineno}: {str(e)[:300]}"
    return family, name, problem, time.perf_counter() - begin


def main(args):
    films, only = option(args, "--films"), option(args, "--only")
    if films:
        os.environ["STRESS_FILMS"] = films
        args = args or ["films"]
    families = args or [f for f in MODULES if f != "films"]
    load(families)
    chosen = [n for n, c in enumerate(harness.CASES) if not only or only in c[1]]
    if not chosen:
        print("No such case.")
        return True
    begin = time.perf_counter()
    workers = min(4, max(1, (os.cpu_count() or 2) // 2))
    with ProcessPoolExecutor(workers) as pool:
        results = list(pool.map(run, chosen, [families] * len(chosen)))
    for family in families:
        own = [r for r in results if r[0] == family]
        print(f"{family:9} {sum(not r[2] for r in own):4} of {len(own):4} passed   {sum(r[3] for r in own):6.1f} s")
    failed = [r for r in results if r[2]]
    for family, name, problem, _ in failed:
        print(f"\nFAILED {family}: {name[:120]}\n  {problem}")
    print(f"\n{len(results) - len(failed)} of {len(results)} passed in {time.perf_counter() - begin:.0f} s")
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
