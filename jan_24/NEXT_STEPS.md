# jan_24: where things stand and what to do next

Last updated 2026-12-25 (after the final rerun). Background: [ALGORITHM.md](ALGORITHM.md) (the algorithm) and
[experiments/jan_24/20261225/README.md](../experiments/jan_24/20261225/README.md) (the final results,
with a list of every fix).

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
9. **Final full rerun** (`experiments/jan_24/20261225/`, image `430b481`). All 906 cases in one
   run: 125 solved by preprocessing, 52 MUS finished (44 with no MUS, so the answer is TRUE, and
   8 with MUSes), 61 timed out after >0 rounds, 668 after 0 rounds, none out of memory. 27 cases
   (`AR-fixpoint`, `small-swap*-fixpoint`, `rankfunc*_64`) need more than 4 GiB and ran in a
   16 GiB second pass, as in 202612. Compared with the merged 202612 summary, `5e9fcd4`'s
   encoding changes the explorer's search order: 18 cases now finish (several in under 4 min),
   while `sortnetsort10.AE.stepl.004` (×2) stops finishing and `query03/06_query42` (×2) drop to
   0 rounds. `summarize.py` now says "MUS crashed" instead of "MUS Finished" for a killed
   `oct_22`.

## Next steps, roughly in priority order

### 1. The cases that time out with 0 MUS rounds (679 in 202612, 668 in 20261225): profiled 2026-12-25

**Where the time goes.** I profiled 10 cases from the big families: `itc-b13-fixpoint-2`,
`stmt41_262_275`, `small-swap1-fixpoint-4`, `query01_query42`, `cycle_sched_12_2_1`,
`rankfunc2_unsigned_64`, a `ctrl…asp` case, `sortnetsort9.AE.stepl.005`,
`sortnetsort8.AE.stepl.008` and `query21_query58`. All are small after preprocessing (514 to
8,105 clauses). I used gdb backtrace sampling, then counters in `remus.cpp` (not committed), with
120 s per case. Every case looks the same:
- All the time is in `find_all_muses_duality_based_remus`: 35–94 s of 120 in
  `Explorer::get_top_unexplored`, and most of the rest in `is_valid`.
- **Not one top in any case was UNSAT**, so `shrink_formula` never ran. Every top is an MSS:
  remus blocks it and recurses once per clause outside it.
- Over 90% of `get_top_unexplored` calls return empty. Most of those children probably fall
  inside an MSS that a sibling child already found, so each of them pays for a SAT call that
  finds nothing.

**Why: a MUS needs an X for which φ has no Y, and here those are absent or extremely rare.**
All 906 cases are ∀X ∃Y. Every MUS corresponds to an X assignment for which φ has no Y, so if the
QBF is true (SAT), ∃Y.φ ≡ TRUE and no MUS exists at all. Cross-checked with CAQE
(`experiments/jan_24/202405/caqe_full_test_summary.txt`, 1,800 s):

| Status | CAQE SAT | CAQE UNSAT | CAQE timeout | CAQE fail |
|---|---:|---:|---:|---:|
| MUS timed out, 0 rounds (679) | 22 | 38 | 562 | 57 |
| MUS timed out, >0 rounds (65) | 0 | 64 | 1 | 0 |
| MUS finished (37) | 22 | 7 | 8 | 0 |

- **MUST only gets past round 0 on UNSAT QBFs** (64 of 65). On SAT QBFs it can only finish by
  exhausting the space, which only works when the space is tiny.
- For the 22 SAT 0-round cases, the exact answer is TRUE. MUST will never find a MUS; it would
  have to exhaust the space to prove there is none.
- Even on the 38 UNSAT 0-round cases (24 `sortnetsort`, 7 `query`, 7 others), the bad X are
  needles in a haystack. `sortnetsort8.AE.stepl.008` and `query21_query58` got 0 UNSAT out of
  1,000 random X each, checked with Kissat. The 7 CAQE-timeout cases sampled got 0 out of 200
  each.
- remus moves between MSSes by adding one clause back at a time, which amounts to flipping one
  X literal at a time. That's a blind local search for those rare X.

**What this means.** Computing ∃Y.φ exactly includes deciding the QBF: the answer is TRUE exactly
when the QBF is true. On the 562 cases where CAQE can't decide the QBF in 30 minutes, an exact
MUS-based method shouldn't be expected to finish either. Options, roughly from most to least
promising:
- **Treat the QBF answer as a separate question.** Report the CAQE-SAT cases as "answer TRUE"
  rather than "timed out". Consider running a QBF solver (or a CEGAR loop with Kissat) first and
  only running MUST on UNSAT cases.
- **Seed MUST with a bad X.** Finding an X with φ|X UNSAT is exactly the CEGAR counterexample
  step. A Kissat-based CEGAR seed would give MUST a first UNSAT top, and then the shrink path
  takes over.
- **Partial results (step 3)** matter more than speed here, since most cases will time out
  whatever we do.
- **Skip the empty children in remus.** This is a constant-factor gain (up to about 10×), and
  it won't change the 0-round outcome for these cases. Low priority.

Profiling scripts and the counter patch for `remus.cpp` were in the scratchpad and are not kept.
To redo it: run `oct_22` under `gdb -batch` with `handle SIGINT stop print nopass` and a
`bt`/`continue` script, and send SIGINT every few seconds. `perf` is blocked
(`perf_event_paranoid=4`).

### 2. Search order in the explorer (new, from the 20261225 run)

`5e9fcd4` was meant only to fix memory, but its activator variables change which maximal subsets
the map solver proposes. That turned 18 timeouts into finishes and 2 finishes into timeouts
(confirmed locally on `query31_query50` and `sortnetsort10.AE.stepl.004`). The "finished, 0
rounds" cases are proofs that no MUS exists, done by exhausting the space, and their speed is
very sensitive to the order. Worth trying: different polarity or decision heuristics for the map
solver, or a portfolio of orders. This fits with the CEGAR-seed idea in item 1.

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

The full build, push, `jobs create` (both passes) and summarize commands are at the end of the
20261225 README. For pass 2 pass an explicit `--case_list`; see the note there.
To compare two runs:

```sh
python3 jan_24/summarize.py <results>/kissat_bfss_mus        # writes summary.txt into that folder
python3 jan_24/compare_summaries.py OLD/summary.txt NEW/summary.txt
```

Checking a result clause with Kissat: a clause C is sound if `φ ∧ ¬C` is UNSAT. Feed Kissat only
lines that start with a digit or `-`, because some inputs contain `//` comment lines that
break parsing.
