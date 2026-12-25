# jan_24 final rerun, 25 December 2026: `kissat_bfss_mus` at `430b481`

This is one consistent run of all 906 cases of `kissat_bfss_mus` with every fix made in
December 2026. It replaces the results in [`../202612/`](../202612/README.md). Those combine
three partial reruns into a merged summary.

The settings are the same as in 202501 and 202612:
- Kissat + BFSS preprocessing: 300 s per tool and 300 s in total.
- No factor graph and no ApproxVarElim.
- MUS from TRUE with `minimalize_assignments`, 1,500 s.
- The MUST shrinker is `custom`, now the default.

## Results

| Status (906 cases) | 202501 | 202612 (merged) | **20261225** |
|---|---:|---:|---:|
| Solved by preprocessing | 126 | 125 | **125** |
| MUS finished: no MUS (0 rounds), so the answer is TRUE | 28 | 29 | **44** |
| MUS finished: with MUSes (>0 rounds) | 7 | 8 | **8** |
| MUS timed out, >0 rounds | 59 | 65 | **61** |
| MUS timed out, 0 rounds | 678 | 679 | **668** |
| "Mus running" (log cut off) | 8 | 0 | **0** |
| Out of memory | 0 | 0 | **0** |

- **52 cases now finish MUS** (35 in 202501), and none crashes.
- About 74% of cases (668) still time out before finding a single MUS. Profiling explains why
  (see "Why most cases still time out"). The answer is not a faster MUS search.
- Five 202501 "finished" results were **wrong** (incomplete), and those cases now time out. See
  "Correctness" below. So the gain over 202501 is larger than the counts suggest.

### Cross-check with CAQE

The QBF results come from the 202405 CAQE run (`../202405/caqe_full_test_summary.txt`, 1,800 s).
All 906 cases are ∀X ∃Y. φ.

| This run | CAQE SAT | CAQE UNSAT | CAQE timeout | CAQE fail |
|---|---:|---:|---:|---:|
| Solved by preprocessing (125) | 4 | 1 | 113 | 7 |
| MUS finished, 0 rounds (44) | 35 | 0 | 9 | 0 |
| MUS finished, >0 rounds (8) | 0 | 7 | 1 | 0 |
| MUS timed out, >0 rounds (61) | 0 | 59 | 2 | 0 |
| MUS timed out, 0 rounds (668) | 9 | 43 | 559 | 57 |

This agrees with CAQE everywhere it can be checked:
- **"Finished with 0 rounds" never happens on a CAQE-UNSAT case.** It means the search space was
  exhausted without finding a MUS. That makes ∃Y.φ ≡ TRUE, which is correct exactly when the QBF
  is true.
- **MUS rounds only happen on false QBFs** (CAQE UNSAT). A MUS is an assignment to X for which φ
  has no Y.

### Changes from the 202612 merged summary

There are 27 changed cases; the full list is in `kissat_bfss_mus/comparison_vs_202612.txt`. 800
of the 906 rows in the merged summary still came from the `e67b490` run, made before the MUS
fixes. So this run is the first to apply those fixes to every case.

- **18 cases go from "0 rounds, timed out" to "finished, 0 rounds"**:
  - 14 `query*_1344n` cases (7 pairs, one each from 2017 and 2018);
  - `query05_query42` and `query31_reachqu` (2018);
  - `sortnetsort9.AE.stepl.005` (2017 and 2018).

  Each is CAQE SAT or CAQE timeout. Some now finish in 30–250 s.
- **2 cases go from "finished" to "0 rounds, timed out"**: `sortnetsort10.AE.stepl.004` (2017
  and 2018). Both finished in about 385 s with `f70942c`.
- **4 cases go from ">0 rounds" to "0 rounds"**: `query03_query42` and `query06_query42` (2017
  and 2018). They had 4 and 22 rounds before.

All three changes come from **`5e9fcd4`**. Its new encoding of inconsistent clause pairs adds
activator variables to the explorer's SAT solvers. That changes which maximal subsets the solver
proposes, so the search takes a different path. I checked one case from each direction locally
(`--memory=4g --cpus=1`):

| Case | `f70942c` image | `430b481` image |
|---|---|---|
| `QBFEval2017_query31_query50_1344n` | timed out (1,500 s) | finished, 0 rounds, in 50 s |
| `QBFEval2017_sortnetsort10.AE.stepl.004` | finished, 0 rounds, in 613 s | timed out (1,500 s) |

Overall the change helps more cases than it hurts: 18 new finishes, 2 lost. Search order matters
a lot for these exhaust-the-space proofs.

The remaining 3 changes are timing noise:
- `query49_ntrivil_1344n` (2018) used to finish at 1,378 s of the 1,500 s budget. Its 2017 twin
  still finishes, at 1,262 s.
- `IterationService` (2018) used to complete its first round at 1,485 s.
- `ci.e#1.a#3.E#40.A#60.c#416.w#2.s#3.asp` (2018) now completes 2 rounds. Its first round takes
  705 s.

### Memory

The median peak is 0.6 GB and the 95th percentile 3.0 GB. 27 cases need more than 4 GiB:
- `AR-fixpoint-{6,8,10}`;
- `small-swap{1,2}-fixpoint-*`;
- `rankfunc*_64`.

These are large inputs: `AR-fixpoint-6` has 1.2M clauses after preprocessing, and MUST is killed
11 s after loading it. They were rerun in pass 2 at 16 GiB, with peaks of 2.8–5.9 GB. All 27
then time out with 0 rounds, the same as in 202612. They also needed pass 2 there, among the 70
cases rerun at 16 GiB. All 5 images from `e67b490` to `430b481` give the same memory curve on
`AR-fixpoint-6`, so this is not a regression. **No case runs out of memory at 16 GiB.** In
202612, 33 did, before the fixes.

## Everything that changed since 202501

**Preprocessing** (needed for correct input to MUS):
- **Kissat fork `cav_2024` `0840ad4`, `4d6d32d`.** `kissat_dump_cnf` lost unit clauses, wrote
  TRUE as FALSE, and left root-fixed literals in clauses.
- **`9b4586e`.** `kissat_preprocess` drops units on quantified variables only. `remove_unaries`:
  - keeps units on free variables;
  - reads the existentials from BFSS's input (`--existentialsFrom`), because BFSS drops constant
    variables from its quantifier lines;
  - de-duplicates clauses properly;
  - turns conflicting or falsified units into the empty clause instead of aborting or silently
    dropping them.
- **`e21d46c`.** Regression tests (`test/test_jan_24_preprocess.py`, registered with ctest). They
  check that each tool's output matches the exact ∃E.φ, by brute force on targeted and random
  cases. They fail against the old binaries.
- **`e67b490`.** If the first Kissat round failed or timed out, `jan_24.py` used to run MUS on an
  empty file and report "MUS finished". It now falls back to the original formula. It also logs
  `oct_22`'s return code and waits for killed subprocesses.

Effect: 2 wrong "solved" results (`rankfunc48_unsigned_64`, where a spurious empty clause looked
like FALSE) and 1 wrong "unsolved" (`stmt9_445_446`, where TRUE was written as FALSE) are now
correct.

**MUS (`oct_22` / MUST)**:
- **`de591a6`.** When a found assignment conflicts with φ, `Oct22MucCallback::processMuc` blocked
  every explorer subset by expanding the product S₁ × … × Sₖ. That is exponential: it ran out of
  16 GiB on 33 cases. Its pruning also over-blocked, so a "finished" enumeration could be
  incomplete. Now each assignment literal gets one activator variable, and a conflict adds one
  clause over activators. `test1` gained a brute-force exactness test, which the old code fails.
- **`f70942c`.** MUST's default mcsmus shrinker crashes on long runs: a SIGSEGV in
  `Wcnf::getGroupVariables`, or a satisfiable "MUS". `oct_22 --mustShrinkAlg` (`jan_24.py
  --must_shrink_alg`) now defaults to the core-based `custom` shrinker. mcsmus is still
  available; fixing it is optional.
- **`5e9fcd4`.** `createMustMaster` added one binary clause for each pair of clauses with
  opposite signs of a non-quantified variable. That is about 166M pairs on
  `6s289rb05233_c0to63`, which ran out of 4 GiB before MUST started. It now uses the activator
  encoding: |P|+|N|+1 clauses per variable. Tautological clauses are dropped. This is the change
  that alters the search order (see above).

**Robustness and tooling**:
- **`e67b490`.** `jan_24/run_experiment_cloud.py` runs the experiments on Cloud Run:
  - work items are assigned by task index;
  - each item writes a status file, so a run can be resumed;
  - it records peak memory;
  - `--redo_abnormal` reruns the cases that were killed.

  The old runner killed cases 5 s after the deadline and cut off their logs (the 8 "Mus running"
  rows in 202501). The new one allows a 10-minute margin. The image builds with
  `-DCMAKE_BUILD_TYPE=Release`; 202501 used an unoptimized build.
- **`61e5d32`.** `jan_24.py` stops with an error if `remove_unaries` or `innermost_existential`
  fails. Before, a failure was ignored: preprocessing silently continued from the previous
  round's file. This hid a stale local binary.
- **`668cf12`.** `summarize.py` reports these as `<tool> failed (return code n)`. The unused
  `bfss_input_equals_kissat_output` was removed, and its source renamed to
  `jan_24/check_progress.cpp`. All docs and scripts use `build/` instead of `build/out/`.
- **This commit.** `summarize.py` used to show "MUS Finished after N rounds" for an `oct_22`
  that was killed. It now shows "MUS crashed after N rounds". The top-level status was already
  correct.

### Correctness: five 202501 "finished" results were incomplete

`Arithmetic_min32`, `neclaftp4001_all_bit_differing_from_cycle`, `factorization16` and
`Q_2-3_v-80-100_r-13.{0,1}` "finished" in 202501 because the old conflict blocking (replaced in `de591a6`)
over-blocked and left the explorer with nothing to explore after 1 to 35 rounds. They now time out
after thousands of rounds. I checked two of them with Kissat: almost every clause the new run
finds is implied by φ but not by the old result. Details are in
[`../202612/README.md`](../202612/README.md).

## Why most cases still time out

From profiling 10 of the 0-round cases (gdb sampling plus counters in `remus.cpp`, 120 s each;
details in [`jan_24/NEXT_STEPS.md`](../../../jan_24/NEXT_STEPS.md) item 1):
- **Every subset the explorer proposes is satisfiable.** Not one in any case was UNSAT, so
  MUST's shrink step never runs.
- **More than 90% of the explorer's calls return nothing new**, but each one still costs a SAT
  call.
- A MUS needs an assignment of X for which φ has no Y.
  - **If the QBF is true, no MUS exists.** MUST can only finish by exhausting the space. That is
    what the 44 "finished, 0 rounds" cases do.
  - **If the QBF is false, such X can be extremely rare.** On two CAQE-UNSAT cases, Kissat found
    0 of them in 1,000 random X assignments.
- Computing ∃Y.φ exactly includes deciding the QBF. So on the 559 cases where CAQE can't decide
  the QBF in 30 minutes, no exact MUS-based method should be expected to finish.

**Most promising next steps:**
1. Report a QBF answer (TRUE) separately from the MUS result.
2. Seed MUST with a bad X found by a Kissat-based counterexample loop (CEGAR).
3. Keep partial results for cases that time out.

The search-order effect of `5e9fcd4` suggests that a better seed or ordering can matter a lot.

## Files

- [`kissat_bfss_mus/summary.txt`](kissat_bfss_mus/summary.txt): `jan_24/summarize.py` output.
- [`kissat_bfss_mus/status.tsv`](kissat_bfss_mus/status.tsv): `oct_22` return code, timeout,
  wall time and peak child memory for each case.
- [`kissat_bfss_mus/comparison_vs_202501.txt`](kissat_bfss_mus/comparison_vs_202501.txt) and
  [`kissat_bfss_mus/comparison_vs_202612.txt`](kissat_bfss_mus/comparison_vs_202612.txt) (the
  merged 202612 summary): `jan_24/compare_summaries.py` output, with every changed case.

Full logs, outputs and status JSON are in
`gs://ave-small-test/jan24_20261225/results/kissat_bfss_mus/`.

## How it was run

Both jobs use image `us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:430b481`,
built from [`../202612/Dockerfile`](../202612/Dockerfile) (unchanged), in project
`ave-small-test`, region `us-east4`.

| Pass | Job | Resources | What ran |
|---|---|---|---|
| 1 | `jan24-kbm-full-430b481` | 1 vCPU, 4 GiB, 100 parallel | all 906 cases, in 3h22m |
| 2 | `jan24-kbm-full2-430b481` | 4 vCPU, 16 GiB, 25 parallel | `--redo_abnormal` on the 27 cases killed in pass 1, in 50m |

```sh
IMG=us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:430b481
docker build -f experiments/jan_24/202612/Dockerfile --build-arg IMAGE_TAG=430b481 -t $IMG .
docker push $IMG

gcloud run jobs create jan24-kbm-full-430b481 --image=$IMG --region=us-east4 \
  --tasks=906 --parallelism=100 --max-retries=0 --cpu=1 --memory=4Gi --task-timeout=3000s \
  --add-volume=name=gcs,type=cloud-storage,bucket=ave-small-test \
  --add-volume-mount=volume=gcs,mount-path=/mnt/gcs \
  --args="--experiments=kissat_bfss_mus,--input_dir=/mnt/gcs/jan24_202612/inputs,--output_dir=/mnt/gcs/jan24_20261225/results" \
  --execute-now

# pass 2: the abnormal cases, listed one per line in rerun_list_pass2.
# Give pass 2 an explicit list: without one, the driver spreads all 906 cases over the tasks,
# and a task can get several slow cases in a row and hit --task-timeout.
gcloud run jobs create jan24-kbm-full2-430b481 --image=$IMG --region=us-east4 \
  --tasks=27 --parallelism=25 --max-retries=0 --cpu=4 --memory=16Gi --task-timeout=3000s \
  --add-volume=name=gcs,type=cloud-storage,bucket=ave-small-test \
  --add-volume-mount=volume=gcs,mount-path=/mnt/gcs \
  --args="--experiments=kissat_bfss_mus,--input_dir=/mnt/gcs/jan24_202612/inputs,--output_dir=/mnt/gcs/jan24_20261225/results,--case_list=/mnt/gcs/jan24_20261225/rerun_list_pass2,--redo_abnormal" \
  --execute-now

gcloud storage cp -r gs://ave-small-test/jan24_20261225/results/kissat_bfss_mus <dir>/
python3 jan_24/summarize.py <dir>/kissat_bfss_mus
python3 jan_24/compare_summaries.py experiments/jan_24/202501/kissat_bfss_mus/summary.txt \
  <dir>/kissat_bfss_mus/summary.txt
```

The image's `IMAGE_TAG` is recorded in every status JSON; all 906 say `430b481`.
