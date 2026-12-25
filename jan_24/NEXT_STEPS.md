# jan_24: where things stand and what to do next

Last updated 2026-12-25. Background: [ALGORITHM.md](ALGORITHM.md) (the algorithm) and
[experiments/jan_24/202612/README.md](../experiments/jan_24/202612/README.md) (the latest results).

## Where things stand

Everything is committed and pushed to FactorGraph `master`. The Kissat fork
(`/home/parakram/Software/DDP/jan_24/kissat`, branch `cav_2024`) is at `4d6d32d`.

What was done in December 2026:

1. **Preprocessing fixes** (`e67b490`, Kissat `0840ad4`/`4d6d32d`). `kissat_dump_cnf` lost units
   and wrote TRUE as FALSE. `remove_unaries` dropped units on free variables. Regression tests are
   in `e21d46c`.
2. **202501 `kissat_bfss_mus` rerun on Cloud Run** (`708d73e`). 33 cases ran out of memory.
3. **MUS out-of-memory fix** (`de591a6`). `Oct22MucCallback::processMuc` used to block conflicts by
   expanding a cartesian product, and its pruning over-blocked, which gave incomplete "exact"
   results. Each conflict is now one clause over activator variables (`Explorer::new_activator`,
   `Explorer::mark_inconsistent_activators`, `Oct22MucCallback::getActivator`). `test1` has a
   brute-force exactness test for MUS-from-TRUE.
4. **Shrinker switch** (`f70942c`). MUST's mcsmus shrinker crashes on long runs, so
   `oct_22 --mustShrinkAlg` / `jan_24.py --must_shrink_alg` now default to `custom`.
5. **Rerun of the 106 MUS cases** (`432b876`). 37 finish, up from 31. Out-of-memory kills dropped
   from 33 to 2. Five 202501 "finished" results turned out to be incomplete.
6. **Setup out-of-memory fix** (`5e9fcd4`, results in `d787b07`). `createMustMaster` marked every
   pair of clauses with opposite signs of a non-quantified variable inconsistent, one binary clause
   per pair: about 166M pairs on `6s289rb05233_c0to63` (2017 and 2018, byte-identical files).
   It now uses the same activator encoding as `de591a6`. On Cloud Run neither case is killed any
   more (peak 1.8 / 1.5 GB), but both time out with 0 MUS rounds. **No case in the 906 runs out of
   memory now.** Current numbers: `kissat_bfss_mus_5e9fcd4/summary_merged_906.txt`.
7. **Failures are no longer silent** (`61e5d32`, plus the cleanup commit after it). `jan_24.py`
   stops with an error when `remove_unaries` or `innermost_existential` fails, and `summarize.py`
   reports it as `<tool> failed (return code <n>)`. A stale local `remove_unaries` had gone
   unnoticed because of this.
8. **Cleanup.** The unused `bfss_input_equals_kissat_output` was removed;
   `jan_24/compare_bfss_input_and_kissat_output.cpp` is now `jan_24/check_progress.cpp`. Docs,
   scripts and `setup.sh` use `build/` instead of `build/out/`. ALGORITHM.md §6–7 are up to date.
   The finished Cloud Run jobs, `gs://ave-small-test/jan24_202612/smoke/` and the local
   `build/out/` were deleted.

## Next steps, roughly in priority order

### 1. The 679 cases that time out with 0 MUS rounds

This is the real bottleneck: about 75% of the benchmark never finishes a single MUS round.
It's worth profiling a few (e.g. `AR-fixpoint-*`) to see whether the time goes into MUST's
first seed or MUS shrink, or into `minimalizeAssignments`.

One data point, from `6s289rb05233_c0to63` (backtraces at 60 s and 300 s): the time goes into
`find_all_muses_duality_based_remus`. Tops keep coming out satisfiable (MSSes), it recurses once
per critical clause over 720,926 explorer clauses, and each `get_top_unexplored` call solves
with about 137k assumptions.

### 2. Rerun the rest of the 906 cases?

Only the 106 cases that reached MUS (plus the 2 above) were rerun after the MUS fixes. The
others either time out with 0 MUS rounds or are solved by preprocessing, and the MUS changes
shouldn't affect them, so a full rerun is optional. It would give one consistent run instead of
the merged summary. It costs about 3.5 h of Cloud Run at 100 × 1 vCPU.

### 3. Results of timed-out runs (ALGORITHM.md §7.3)

A case that times out gets killed, so `writeResult` never runs. The partial result is still in
`<output>.mus`, which is written one clause per line as they are found (see
`Oct22MucCallback::processMuc`). Consider:
- making `run_experiment_cloud.py` copy that file to the results (it doesn't now);
- making `jan_24.py` / `summarize.py` use that file as the partial result;
- having `oct_22` handle SIGTERM and write its output.

### 4. Optional: fix mcsmus

mcsmus is faster per round than `custom` (median 0.82× as many rounds with `custom`). It crashes
deterministically: SIGSEGV in `Wcnf::getGroupVariables` (`mustool/mcsmus/mcsmus/mcsmus.cc:119`),
called from `modelRotate` (around line 2133), from `MSHandle::shrink_mcsmus`
(`mustool/satSolvers/mcsmus.cpp:33`). It also sometimes returns a satisfiable "MUS".

- Repro: `Arithmetic_min32` with `--mustShrinkAlg default` crashes at round 7,596, after about
  300 s.
- Suspected cause: stale `CRef`s after Glucose garbage collection.
- Only worth doing if the speed matters.

### 5. Older open threads (ALGORITHM.md §7)

- AVE2 needs a rerun after the `growSeed` depth fix (`a25bfc7`).
- AVE/AVE2 timeouts exit with 0. `ave_runner.py` detects them from the log, but a distinct exit
  code would be safer.
- The other 202501 experiments (`kissat_results`, `approx_var_elim`) still have invalid output
  formulas from before the preprocessing fixes.
- README §Setup and §Experimental results are still empty.

The `ave-small-test-2026*` Cloud Run jobs are older and not from this work; they were kept.

## Recipes

Build and test (run `test1` from the repo root):

```sh
cmake --build build -j8 --target oct_22 test1
build/test/test1            # about 30 s, prints SUCCESS
```

Run one case locally. Test cases are in `/home/parakram/Software/DDP/all_test_cases`, BFSS in
`/home/parakram/Software/DDP/jan_24/bfss/bin`:

```sh
LD_LIBRARY_PATH=$(ls -d $PWD/build/*/ | tr '\n' :)/home/parakram/Software/DDP/jan_24/kissat/build \
python3 jan_24/jan_24.py --test_case_path /home/parakram/Software/DDP/all_test_cases/<case>.qdimacs \
  --output_root <dir> --factor_graph_bin build --bfss_bin /home/parakram/Software/DDP/jan_24/bfss/bin \
  --run_factor_graph 0 --run_approx_var_elim 0 --verbosity INFO
```

Run `oct_22` alone on a preprocessed input. Boolean options take 0/1, not True/False:

```sh
build/oct_22/oct_22 --inputFile <case>_factor_graph_input.qdimacs --outputFile out.qdimacs \
  --runFg 0 --runApproxVarElim 0 --verbosity INFO [--mustShrinkAlg default]
```

`ptrace_scope=1` means gdb can't attach to a running process, so start the process under gdb:
`gdb -batch -ex run -ex "bt 30" --args build/oct_22/oct_22 ...`. Under `/usr/bin/time`, a
process killed by a signal still shows `rc=0`; look for "Command terminated by signal".

Cloud Run setup:
- project `ave-small-test`, region `us-east4`;
- quota 200 vCPU / 400 GiB, so at most 100 tasks at 4 GiB or 25 at 16 GiB;
- the image is built from `experiments/jan_24/202612/Dockerfile`;
- the driver is `jan_24/run_experiment_cloud.py`.

The full build, push, `jobs create` and summarize commands are at the end of the 202612 README.
To compare two runs:

```sh
python3 jan_24/summarize.py <results>/kissat_bfss_mus        # writes summary.txt into that folder
python3 jan_24/compare_summaries.py OLD/summary.txt NEW/summary.txt
```

Checking a result clause with Kissat: a clause C is sound if `φ ∧ ¬C` is UNSAT. Feed Kissat only
lines that start with a digit or `-`, because some inputs contain `//` comment lines that
break parsing.
