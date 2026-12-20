# Copyright 2026 Parakram Majumdar
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of
# this software and associated documentation files (the "Software"), to deal in
# the Software without restriction, including without limitation the rights to
# use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
# of the Software, and to permit persons to whom the Software is furnished to do
# so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

"""Run jan_24 experiments as a Cloud Run job (or any array of workers).

The work items are every (experiment, test case) pair, in a fixed order.  The
worker with index i out of n processes items i, i+n, i+2n, ... sequentially.
Index and count come from CLOUD_RUN_TASK_INDEX / CLOUD_RUN_TASK_COUNT unless
given on the command line.

Intermediate files go to a local scratch dir.  For each item, the following
are copied to <output_dir>/<experiment>/:
    <case>.log, <case>.err          jan_24.py stdout/stderr (what summarize.py reads)
    outputs/<case>                  the final _factor_graph_output.qdimacs, if any
    status/<case>.json              return code, timing, timeout flag
An item whose status file exists is skipped, so a failed or interrupted job can
simply be re-run.  An item whose worker died (e.g. out of memory) has no status
file and is picked up by the next run; with --redo_abnormal, items whose
oct_22 process was killed abnormally are re-run too.  Afterwards run:  python3 jan_24/summarize.py <output_dir>/<experiment>
"""

from __future__ import annotations

import argparse
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

FACTOR_GRAPH_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKSPACE = os.path.dirname(FACTOR_GRAPH_ROOT)

# Same settings as the original runs (see experiments/jan_24/202501/*/command.txt).
EXPERIMENTS: dict[str, dict[str, object]] = {
    "kissat_results": dict(
        run_preprocess=True, run_bfss=False,
        bfss_timeout_seconds=60, kissat_timeout_seconds=1800, preprocess_timeout_seconds=1800,
        run_factor_graph=False, run_approx_var_elim=False, run_mus_tool=False,
        factor_graph_timeout_seconds=1200, minimalize_assignments=True),
    "kissat_bfss": dict(
        run_preprocess=True, run_bfss=True,
        bfss_timeout_seconds=1800, kissat_timeout_seconds=1800, preprocess_timeout_seconds=1800,
        run_factor_graph=False, run_approx_var_elim=False, run_mus_tool=False,
        factor_graph_timeout_seconds=1200, minimalize_assignments=True),
    # MUS exploration starting from TRUE (no factor graph, no ApproxVarElim),
    # as in the April 2025 run.
    "kissat_bfss_mus": dict(
        run_preprocess=True, run_bfss=True,
        bfss_timeout_seconds=300, kissat_timeout_seconds=300, preprocess_timeout_seconds=300,
        run_factor_graph=False, run_approx_var_elim=False, run_mus_tool=True,
        factor_graph_timeout_seconds=1500, minimalize_assignments=True),
    "approx_var_elim": dict(
        run_preprocess=True, run_bfss=True,
        bfss_timeout_seconds=300, kissat_timeout_seconds=300, preprocess_timeout_seconds=300,
        run_factor_graph=False, run_approx_var_elim=True, run_mus_tool=True,
        factor_graph_timeout_seconds=1500, minimalize_assignments=True),
}

MAX_OUTPUT_COPY_BYTES = 200 * 1000 * 1000
# Extra time on top of the preprocessing + factor graph timeouts before the
# whole jan_24.py run is killed.  Preprocessing overruns its deadline on big
# inputs (each progress check re-parses the formula), and killing jan_24.py
# early loses the end of its log.  The factor graph / MUS stage has its own
# timeout, so the run stays bounded.
TIMEOUT_MARGIN_SECONDS = 600

PATTERN_FG_RC = re.compile(r"factor graph exited with return code (-?[0-9]+)")


def b(x: object) -> str:
    return "1" if x else "0"


def jan_24_command(settings: dict[str, object], test_case_path: str, output_root: str,
                   args: argparse.Namespace) -> list[str]:
    s = settings
    return [
        sys.executable, os.path.join(FACTOR_GRAPH_ROOT, "jan_24", "jan_24.py"),
        "--test_case_path", test_case_path,
        "--output_root", output_root,
        "--run_preprocess", b(s["run_preprocess"]),
        "--run_bfss", b(s["run_bfss"]),
        "--bfss_timeout_seconds", str(s["bfss_timeout_seconds"]),
        "--kissat_timeout_seconds", str(s["kissat_timeout_seconds"]),
        "--preprocess_timeout_seconds", str(s["preprocess_timeout_seconds"]),
        "--verbosity", args.verbosity,
        "--factor_graph_bin", args.factor_graph_bin,
        "--bfss_bin", args.bfss_bin,
        "--largest_bdd_size", str(args.largest_bdd_size),
        "--largest_support_set", str(args.largest_support_set),
        "--factor_graph_timeout_seconds", str(s["factor_graph_timeout_seconds"]),
        "--run_mus_tool", b(s["run_mus_tool"]),
        "--run_factor_graph", b(s["run_factor_graph"]),
        "--run_approx_var_elim", b(s["run_approx_var_elim"]),
        "--minimalize_assignments", b(s["minimalize_assignments"]),
    ]


def read_case_list(path: str) -> list[str]:
    with open(path) as f:
        return [x.strip() for x in f if x.strip() and not x.strip().startswith("#")]


def copy_if_exists(src: str, dst: str) -> None:
    if os.path.exists(src):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".partial"
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)


def run_item(experiment: str, case: str, args: argparse.Namespace) -> dict[str, object]:
    settings = dict(EXPERIMENTS[experiment])
    for override in args.override:
        key, value = override.split("=", 1)
        if key not in settings:
            raise SystemExit(f"--override: unknown setting {key!r}")
        settings[key] = type(settings[key])(int(value)) if isinstance(settings[key], bool) else type(settings[key])(value)
    out_dir = os.path.join(args.output_dir, experiment)
    status_path = os.path.join(out_dir, "status", case + ".json")
    if os.path.exists(status_path):
        with open(status_path) as f:
            previous = json.load(f)
        if not (args.redo_abnormal and previous.get("abnormal")):
            print(f"[skip] {experiment}/{case}: already done", flush=True)
            return {}
        print(f"[redo] {experiment}/{case}: previous run was abnormal", flush=True)

    work = tempfile.mkdtemp(prefix="jan24_", dir=args.scratch_dir)
    log_path = os.path.join(work, case + ".log")
    err_path = os.path.join(work, case + ".err")
    cmd = jan_24_command(settings, os.path.join(args.input_dir, case), work, args)
    timeout = (int(settings["preprocess_timeout_seconds"]) + int(settings["factor_graph_timeout_seconds"])
               + TIMEOUT_MARGIN_SECONDS)

    print(f"[start] {experiment}/{case}: {' '.join(cmd)}", flush=True)
    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()
    timed_out = False
    with open(log_path, "w") as log, open(err_path, "w") as err:
        # own session, so a timeout kills jan_24.py and all the solvers it started
        proc = subprocess.Popen(cmd, stdout=log, stderr=err, start_new_session=True)
        try:
            rc = proc.wait(timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, signal.SIGKILL)
            rc = proc.wait()
    wall = time.time() - t0
    # peak RSS of the largest child process waited for so far (Linux: KiB)
    max_child_rss_mb = round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024, 1)

    # did the factor graph / MUS process (oct_22) die abnormally, e.g. out of memory?
    with open(log_path, errors="replace") as f:
        log_text = f.read()
    m = PATTERN_FG_RC.search(log_text)
    fg_return_code = int(m.group(1)) if m else None
    fg_timed_out = "factor graph timed out" in log_text
    abnormal = timed_out or (fg_return_code is not None and fg_return_code != 0 and not fg_timed_out)

    copy_if_exists(log_path, os.path.join(out_dir, case + ".log"))
    copy_if_exists(err_path, os.path.join(out_dir, case + ".err"))
    stem = case[:-len(".qdimacs")] if case.endswith(".qdimacs") else case
    result_path = os.path.join(work, stem + "_factor_graph_output.qdimacs")
    result_size = os.path.getsize(result_path) if os.path.exists(result_path) else None
    if result_size is not None and result_size <= MAX_OUTPUT_COPY_BYTES:
        copy_if_exists(result_path, os.path.join(out_dir, "outputs", case))

    status = {
        "experiment": experiment,
        "case": case,
        "return_code": rc,
        "timed_out": timed_out,
        "wall_seconds": round(wall, 2),
        "started_utc": started,
        "result_size": result_size,
        "image": os.environ.get("IMAGE_TAG", ""),
        "task_index": args.task_index,
        "overrides": args.override,
        "fg_return_code": fg_return_code,
        "fg_timed_out": fg_timed_out,
        "abnormal": abnormal,
        "max_child_rss_mb": max_child_rss_mb,
    }
    os.makedirs(os.path.dirname(status_path), exist_ok=True)
    with open(status_path + ".partial", "w") as f:
        json.dump(status, f, indent=2)
    os.replace(status_path + ".partial", status_path)
    shutil.rmtree(work, ignore_errors=True)
    print(f"[done] {experiment}/{case}: rc={rc} timed_out={timed_out} fg_rc={fg_return_code} "
          f"abnormal={abnormal} wall={wall:.1f}s max_rss={max_child_rss_mb}MB", flush=True)
    return status


def parse_args(argv: list[str]) -> argparse.Namespace:
    ap = argparse.ArgumentParser("run_experiment_cloud.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--experiments", required=True,
                    help="Comma separated experiment names: " + ", ".join(EXPERIMENTS))
    ap.add_argument("--input_dir", required=True, help="Folder with the .qdimacs test cases")
    ap.add_argument("--output_dir", required=True, help="Results root (e.g. a mounted GCS bucket)")
    ap.add_argument("--case_list", default=os.path.join(FACTOR_GRAPH_ROOT, "jan_24", "full_list"),
                    help="File listing test case file names, one per line (default jan_24/full_list)")
    ap.add_argument("--task_index", type=int, default=int(os.environ.get("CLOUD_RUN_TASK_INDEX", "0")))
    ap.add_argument("--task_count", type=int, default=int(os.environ.get("CLOUD_RUN_TASK_COUNT", "1")))
    ap.add_argument("--max_items", type=int, default=0,
                    help="Only consider the first N work items (for smoke tests; 0 = all)")
    ap.add_argument("--verbosity", default="INFO")
    ap.add_argument("--factor_graph_bin", default=os.path.join(FACTOR_GRAPH_ROOT, "build", "out"))
    ap.add_argument("--bfss_bin", default=os.path.join(WORKSPACE, "bfss", "bin"))
    ap.add_argument("--largest_bdd_size", type=int, default=100)
    ap.add_argument("--largest_support_set", type=int, default=20)
    ap.add_argument("--redo_abnormal", action="store_true",
                    help="Also re-run items whose previous run was abnormal (e.g. oct_22 killed by running "
                         "out of memory); use with a job that has more memory")
    ap.add_argument("--override", action="append", default=[], metavar="KEY=VALUE",
                    help="Override an experiment setting, e.g. factor_graph_timeout_seconds=60 (smoke tests only)")
    ap.add_argument("--scratch_dir", default=None, help="Local scratch dir (default: system temp)")
    args = ap.parse_args(argv)
    for e in args.experiments.split(","):
        if e not in EXPERIMENTS:
            ap.error(f"unknown experiment {e!r}")
    if not 0 <= args.task_index < args.task_count:
        ap.error(f"task index {args.task_index} not in [0, {args.task_count})")
    return args


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    cases = read_case_list(args.case_list)
    items = [(e, c) for e in args.experiments.split(",") for c in cases]
    if args.max_items:
        items = items[:args.max_items]
    mine = items[args.task_index::args.task_count]
    print(f"task {args.task_index}/{args.task_count}: {len(mine)} of {len(items)} items", flush=True)
    for experiment, case in mine:
        if not os.path.exists(os.path.join(args.input_dir, case)):
            print(f"[error] {experiment}/{case}: input not found", flush=True)
            continue
        run_item(experiment, case, args)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
