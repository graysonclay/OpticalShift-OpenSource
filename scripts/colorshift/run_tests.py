#!/usr/bin/env python3
"""Run the whole test suite on every CPU core: the tests `python -m unittest discover` finds, in several processes.

Each test file runs in a process of its own, and the slow tests named in SLOW run one to a process, so no process
holds up the rest. Every process runs to its end whatever another one does, and its full output is printed when it
finishes. The run passes only when every process did and the number of tests run is the number found.

usage: python scripts/colorshift/run_tests.py [--jobs N]"""
import argparse
import os
import re
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
# What to start first, slowest first. A test whose name starts with an entry that has a dot gets its own process; an
# entry without one is a whole file. This only sets how the work is shared out: a test not named here still runs.
SLOW = ('test_app_golden.CurrentCases.test_b_split_tilt',
        'test_view_plate.StubSliceTests.test_slice_matches',
        'test_leak_guard',
        'test_view_plate.StubSliceTests.test_a_slice_missing_the_cap_tops',
        'test_app_golden.CurrentCases.test_',
        'test_bench',
        'test_post_gate',
        'test_slice_checkers.SliceCheckerTests.test_',
        'test_view_plate',
        'test_sheet_walls')


def tests_in(suite):
    for t in suite:
        if isinstance(t, unittest.TestSuite):
            yield from tests_in(t)
        else:
            yield t


def find(start):
    """The name of every test under `start`. A file that cannot be imported counts as one test, named after it."""
    found = unittest.TestLoader().discover(str(start), 'test_*.py')
    return [t._testMethodName if type(t).__module__ == 'unittest.loader' else t.id() for t in tests_in(found)]


def units(names):
    """The tests of each process, as [(label, [test names])], in the order to start them."""
    out = {}
    for name in names:
        alone = any('.' in s and name.startswith(s) for s in SLOW)
        out.setdefault(name if alone else name.split('.')[0], []).append(name)
    rank = {label: next((i for i, s in enumerate(SLOW) if label.startswith(s)), len(SLOW)) for label in out}
    return sorted(out.items(), key=lambda unit: rank[unit[0]])


def run_unit(start, names):
    """(exit code, output, tests run, seconds) of one process."""
    t = time.perf_counter()
    p = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--start', str(start), '--unit', *names],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    ran = re.findall(rb'^Ran (\d+) tests? in ', p.stdout, flags=re.M)
    return p.returncode, p.stdout, int(ran[-1]) if ran else 0, time.perf_counter() - t


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--jobs', type=int, default=os.cpu_count() or 1, help='processes at a time (default: one per core)')
    ap.add_argument('--start', type=Path, default=HERE, help='the folder the tests are in')
    ap.add_argument('--unit', nargs='+', help=argparse.SUPPRESS)        # the tests of one process, set by run_unit
    a = ap.parse_args(argv)
    if str(a.start) not in sys.path:
        sys.path.insert(0, str(a.start))
    if a.unit:
        unittest.main(module=None, argv=['run_tests.py', '-v', *a.unit])        # exits
    begun = time.perf_counter()
    names = find(a.start)
    if not names:
        print(f'no tests in {a.start}')
        return 1
    ran, failed, seconds = 0, [], []
    with ThreadPoolExecutor(max(a.jobs, 1)) as pool:
        jobs = {pool.submit(run_unit, a.start, tests): (label, tests) for label, tests in units(names)}
        for job in as_completed(jobs):
            label, tests = jobs[job]
            code, output, n, took = job.result()
            ran += n
            seconds.append((took, label))
            if code or n != len(tests):
                failed.append((label, f'exit code {code}, ran {n} of {len(tests)} tests', output))
            print(f'===== {label} ({took:.1f} s)', flush=True)
            sys.stdout.buffer.write(output)
            sys.stdout.buffer.flush()
    print('\nSlowest:')
    for took, label in sorted(seconds, reverse=True)[:10]:
        print(f'{took:7.1f} s  {label}')
    for label, why, output in failed:       # once more at the end, where a reader looks first
        print(f'\n===== FAILED: {label} ({why})', flush=True)
        sys.stdout.buffer.write(output)
        sys.stdout.buffer.flush()
    print(f'\nRan {ran} of {len(names)} tests in {time.perf_counter() - begun:.1f} s, {a.jobs} processes at a time')
    print('FAILED: ' + ', '.join(label for label, _, _ in failed) if failed else 'OK')
    return 1 if failed or ran != len(names) else 0


if __name__ == '__main__':
    sys.exit(main())
