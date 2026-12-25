# jan_24 rerun, December 2026: `kissat_bfss_mus`

> **Superseded** by [`../20261225/`](../20261225/README.md): one consistent run of all 906 cases
> with every fix below (`430b481`). This folder keeps the investigation and the partial reruns.

This reruns `experiments/jan_24/202501/kissat_bfss_mus` (906 cases) with the
fixed preprocessing:

- Kissat fork `cav_2024` at `4d6d32d`. This fixes `kissat_dump_cnf`, which
  lost units, wrote TRUE as FALSE, and left root-fixed literals in clauses.
- FactorGraph at `e67b490`. This fixes `remove_unaries` (falsified clauses,
  `--existentialsFrom`), makes `jan_24.py` fall back to the original formula
  when the first Kissat round times out, and adds `--run_approx_var_elim`.

The settings match 202501: Kissat + BFSS preprocessing (300 s per tool and
300 s in total), no factor graph, and MUS from TRUE with
`minimalize_assignments` for 1500 s. ApproxVarElim is off
(`--run_approx_var_elim False`), which reproduces the April 2025 behaviour.

## How it was run

The runs used Cloud Run jobs in project `ave-small-test`, region `us-east4`,
with image `us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:e67b490`
built from [Dockerfile](Dockerfile), and driver
[`jan_24/run_experiment_cloud.py`](../../../jan_24/run_experiment_cloud.py).

| Pass | Job | Resources | What ran |
|---|---|---|---|
| 1 | `jan24-kbm-pass1-e67b490` | 1 vCPU, 4 GiB, 100 parallel | all 906 cases, in 3h18m |
| 2 | `jan24-kbm-pass2-e67b490` | 4 vCPU, 16 GiB, 24 parallel | `--redo_abnormal`: the 70 cases killed for running out of memory in pass 1 |

Full logs, outputs and per-case status JSON are in
`gs://ave-small-test/jan24_202612/results/kissat_bfss_mus/`. This folder
contains:

- `summary.txt`: `jan_24/summarize.py` output, in the same format as 202501.
- `comparison_vs_202501.txt`: `jan_24/compare_summaries.py` output: status
  counts, transitions, and every case that changed.
- `status.tsv`: per-case `oct_22` return code, timeout, wall time and peak
  child RSS.

The image builds with `-DCMAKE_BUILD_TYPE=Release` (`-O3 -DNDEBUG`). The
202501 run used the default CMake build (no optimization).

## Results

| Status | 202501 | 202612 |
|---|---:|---:|
| MUS timed out, 0 rounds | 678 | 675 |
| Preproc solved, FG skipped | 126 | 125 |
| MUS timed out, >0 rounds | 59 | 42 |
| Preproc unsolved, MUS finished | 35 | 31 |
| FG/MUS crashed (out of memory at 16 GiB) | 0 | 33 |
| "Mus running" (log cut off) | 8 | 0 |
| **total** | 906 | 906 |

The overall picture is unchanged. About 75% of cases still time out in MUS
without completing a single round, and only 31 finish.

### What changed and why

- **The 8 "Mus running" rows are gone.** All 8 are now "MUS timed out, 0
  rounds". The old runner killed each case 5 s after the nominal deadline,
  which cut off the log; the new driver allows a 10-minute margin.
- **2 cases were wrongly "solved" in 202501:** `QBFEval2017_rankfunc48_unsigned_64`
  and `QBFEval2018_rankfunc48_unsigned_64`. Previously Kissat appeared to
  eliminate every variable and leave a single clause. That clause was the
  spurious empty clause from the dump bug, i.e. a FALSE result. The matrix is
  satisfiable (checked with Kissat), so ∃X.φ ≠ FALSE. With the fix, 3699
  variables are eliminated and MUS times out.
- **1 case is now correctly solved:** `QBFEval2018_stmt9_445_446`. Kissat
  eliminates every quantified variable and the result is TRUE (0 clauses).
  Previously the dump turned TRUE into FALSE, so preprocessing gave up after
  0 rounds and MUS ran on the original formula.
- **5 cases now get through at least one MUS round:** they moved from "0
  rounds" to ">0 rounds".
- **2 cases now finish MUS:** they moved from "0 rounds" to "finished".
  One case went the other way, from "finished" to ">0 rounds"; see
  `comparison_vs_202501.txt`.
- **33 cases run out of memory, even at 16 GiB.** In 202501, 23 of them were
  "MUS timed out, >0 rounds", 6 were "0 rounds" and 4 "MUS finished". See
  below.

### The out-of-memory cases

The 33 cases fall into these families:

- `Arithmetic_min{32..1024}`
- `Q_2-3_v-80-100_r-13.*` (10 cases)
- `sortnetsort7.AE.stepl.00{6..9}` (2017 and 2018)
- `GuidanceService{,2}` (2017 and 2018)
- `neclaftp4001`, in two forms
- `6s289rb05233_c0to63` (2017 and 2018)
- `small-dyn-partition-fixpoint-4`

`oct_22` is killed after 3 to 23 minutes; the exact times are in
`status.tsv`.

**This is caused by the corrected input, not by a code regression.** I
investigated `Arithmetic_min32`, which finished MUS in 202501 after 29 rounds
in 933 s:

1. With the new preprocessing, MUS completes 5 rounds in well under a second,
   then stays inside round 6, after "MUS exploration finished" and inside MUC
   processing. Memory grows steadily there.
2. The **old** `oct_22`, built from `0a20e68` (the 202501 commit), behaves the
   same on the new input: 5 rounds, 32 disabled sets, then growth (0.8 GB
   after 60 s). So the different behaviour comes from the input, which the
   fixed `kissat_dump_cnf` / `remove_unaries` now produce correctly (Kissat
   removes 205 clauses instead of 207).
3. The growth rate depends on the build. Both builds are at the same point
   after 40 s (5 rounds, 32 disabled sets). By then the default build has used
   0.57 GB and the Release build 2.4 GB. The cloud image reaches 6 GB in about
   75 s. Since progress is identical, whatever grows inside a round grows in
   proportion to CPU speed. With an unoptimized build these cases would
   probably have survived to the 1500 s timeout instead of crashing, without
   doing any more useful work.

So the MUS stage has a memory problem inside a single round
(`Oct22MucCallback` / MUC processing on these inputs) that the old, partly
wrong inputs and slower build hid. It is worth looking into, but it is a
separate issue from the preprocessing fixes.

**Update:** the memory problem is now understood and fixed. See "MUS fixes"
below.

## MUS fixes: rerun of the 106 MUS cases (`de591a6`, `f70942c`)

### The out-of-memory bug

A gdb backtrace of `Arithmetic_min32` showed `oct_22` deep inside
`disableClauseHelper`. When an assignment found by MUS is inconsistent with
the formula, `processMuc` blocks every explorer subset containing the
conflicting assignment literals. It did this by expanding the cartesian
product of "a clause requiring literal 1" × "a clause requiring literal 2" ×
…, which grows exponentially. To keep the size down, it also skipped part of
the product, and that over-blocked: the explorer missed subsets it should
have explored, so the result could be incomplete.

Commit `de591a6` replaces this with one activator variable per assignment
literal (true whenever a clause requiring that literal is enabled). Each
conflict now adds a single clause over activators. Two regression tests were
added to `test1`, including a brute-force exactness check of MUS-from-TRUE.
The old code fails that check at iteration 337.

### Second bug: the mcsmus shrinker crashes on long runs

With `de591a6`, MUS now runs thousands of rounds on these cases. This exposed
a deterministic crash in MUST's default shrinker (mcsmus):

- a SIGSEGV in `Wcnf::getGroupVariables` (from `modelRotate`), on 7 cases;
  `Arithmetic_min32` dies at exactly round 7,596, both locally and in the
  cloud;
- "the mus is SAT" from `validate_mus` (exit code 1), on 2 cases.

The likely cause is stale clause references after Glucose garbage
collection; it has not been fixed. Commit `f70942c` adds
`oct_22 --mustShrinkAlg custom|default` (and `jan_24.py --must_shrink_alg`)
and makes the core-based `custom` shrinker the default. It ran all affected
cases for 1,200 s locally without a problem. On the 55 cases that timed out
under both shrinkers, it completed a median 0.82× as many rounds as mcsmus
(range 0.38–39×).

### Results

These 106 cases were rerun with Cloud Run job `jan24-kbm-shrink-f70942c`
(image `jan24-rerun:f70942c`, 1 vCPU, 4 GiB, same settings as pass 1). The
106 are every case that reached MUS with at least one round, or ran out of
memory, in the e67b490 run. Results are in
`gs://ave-small-test/jan24_202612/results_f70942c/` and in
[`kissat_bfss_mus_f70942c/`](kissat_bfss_mus_f70942c):

- `summary.txt`: the 106 rerun cases;
- `summary_merged_906.txt`: the e67b490 summary with those 106 rows replaced;
- `comparison_vs_202501.txt`, `comparison_vs_202612_e67b490.txt`,
  `comparison_vs_de591a6.txt`;
- `status.tsv`.

| Status (all 906 cases) | 202501 | 202612 `e67b490` | 202612 `f70942c` |
|---|---:|---:|---:|
| MUS timed out, 0 rounds | 678 | 675 | 677 |
| Preproc solved, FG skipped | 126 | 125 | 125 |
| MUS timed out, >0 rounds | 59 | 42 | 65 |
| Preproc unsolved, MUS finished | 35 | 31 | 37 |
| Out of memory | 0 | 33 | 2 |
| "Mus running" (log cut off) | 8 | 0 | 0 |

Compared with e67b490:

- **31 of the 33 out-of-memory cases now run normally.** 30 time out after
  more than 0 rounds; peak memory is at most 1.4 GB. One
  (`small-dyn-partition-fixpoint-4`) finishes. The remaining 2 are
  `6s289rb05233_c0to63` (2017 and 2018). They use 3.4 GB and are killed at
  88 s, before any MUS round, inside MUST's initial exploration. This is a
  separate problem, fixed in `5e9fcd4` (see the next section).
- **5 cases that timed out now finish:** `query02_query44` and
  `query27_query42` (2017 and 2018, about 500 rounds each), and
  `factorization12` (4,178 rounds). Before, it timed out with 9.4 million
  disabled sets; now it has 3,197.
- **Cases that kept timing out get much further.** For example,
  `nxquery_query42` goes from 1 round to about 11,500, and `exquery_query42` from 2
  to about 10,700.
- **2 cases dropped from 1 round to 0 rounds** (`ActivityService`,
  `PhaseService`, 2018). Their first round already took 1,183 and 1,370 s of
  the 1,500 s budget, so this is timing noise. They also got 0 rounds with
  mcsmus in `de591a6`.

Compared with 202501, **5 cases that "finished" now time out**:
`Arithmetic_min32`, `neclaftp4001_all_bit_differing_from_cycle`,
`factorization16`, and `Q_2-3_v-80-100_r-13.{0,1}`. Those old results were
**incomplete**. The over-blocking let the explorer run out of subsets early
(after 1 to 35 rounds). I checked two cases with Kissat:

- `Q_2-3_v-80-100_r-13.0`: 202501 finished after 1 round with a single
  clause. Of the first 40 clauses added by the new run, all 40 are implied by
  φ, and 39 are not implied by the old result.
- `Arithmetic_min32`: the old run finished with 4 clauses. Of 30 sampled
  new clauses, all are implied by φ, and 28 are not implied by the old
  result.

So these timeouts replace wrong "exact" answers. They are not regressions.

### Reproducing the rerun

```sh
docker build -f experiments/jan_24/202612/Dockerfile --build-arg IMAGE_TAG=f70942c \
  -t us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:f70942c .
docker push us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:f70942c
gcloud run jobs create jan24-kbm-shrink-f70942c --image=$IMG --region=us-east4 \
  --tasks=106 --parallelism=100 --max-retries=0 --cpu=1 --memory=4Gi --task-timeout=3000s \
  --add-volume=name=gcs,type=cloud-storage,bucket=ave-small-test \
  --add-volume-mount=volume=gcs,mount-path=/mnt/gcs \
  --args="--experiments=kissat_bfss_mus,--input_dir=/mnt/gcs/jan24_202612/inputs,--output_dir=/mnt/gcs/jan24_202612/results_f70942c,--case_list=/mnt/gcs/jan24_202612/rerun_list_f70942c" \
  --execute-now
```

## Setup fix: the last 2 out-of-memory cases (`5e9fcd4`)

The 2 cases still out of memory after `f70942c` are `6s289rb05233_c0to63`
(2017 and 2018). The two files are byte-identical.

### Cause

Before MUST starts, `createMustMaster` (`oct_22/oct_22_lib.cpp`) tells the
explorer which clauses can't appear in the same subset: two clauses that
contain opposite signs of the same non-quantified variable. It added one
binary clause, to both `solver` and `topSolver`, plus a `std::set` entry for
every such pair. On this case that is about 166M pairs; one variable alone
has 6,099 × 6,178. The loop never finished within 4 GiB.

### Fix

`5e9fcd4` uses the activator encoding from `de591a6`. For the clauses P with
`v` and N with `-v`, it adds `x_c → y_P` for c in P, `x_c → y_N` for c in N,
and `(¬y_P ∨ ¬y_N)`. That is |P|+|N|+1 clauses per variable instead of
|P|×|N|, about 250k in total here. The encoding is exact when P and N are
disjoint, so tautological input clauses, which constrain nothing, are now
dropped. `test1` passes, including the brute-force MUS exactness test.

### Results

Both cases were rerun with Cloud Run job `jan24-kbm-oom-5e9fcd4` (image
`jan24-rerun:5e9fcd4`, 1 vCPU, 4 GiB, same settings as before). Results are
in `gs://ave-small-test/jan24_202612/results_5e9fcd4/` and in
[`kissat_bfss_mus_5e9fcd4/`](kissat_bfss_mus_5e9fcd4):

- `summary.txt`: the 2 rerun cases;
- `summary_merged_906.txt`: the `f70942c` merged summary with those 2 rows
  replaced;
- `comparison_vs_f70942c.txt`: the two merged summaries compared;
- `status.tsv`.

| Case | `f70942c` | `5e9fcd4` |
|---|---|---|
| 2017 | killed at 88 s, 3.4 GB | timed out after 1,500 s, 0 MUS rounds, peak 1.8 GB |
| 2018 | killed at 88 s, 3.4 GB | timed out after 1,500 s, 0 MUS rounds, peak 1.5 GB |

No case in the 906 runs out of memory any more. These two now join the
"MUS timed out, 0 rounds" group (679 cases). Backtraces of a local run show
the time going into `find_all_muses_duality_based_remus`: tops keep coming out
satisfiable, it recurses once per critical clause over 720,926 explorer
clauses, and each `get_top_unexplored` call solves with about 137k
assumptions.

### Reproducing the rerun

```sh
docker build -f experiments/jan_24/202612/Dockerfile --build-arg IMAGE_TAG=5e9fcd4 \
  -t us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:5e9fcd4 .
docker push us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:5e9fcd4
printf 'QBFEval2017_6s289rb05233_c0to63.sat.qdimacs\nQBFEval2018_6s289rb05233_c0to63.sat.qdimacs\n' \
  | gcloud storage cp - gs://ave-small-test/jan24_202612/rerun_list_5e9fcd4
gcloud run jobs create jan24-kbm-oom-5e9fcd4 --image=$IMG --region=us-east4 \
  --tasks=2 --parallelism=2 --max-retries=0 --cpu=1 --memory=4Gi --task-timeout=3000s \
  --add-volume=name=gcs,type=cloud-storage,bucket=ave-small-test \
  --add-volume-mount=volume=gcs,mount-path=/mnt/gcs \
  --args="--experiments=kissat_bfss_mus,--input_dir=/mnt/gcs/jan24_202612/inputs,--output_dir=/mnt/gcs/jan24_202612/results_5e9fcd4,--case_list=/mnt/gcs/jan24_202612/rerun_list_5e9fcd4" \
  --execute-now
```

`summary_merged_906.txt` is `kissat_bfss_mus_f70942c/summary_merged_906.txt`
with the two rows replaced by those of `summary.txt`, padded to the old
widths. `comparison_vs_f70942c.txt` is
`jan_24/compare_summaries.py` run on the two merged summaries.

## Reproducing

```sh
# build and push the image (from the FactorGraph repo root)
docker build -f experiments/jan_24/202612/Dockerfile --build-arg IMAGE_TAG=e67b490 \
  -t us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:e67b490 .
docker push us-east4-docker.pkg.dev/ave-small-test/ave-small-test/jan24-rerun:e67b490

# pass 1; pass 2 is the same with --cpu=4 --memory=16Gi --parallelism=24
# and ,--redo_abnormal appended to --args
gcloud run jobs create jan24-kbm-pass1-e67b490 --image=$IMG --region=us-east4 \
  --tasks=906 --parallelism=100 --max-retries=0 --cpu=1 --memory=4Gi --task-timeout=3000s \
  --add-volume=name=gcs,type=cloud-storage,bucket=ave-small-test \
  --add-volume-mount=volume=gcs,mount-path=/mnt/gcs \
  --args="--experiments=kissat_bfss_mus,--input_dir=/mnt/gcs/jan24_202612/inputs,--output_dir=/mnt/gcs/jan24_202612/results" \
  --execute-now

# summarize and compare
gcloud storage cp -r gs://ave-small-test/jan24_202612/results/kissat_bfss_mus <dir>/
python3 jan_24/summarize.py <dir>/kissat_bfss_mus
python3 jan_24/compare_summaries.py experiments/jan_24/202501/kissat_bfss_mus/summary.txt \
  <dir>/kissat_bfss_mus/summary.txt
```

The region quota (200 vCPU, 400 GiB) limits 16 GiB tasks to 25 in parallel.
