"""run_tests.py runs every test once and cannot pass when a test fails, a process dies or a file does not load."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_tests as rt  # noqa: E402

GOOD = 'import unittest\nclass A(unittest.TestCase):\n    def test_one(self): pass\n    def test_two(self): pass\n'


class RunnerTests(unittest.TestCase):
    def run_on(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in files.items():
                (Path(tmp) / name).write_text(text, encoding='utf-8')
            p = subprocess.run([sys.executable, str(rt.HERE / 'run_tests.py'), '--start', tmp, '--jobs', '2'],
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode, p.stdout.decode('utf-8', 'replace')

    def test_passing_files_pass_with_every_test_counted(self):
        code, out = self.run_on({'test_a.py': GOOD, 'test_b.py': GOOD})
        self.assertEqual(code, 0, out)
        self.assertIn('Ran 4 of 4 tests', out)

    def test_a_failing_test_fails_the_run_and_the_other_files_still_run(self):
        code, out = self.run_on({'test_a.py': GOOD.replace('test_one(self): pass', "test_one(self): self.fail('boom')"),
                                 'test_b.py': GOOD})
        self.assertEqual(code, 1, out)
        self.assertIn('AssertionError: boom', out)
        self.assertIn('Ran 4 of 4 tests', out)
        self.assertIn('FAILED: test_a', out)

    def test_a_process_that_ends_early_fails_the_run_even_with_exit_code_0(self):
        code, out = self.run_on({'test_a.py': 'import os\n' + GOOD.replace('test_two(self): pass', 'test_two(self): os._exit(0)'),
                                 'test_b.py': GOOD})
        self.assertEqual(code, 1, out)
        self.assertIn('ran 0 of 2 tests', out)

    def test_a_file_that_does_not_load_fails_the_run(self):
        code, out = self.run_on({'test_a.py': 'import no_such_module_here\n', 'test_b.py': GOOD})
        self.assertEqual(code, 1, out)
        self.assertIn('no_such_module_here', out)

    def test_a_folder_without_tests_fails(self):
        self.assertEqual(self.run_on({})[0], 1)

    def test_every_test_of_this_suite_is_in_exactly_one_process(self):
        names = rt.find(rt.HERE)
        shared = [name for _, tests in rt.units(names) for name in tests]
        self.assertEqual(sorted(shared), sorted(names))
        self.assertEqual(len(set(names)), len(names))

    def test_every_slow_entry_names_a_test(self):
        names = rt.find(rt.HERE)
        for entry in rt.SLOW:
            self.assertTrue(any(name.startswith(entry) for name in names), entry)


if __name__ == '__main__':
    unittest.main()
