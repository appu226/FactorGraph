# The jan_24 algorithm

A write-up for picking the project back up. It's put together from the code as of commit `a25bfc7`, plus `oct_22/oct_22.pdf` and the result folders under `experiments/`.

## 1. Problem

Input: a QDIMACS file. jan_24 only works on the **innermost existential block** `X`. Every other variable `Y` is treated as free (universal/outer). Goal: compute a CNF over `Y` that is equivalent to, or failing that a sound over-approximation of,

```
∃X . φ(X, Y)
```

where `φ` is the clause matrix. The tool tries to eliminate as many `X` variables as it can. When all of `X` is gone, the problem is "solved".

## 2. Pipeline at a glance

`jan_24/jan_24.py` orchestrates everything by calling separate binaries. It moves state between them only through `.qdimacs` files in `--output_root`.

```
original.qdimacs
      │ copy
      ▼
┌──────────────── PREPROCESS (budget: --preprocess_timeout_seconds, default 600s) ───────────────┐
│  repeat (outer round) while something changed:                                                 │
│     repeat (inner sub-round) while Kissat makes progress:                                      │
│         kissat_preprocess   kissat_input ──► kissat_output     (each call ≤ kissat_timeout)    │
│         progress?  yes → kissat_output becomes kissat_input                                    │
│                    no  → kissat_output becomes bfss_input, leave inner loop                    │
│     if --run_bfss:                                                                             │
│         bfss readCnf        bfss_input ──► bfss_input.noUnary   (≤ bfss_timeout)               │
│         remove_unaries      .noUnary   ──► kissat_input                                        │
└────────────────────────────────────────────────────────────────────────────────────────────────┘
      │ if quantified vars remain
      ▼
innermost_existential (drop outer quantifier lines) ──► factor_graph_input.qdimacs
      │
      ▼
oct_22 binary  (budget: --factor_graph_timeout_seconds, default 1200s)
   1. over-approximate ∃X φ   — factor graph (BDD message passing)   if --run_factor_graph
                               — ApproxVarElim (resolution, depth 3) otherwise
   2. tighten with MUST       — MUS enumeration                     if --run_mus_tool
      │
      ▼
factor_graph_output.qdimacs   (final answer; preprocessing result is copied here if it already solved the problem)
```

"Progress" means the actual number of variables, quantified variables, or clauses went down. `PreprocessorProgress.checkProgress` measures this with `diagnostics()` from `libcheck_progress.so`, loaded via ctypes. If any of those counts *increases*, it raises an error: that's a sanity check on every stage. The run also stops early if a stage returns non-zero, times out, or leaves 0 quantified vars.

## 3. Stages in detail

### 3.1 Kissat elimination: `jan_24/kissat_preprocess.cpp`

- Uses a fork of Kissat (`appu226/kissat`, branch `cav_2024`) that exposes `kissat_eliminate_variables(solver, idx_array, n)`. This runs Kissat's bounded variable elimination (and its other simplifications) restricted to the given variables.
- Loads all clauses. The variables to eliminate come from the last `e` line read, which is the innermost block.
- Afterwards it dumps the simplified CNF (`kissat_dump_cnf`). Every quantified var that still appears goes on one `e` line. *Every other variable 1..n* goes on one outer `a` line, so the output is always a flat 2-level `∀Y ∃X` file.
- If Kissat returns 20 (UNSAT), it writes the single empty clause.
- This step is exact: eliminating is equivalence-preserving for `∃X`. It runs repeatedly because one elimination pass often enables another.

### 3.2 BFSS: external `readCnf`, then `jan_24/remove_unaries.cpp`

- BFSS ("Blazingly Fast Skolem function Synthesis", Akshay et al., CAV'18) is used only for its preprocessing, which detects and removes existential variables. It runs in `output_root`, on `*_bfss_input.qdimacs`, and writes `*_bfss_input.qdimacs.noUnary`.
- `remove_unaries` then collects all unit clauses, uses them to simplify the other clauses (removing satisfied clauses and false literals), drops the units, and writes the result as the next `kissat_input`.

### 3.3 Hand-off: `jan_24/innermost_existential.cpp`

This copies the clauses and keeps only the innermost `e` line. With `--addUniversalQuantifier 1` it also emits an `a` line containing every non-existential variable. Before the factor graph it runs with that flag set to `0`, so oct_22 sees a single `∃X` quantifier, which it requires (`assert` in `createFactorGraph`).

### 3.4 oct_22: factor graph + MUST (`oct_22/main.cpp`, `oct_22/oct_22_lib.cpp`)

The full theory is in `oct_22/oct_22.pdf`. The short version follows.

**Step A: over-approximation `φ'(Y)`.**
- *Factor graph path* (`--runFg 1`): each clause becomes a BDD (CUDD). Factors and variables are then greedily merged (`blif_solve::merge`), bounded by `--largestSupportSet` (jan_24 default 20) and `--largestBddSize` (default 100), and a quantified variable is never merged with a non-quantified one. The result is a factor graph (`factor_graph/fgpp`). Messages are passed until convergence. The messages coming into the non-quantified variables form a conjunction of BDDs that over-approximates `∃X φ`. That conjunction is Tseitin-encoded to CNF. If any message is constant 0, the answer is UNSAT and the program exits early.
- *ApproxVarElim path* (`--runFg 0`): `oct_22::approxVarElim` runs `ApproxVarElim` (§4) with clause-tree size 3. It collects resolvents that are free of `X` and uses them as `φ'`. This is what the `202501/approx_var_elim` experiment exercised.

**Step B: tightening with MUSes.** `φ'` is exact unless some assignment `a_Y` satisfies `φ'` while `φ(X, a_Y)` is UNSAT. The key facts from the PDF:

1. Let `ψ(X) = φ \ Y`, i.e. every clause with its `Y` literals deleted. Then `φ(X, a_Y)` is UNSAT **iff** `a_Y` "generates" (keeps alive) every clause of some MUS of `ψ` (Thm 3.2).
2. Clause `C` survives `a_Y` iff `a_Y` agrees with `π(C) = ¬(C \ X)`, the negation of its `Y` part. So the assignments that generate an MUS `μ` are `Γ(μ) = ∧ π(C)` over the clauses `C` of `μ`.
3. A dummy marker var `m_i` is added to each clause, along with the unit `¬m_i`. That keeps clauses of `ψ` distinct, so each clause of `ψ` maps back to exactly one original clause.
4. An MUS is generatable iff no two of its original clauses have opposite `Y` literals (Thm 7.2). So every such inconsistent pair is marked "explored" in MUST up front, and MUST then only enumerates generatable MUSes.
5. For each MUS found: take `a_Y = Γ(μ)`. If it is consistent with the current `φ'`, add the blocking clause `¬a_Y` to `φ'`. If not, mark the corresponding clause sets explored (the cross-product trick in Alg. 8.3/8.4), and `--minimalizeAssignments` shrinks `a_Y` first.

Once MUST has explored everything, `φ'` is exact. If it times out, `φ'` is still a sound over-approximation. The pseudocode is in `oct_22/algo.txt`. The MUST integration (`createMustMaster`, `Oct22MucCallback`) uses the patched copy under `mustool/`.

## 4. ApproxVarElim and AVE2 (the most recent work)

Both are resolution-based over-approximators. They search for resolvents that contain no `X` variable and return the set of such resolvents. Any such set is implied by `∃X φ`, so the result is sound but usually incomplete.

- **AVE** (`oct_22/approx_var_elim.{h,cpp}`, binary `ave_main`): grows a "seed" clause by resolving against clauses that flip exactly one quantified literal (`isResolvable`). A clause list is maintained incrementally, and the search is bounded by `maxClauseTreeSize` plus a timeout.
- **AVE2** (`oct_22/ave2.{h,cpp}`, binary `ave2_main`): a simpler recursive `growSeed`. For each eliminable literal `L` in the seed, it resolves with every clause containing `¬L` and recurses with depth−1. When a resolvent reintroduces a literal that was eliminated earlier, it tries a "level-2" step: it re-resolves using the clause that eliminated that literal before (tracked in `literalToResolverMap`).

`jan_24/ave_runner.py` and `jan_24/run_ave_small_resume.py` run these in bulk. The second is resumable and Cloud-Run-friendly: `CLOUD_RUN_TASK_INDEX = 2*case + alg`.

## 5. Running it

```bash
# single case
python3 jan_24/jan_24.py --test_case_path X.qdimacs --output_root out/ \
    --factor_graph_bin build/out --bfss_bin <bfss>/bin --verbosity INFO

# bulk (see experiments/jan_24/202501/*/command.txt for the exact invocations used)
python3 jan_24/run_experiment.py --input_folder ../all_test_cases --output_folder <dir> \
    --num_processes 20 ... full_list
python3 jan_24/summarize.py ...     # builds the summary.txt tables
```

Test lists: `jan_24/smoke_list`, `jan_24/test_list`, `jan_24/small_list`, `jan_24/full_list` (~900 cases).
Intermediate files per case: `<name>_original`, `_kissat_input`, `_kissat_output`, `_bfss_input`, `_bfss_input.qdimacs.noUnary`, `_factor_graph_input`, `_factor_graph_output` (all `.qdimacs`).

## 6. Where the results stand

| Experiment (folder under `experiments/`) | Config | Outcome |
|---|---|---|
| `jan_24/202501/kissat_results` | Kissat only, 1800s | 124 / 906 solved by preprocessing |
| `jan_24/202501/kissat_bfss_mus` | Kissat+BFSS 300s, MUST only (no FG), 1500s | 126 solved by preprocessing; **737 MUS timed out**, mostly after 0 rounds; 35 MUS finished |
| `jan_24/202501/approx_var_elim` | Kissat+BFSS, then AVE (depth 3) + MUST | 126 solved; 595 MUS timeout, 142 AVE/FG timeout |
| `jan_24/kissat_bfss_ave/ave_exact` | AVE on Kissat outputs, size 5, 900s | 779 / 780 produced **0 clauses** |
| `ave/small_scale_20261004` | AVE vs AVE2, 25 smallest cases, size 10, 2h | Every output was empty ("true"); AVE finished 5/25 and is visibly exponential; AVE2 finished 0/25 |
| `jan_24/202405` | earlier FG+MUS vs CAQE / Manthan / egpql comparison | see `compare.ods` |

The short version: Kissat + BFSS preprocessing solves about 14% of the corpus. On almost everything left, the MUST stage times out before it finds a single MUS, and the AVE approximations have so far produced only trivial results.

## 7. Open threads / things to check first

1. **AVE2 needs a rerun.** The 2h benchmark found that `Ave2::growSeed` never stopped at depth 0, so recursion was bounded only by the timeout. That is fixed in `a25bfc7` (the `if (0 == searchDepth) return;` in `oct_22/ave2.cpp`), but nothing has been rerun since.
2. **Timeouts look like successes.** AVE/AVE2 write whatever they have when they time out, and the exit code is still 0. The 20260912 "24/25 completed" numbers are probably silent timeouts. Adding a distinct exit code or log field was suggested and is not done yet.
3. **oct_22 output on kill.** `jan_24.py` kills oct_22 when it times out, and `writeResult` only runs at the end, so `_factor_graph_output.qdimacs` may be missing or stale for timed-out cases. Check whether `musResultFile` gives an incremental result to fall back on.
4. **`remove_unaries` looks questionable.** (a) It drops unit clauses on *all* variables, including free `Y` ones, without writing them back, which would make the formula weaker than intended. Check what BFSS's `.noUnary` output really contains before trusting this step. (b) `m_clauses` is never inserted into, so duplicate clauses are never removed, and the header count (deduped by `ClauseCounter`) can disagree with the clauses actually written. (c) Two conflicting units throw instead of producing UNSAT.
5. `bfss_input_equals_kissat_output` is exported from `libcheck_progress.so` but no longer used by `jan_24.py`. The progress check replaced it.
6. `jan_24.py` still has `#TODO: check return code at every stage`: return codes of `innermost_existential`, `remove_unaries` and oct_22 are ignored.
7. README §Setup and §Experimental results are still empty.
