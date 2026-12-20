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

"""Regression tests for the jan_24 preprocessing binaries.

Covers `kissat_preprocess` (and, through it, `kissat_dump_cnf` in the kissat
fork) and `remove_unaries`.  Every output is checked to be *equivalent* to
∃E φ, where E is the innermost existential block of the input, by brute force
over all assignments, so the tests do not depend on clause order or on
which equivalent CNF the tools happen to produce.

Usage:
    python3 test/test_jan_24_preprocess.py --bin-dir build/out/jan_24 [--bfss-bin <bfss>/bin] [unittest args]

The bin dir can also be given via the JAN24_BIN_DIR environment variable, and
the optional BFSS bin dir via BFSS_BIN.  Tests that need BFSS are skipped
without it.
"""

from __future__ import annotations

import argparse
import itertools
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

BIN_DIR = os.environ.get("JAN24_BIN_DIR", "")
BFSS_BIN = os.environ.get("BFSS_BIN", "")
DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "jan_24")


# ---------------------------------------------------------------------------
# QDimacs helpers
# ---------------------------------------------------------------------------

class Qdimacs:
    def __init__(self, header_vars: int, header_clauses: int, existentials: set[int],
                 clauses: list[list[int]]):
        self.header_vars = header_vars
        self.header_clauses = header_clauses
        self.existentials = existentials  # innermost 'e' block
        self.clauses = clauses

    @staticmethod
    def parse_text(text: str) -> "Qdimacs":
        n = hc = 0
        e: set[int] = set()
        clauses: list[list[int]] = []
        for line in text.splitlines():
            t = line.split()
            if not t or t[0] == 'c' or line.startswith('//'):
                continue
            if t[0] == 'p':
                n, hc = int(t[2]), int(t[3])
            elif t[0] == 'e':
                e = {int(x) for x in t[1:] if x != '0'}
            elif t[0] == 'a':
                continue
            else:
                lits = [int(x) for x in t]
                assert lits[-1] == 0, f"clause line not terminated by 0: {line!r}"
                clauses.append(lits[:-1])
        return Qdimacs(n, hc, e, clauses)

    @staticmethod
    def parse(path: str) -> "Qdimacs":
        with open(path) as f:
            return Qdimacs.parse_text(f.read())


def make_qdimacs(num_vars: int, universals: list[int], existentials: list[int],
                 clauses: list[list[int]]) -> str:
    s = f"p cnf {num_vars} {len(clauses)}\n"
    if universals:
        s += "a " + " ".join(map(str, universals)) + " 0\n"
    s += "e " + " ".join(map(str, existentials)) + " 0\n"
    for c in clauses:
        s += " ".join(map(str, c)) + " 0\n"
    return s


def _satisfies(clauses: list[list[int]], asg: dict[int, bool]) -> bool:
    return all(any(asg[abs(l)] == (l > 0) for l in c) for c in clauses)


def _exists(clauses: list[list[int]], ex: list[int], asg: dict[int, bool]) -> bool:
    for bits in itertools.product((False, True), repeat=len(ex)):
        a = dict(asg)
        a.update(zip(ex, bits))
        if _satisfies(clauses, a):
            return True
    return False


def counterexample(inp: Qdimacs, out: Qdimacs) -> dict[int, bool] | None:
    """Return a free-variable assignment on which ∃E_in inp and ∃E_out out differ,
    or None if they are equivalent.  E_in vars must not occur free in out."""
    n = inp.header_vars
    free = [v for v in range(1, n + 1) if v not in inp.existentials]
    ex_in = sorted(inp.existentials)
    ex_out = sorted(out.existentials)
    leaked = {abs(l) for c in out.clauses for l in c} & (inp.existentials - out.existentials)
    if leaked:
        raise AssertionError(f"existential vars {sorted(leaked)} occur free in the output")
    for bits in itertools.product((False, True), repeat=len(free)):
        asg = dict(zip(free, bits))
        out_asg = {v: b for v, b in asg.items() if v not in out.existentials}
        if _exists(inp.clauses, ex_in, asg) != _exists(out.clauses, ex_out, out_asg):
            return asg
    return None


def random_qdimacs(seed: int, large: bool = False) -> str:
    r = random.Random(seed)
    nf, nx = (r.randint(2, 6), r.randint(3, 8)) if large else (r.randint(1, 5), r.randint(1, 5))
    n = nf + nx
    vs = list(range(1, n + 1))
    r.shuffle(vs)
    free, ex = sorted(vs[:nf]), sorted(vs[nf:])
    clauses = []
    for _ in range(r.randint(8, 40) if large else r.randint(1, 10)):
        k = min(r.choice([1, 1, 2, 2, 2, 3, 3, 4]), n)
        clauses.append([v if r.random() < .5 else -v for v in r.sample(range(1, n + 1), k)])
    return make_qdimacs(n, free, ex, clauses)


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class ToolTestCase(unittest.TestCase):
    def setUp(self):
        if not BIN_DIR:
            self.fail("bin dir not set: pass --bin-dir or set JAN24_BIN_DIR")
        self.tmp = tempfile.mkdtemp(prefix="jan24_test_")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name: str, text: str) -> str:
        path = os.path.join(self.tmp, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def run_tool(self, args: list[str]) -> subprocess.CompletedProcess:
        return subprocess.run(args, capture_output=True, text=True, timeout=120)

    def assert_well_formed(self, out: Qdimacs, what: str = ""):
        self.assertEqual(out.header_clauses, len(out.clauses),
                         f"{what}: header clause count does not match the clauses written")
        for c in out.clauses:
            for l in c:
                self.assertTrue(0 < abs(l) <= out.header_vars,
                                f"{what}: literal {l} out of range 1..{out.header_vars}")

    def assert_equivalent(self, inp_text: str, out_path: str, what: str = ""):
        inp = Qdimacs.parse_text(inp_text)
        out = Qdimacs.parse(out_path)
        self.assert_well_formed(out, what)
        cex = counterexample(inp, out)
        if cex is not None:
            with open(out_path) as f:
                self.fail(f"{what}: output not equivalent to ∃E φ, differs at {cex}\n"
                          f"--- input\n{inp_text}--- output\n{f.read()}")


# ---------------------------------------------------------------------------
# kissat_preprocess (and kissat_dump_cnf)
# ---------------------------------------------------------------------------

class KissatPreprocessTest(ToolTestCase):

    def preprocess(self, text: str, name: str = "in") -> str:
        inp = self.write(name + ".qdimacs", text)
        out = os.path.join(self.tmp, name + ".out.qdimacs")
        r = self.run_tool([os.path.join(BIN_DIR, "kissat_preprocess"),
                           "--inputFile", inp, "--outputFile", out, "--verbosity", "QUIET"])
        self.assertEqual(r.returncode, 0, r.stderr)
        return out

    def check(self, text: str, what: str) -> Qdimacs:
        out = self.preprocess(text)
        self.assert_equivalent(text, out, what)
        return Qdimacs.parse(out)

    def test_unit_on_free_var_is_kept(self):
        # ∃x2,x3 (y1)(-y1 x2 x3)(x2 -x3) = (y1); used to come out as FALSE
        out = self.check(make_qdimacs(3, [1], [2, 3], [[1], [-1, 2, 3], [2, -3]]), "free unit")
        self.assertIn([1], out.clauses)

    def test_unit_kept_alongside_other_clauses(self):
        # ∃x4 (y1)(y2 y3 x4)(y2 -x4) = (y1)(y2 y3); the unit used to be dropped
        out = self.check(make_qdimacs(4, [1, 2, 3], [4], [[1], [2, 3, 4], [2, -4]]),
                         "unit plus clause")
        self.assertIn([1], out.clauses)

    def test_negative_unit_only(self):
        self.check(make_qdimacs(3, [1, 2], [3], [[-1], [1, 2, 3]]), "negative unit")

    def test_true_result_is_not_false(self):
        # ∃x (x y) = TRUE; used to be written as the empty clause (FALSE)
        out = self.check(make_qdimacs(2, [1], [2], [[2, 1]]), "TRUE result")
        self.assertEqual(out.clauses, [])
        self.assertEqual(out.existentials, set())

    def test_resolvent_survives(self):
        self.check(make_qdimacs(4, [1, 2, 3], [4], [[4, 1, 2], [-4, 3]]), "resolvent")

    def test_clauses_with_fixed_literals_are_simplified(self):
        # -x5 is fixed; kissat used to leave x5 in other clauses, and dropping
        # its unit then lost information (found by fuzzing, seed 175)
        self.check(make_qdimacs(6, [2, 3, 4, 6], [1, 5],
                                [[-4, -1, -3, -6], [4, -5], [5, 2, -4], [-5], [6], [6],
                                 [-4, 3, -5], [1, 4, 3]]), "fixed literal in clauses")

    def test_unsat_gives_empty_clause(self):
        out = self.check(make_qdimacs(2, [1], [2], [[1], [-1, 2], [-2]]), "UNSAT")
        self.assertIn([], out.clauses)

    def test_tic_tac_toe_is_true(self):
        # Exact answer is TRUE (checked with a SAT solver for both values of the
        # single free var 175).  The old dump wrote 267 clauses with 127
        # quantified vars still present.
        with open(os.path.join(DATA_DIR, "tic_tac_toe.qdimacs")) as f:
            text = f.read()
        out = Qdimacs.parse(self.preprocess(text))
        self.assert_well_formed(out, "tic_tac_toe")
        self.assertEqual(out.clauses, [])
        self.assertEqual(out.existentials, set())

    def test_random_small(self):
        for seed in range(400):
            with self.subTest(seed=seed):
                self.check(random_qdimacs(seed), f"seed {seed}")

    def test_random_large(self):
        for seed in range(100000, 100150):
            with self.subTest(seed=seed):
                self.check(random_qdimacs(seed, large=True), f"seed {seed}")


# ---------------------------------------------------------------------------
# remove_unaries
# ---------------------------------------------------------------------------

class RemoveUnariesTest(ToolTestCase):

    def remove_unaries(self, text: str, existentials_from: str | None = None) -> str:
        inp = self.write("in.qdimacs.noUnary", text)
        out = os.path.join(self.tmp, "out.qdimacs")
        args = [os.path.join(BIN_DIR, "remove_unaries"), "--inputFile", inp, "--outputFile", out]
        if existentials_from is not None:
            args += ["--existentialsFrom", self.write("orig.qdimacs", existentials_from)]
        r = self.run_tool(args)  # note: no --verbosity, it must be optional
        self.assertEqual(r.returncode, 0, r.stderr)
        return out

    def check(self, text: str, what: str) -> Qdimacs:
        out = self.remove_unaries(text)
        self.assert_equivalent(text, out, what)
        return Qdimacs.parse(out)

    def test_unit_on_free_var_is_kept(self):
        out = self.check(make_qdimacs(4, [1, 2], [4], [[-3], [4], [1, 2]]), "free unit")
        self.assertIn([-3], out.clauses)

    def test_unit_on_existential_is_dropped(self):
        out = self.check(make_qdimacs(3, [1, 2], [3], [[3], [1, 2, -3], [1, 3]]),
                         "existential unit")
        self.assertNotIn([3], out.clauses)

    def test_existentials_from_other_file(self):
        # BFSS output: var 3 was existential but BFSS removed it from the 'e'
        # line because it is a constant.  Without --existentialsFrom its unit
        # would be kept as if 3 were free.
        bfss_input = make_qdimacs(3, [1, 2], [3], [[1, 2], [1, -2], [2, 3, -1]])
        bfss_output = "// Generated using findDep.cpp \np cnf 3 2\na 2 0\ne 0\n1 0 \n3 0 \n"
        out = Qdimacs.parse(self.remove_unaries(bfss_output, existentials_from=bfss_input))
        self.assertEqual(out.clauses, [[1]])
        self.assertIsNone(counterexample(Qdimacs.parse_text(bfss_input), out))

    def test_duplicates_removed_and_header_correct(self):
        # after applying -3, (1 2 3) and (1 2) are the same clause
        out = self.check(make_qdimacs(4, [1, 2, 3], [4], [[-3], [1, 2, 3], [1, 2], [1, 2, 4]]),
                         "dedup")
        self.assertEqual(sorted(map(sorted, out.clauses)), [[-3], [1, 2], [1, 2, 4]])

    def test_conflicting_units_give_unsat(self):
        out = self.check(make_qdimacs(2, [1], [2], [[1], [-1], [1, 2]]), "conflict")
        self.assertEqual(out.clauses, [[]])

    def test_clause_falsified_by_units_gives_unsat(self):
        out = self.check(make_qdimacs(3, [2, 3], [1], [[2], [-3], [-1], [1, 3]]), "falsified")
        self.assertEqual(out.clauses, [[]])

    def test_only_units(self):
        out = self.check(make_qdimacs(3, [1, 2], [3], [[1], [-2], [3]]), "only units")
        self.assertEqual(sorted(out.clauses), [[-2], [1]])

    def test_random_small(self):
        for seed in range(400):
            with self.subTest(seed=seed):
                self.check(random_qdimacs(seed), f"seed {seed}")

    def test_random_large(self):
        for seed in range(100000, 100150):
            with self.subTest(seed=seed):
                self.check(random_qdimacs(seed, large=True), f"seed {seed}")


# ---------------------------------------------------------------------------
# BFSS readCnf -> remove_unaries, as run by jan_24.py (optional)
# ---------------------------------------------------------------------------

class BfssChainTest(ToolTestCase):

    def setUp(self):
        if not BFSS_BIN:
            self.skipTest("BFSS bin dir not given (--bfss-bin / BFSS_BIN)")
        super().setUp()

    def test_random_chain(self):
        tested = 0
        for seed in range(500000, 500060):
            text = random_qdimacs(seed)
            inp = self.write("case_bfss_input.qdimacs", text)
            no_unary = inp + ".noUnary"
            if os.path.exists(no_unary):
                os.remove(no_unary)
            try:
                rc = subprocess.run([os.path.join(BFSS_BIN, "readCnf"), os.path.basename(inp)],
                                    cwd=self.tmp, capture_output=True, timeout=2).returncode
            except subprocess.TimeoutExpired:
                continue
            if rc != 0:
                continue  # BFSS crashes on some inputs; jan_24.py discards those runs
            out = os.path.join(self.tmp, "out.qdimacs")
            r = self.run_tool([os.path.join(BIN_DIR, "remove_unaries"), "--inputFile", no_unary,
                               "--outputFile", out, "--existentialsFrom", inp])
            with self.subTest(seed=seed):
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assert_equivalent(text, out, f"seed {seed}")
            tested += 1
        self.assertGreater(tested, 10, "BFSS failed on too many inputs to test anything")


def main():
    global BIN_DIR, BFSS_BIN
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--bin-dir", default=BIN_DIR)
    ap.add_argument("--bfss-bin", default=BFSS_BIN)
    args, rest = ap.parse_known_args()
    BIN_DIR, BFSS_BIN = args.bin_dir, args.bfss_bin
    unittest.main(argv=[sys.argv[0]] + rest)


if __name__ == "__main__":
    main()
