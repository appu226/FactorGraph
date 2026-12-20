"""Compare two summary.txt files written by summarize.py.

Usage: python3 jan_24/compare_summaries.py OLD/summary.txt NEW/summary.txt

Prints the count of each status in both runs, a transition matrix
(old status -> new status), and the cases whose status changed.
"""

import collections
import sys


def read_summary(path: str) -> dict[str, dict[str, str]]:
    with open(path) as f:
        lines = [l.rstrip("\n") for l in f if l.strip()]
    headers = [h.strip() for h in lines[0].split("|")]
    rows = {}
    for line in lines[1:]:
        cells = [c.strip() for c in line.split("|")]
        row = dict(zip(headers, cells))
        rows[row["Name"]] = row
    return rows


def short_status(row: dict[str, str]) -> str:
    status = row["Status"]
    if status == "MUS timed out":
        rounds = row["MUS Status"].split("after ")[-1]
        return "MUS timed out, 0 rounds" if rounds.startswith("0 ") else "MUS timed out, >0 rounds"
    return status


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 1
    old, new = read_summary(argv[0]), read_summary(argv[1])
    names = sorted(set(old) | set(new))
    missing = {"(missing)": "(missing)"}

    def st(rows, name):
        return short_status(rows[name]) if name in rows else "(missing)"

    old_counts = collections.Counter(st(old, n) for n in names)
    new_counts = collections.Counter(st(new, n) for n in names)
    statuses = sorted(set(old_counts) | set(new_counts), key=lambda s: -(old_counts[s] + new_counts[s]))
    width = max(len(s) for s in statuses)
    print(f"{'Status':<{width}} | {'old':>5} | {'new':>5}")
    for s in statuses:
        print(f"{s:<{width}} | {old_counts[s]:>5} | {new_counts[s]:>5}")
    print(f"{'total':<{width}} | {sum(old_counts.values()):>5} | {sum(new_counts.values()):>5}")

    print("\nTransitions (old -> new), changed only:")
    transitions = collections.Counter((st(old, n), st(new, n)) for n in names)
    for (a, b), c in sorted(transitions.items(), key=lambda t: -t[1]):
        if a != b:
            print(f"  {c:>4}  {a}  ->  {b}")

    print("\nChanged cases:")
    for n in names:
        a, b = st(old, n), st(new, n)
        if a != b:
            print(f"  {n}: {a} -> {b}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
