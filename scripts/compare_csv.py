"""Compare two snapshot CSVs (or chunk sets): exit 0 when same rows/values.

usage: python scripts/compare_csv.py A.csv B.csv [--tol 1e-9]
Fast path is a byte compare; otherwise cells are compared one by one, numeric
cells within --tol (relative), everything else exactly.
"""
import argparse
import csv
import sys


def numeric(a, b, tol):
    try:
        x, y = float(a), float(b)
    except ValueError:
        return False
    return x == y or abs(x - y) <= tol * max(abs(x), abs(y))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--tol", type=float, default=1e-9)
    args = ap.parse_args()
    with open(args.a, "rb") as fa, open(args.b, "rb") as fb:
        same = True
        while True:
            ca, cb = fa.read(1 << 20), fb.read(1 << 20)
            if ca != cb:
                same = False
                break
            if not ca:
                break
    if same:
        print("IDENTICAL (byte for byte)")
        return 0
    rows = bad = 0
    with open(args.a, newline="") as fa, open(args.b, newline="") as fb:
        for ra, rb in zip(csv.reader(fa), csv.reader(fb)):
            rows += 1
            if len(ra) != len(rb) or any(x != y and not numeric(x, y, args.tol) for x, y in zip(ra, rb)):
                bad += 1
                if bad <= 5:
                    print("row", rows, "differs")
    print(f"{rows} rows compared, {bad} differ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
