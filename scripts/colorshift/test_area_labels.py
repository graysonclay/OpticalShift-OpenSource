#!/usr/bin/env python3
"""The area labeller (.github/scripts/area_labels.py): which labels a changed file earns, that it only adds, that it
leaves alone a label someone removed, that it stays within its request budget, and that the workflow fits the
other scheduled jobs. No network: the GitHub calls are not run."""
import datetime
import io
import os
import re
import sys
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '.github/scripts'))
import area_labels as al  # noqa: E402

NOW = datetime.datetime(2026, 12, 20, 12, 0, tzinfo=datetime.timezone.utc)
FRESH, STALE = '2026-12-20T11:00:00Z', '2026-12-18T11:00:00Z'


def pr(n=7, updated=FRESH, labels=()):
    return {'number': n, 'updated_at': updated, 'labels': [{'name': x} for x in labels]}


def page(url):
    return int(re.search(r'[?&]page=(\d+)', url).group(1))


class Hub:
    """A stand-in for the GitHub API: open pull requests, their changed files and label events."""

    def __init__(self, *prs):
        self.prs = list(prs)
        self.files = {p['number']: [] for p in prs}
        self.events = {p['number']: [] for p in prs}
        self.added, self.calls, self.fail = {}, [], None

    def __call__(self, method, url, token, data=None):
        path = url.split('/repos/o/r', 1)[1]
        self.calls.append((method, path))
        if self.fail and self.fail in path:
            raise urllib.error.HTTPError(url, 500, 'boom', None, None)
        n = int(re.search(r'/(\d+)/', path).group(1)) if re.search(r'/(\d+)/', path) else None
        if method == 'POST':
            self.added.setdefault(n, []).extend(data['labels'])
            return []
        if path.startswith('/pulls?'):
            return self.prs
        if '/files' in path:
            return self.files[n][(page(path) - 1) * 100:page(path) * 100]
        if '/events' in path:
            return self.events[n] if page(path) == 1 else []
        raise AssertionError(path)


def run(hub, argv=()):
    env = {'GITHUB_TOKEN': 't', 'GITHUB_REPOSITORY': 'o/r'}
    with mock.patch.object(al, 'call', hub), mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
        return al.main(list(argv), now=NOW)


def files(*names):
    return [{'filename': x} for x in names]


class Rules(unittest.TestCase):
    def test_each_path_earns_its_labels(self):
        cases = {
            'app/src/workspace/Workspace.tsx': ['area: app'],
            'app/src/opticalshift/planner.ts': ['area: app', 'area: planner'],
            'app/src/opticalshift/walls.ts': ['area: app', 'area: planner'],
            'app/src/opticalshift/optics.ts': ['area: app', 'area: optics'],
            'app/src/opticalshift/color.ts': ['area: app'],
            'app/README.md': ['area: app', 'area: docs'],
            'research/colorshift/view/make_image_plate.py': ['area: planner'],
            'research/colorshift/view/optics.py': ['area: planner', 'area: optics'],
            'research/colorshift/image/prep_image.py': ['area: planner'],
            'research/colorshift/OPTICS.md': ['area: optics', 'area: docs'],
            'research/colorshift/build_mixed_plate.py': [],
            'scripts/colorshift/view_plate_check.py': ['area: checkers'],
            '.github/workflows/cla.yml': ['area: ci'],
            'README.md': ['area: docs'],
            'LICENSE': [],
            'research/colorshift/viewer.py': [],
        }
        for path, want in cases.items():
            with self.subTest(path=path):
                self.assertEqual(al.areas({path}), want)

    def test_a_rename_counts_under_both_names(self):
        self.assertEqual(al.changed([{'filename': 'docs/x.txt', 'previous_filename': 'scripts/colorshift/x.py'}]),
                         {'docs/x.txt', 'scripts/colorshift/x.py'})

    def test_every_label_has_a_rule_and_the_guide_lists_it(self):
        guide = (ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8')
        self.assertEqual(len(set(al.LABELS)), len(al.RULES))
        for label in al.LABELS:
            self.assertTrue(label.startswith('area: '))
            self.assertTrue(f'`{label}`' in guide, label)


class Labelling(unittest.TestCase):
    def test_it_adds_the_missing_labels_and_keeps_the_others(self):
        hub = Hub(pr(labels=('area: docs', 'bug')))
        hub.files[7] = files('README.md', 'app/src/App.tsx', 'scripts/colorshift/test_x.py')
        self.assertEqual(run(hub), 0)
        self.assertEqual(hub.added, {7: ['area: app', 'area: checkers']})
        self.assertFalse(any(m == 'DELETE' for m, _ in hub.calls))

    def test_nothing_is_written_when_every_label_is_there(self):
        hub = Hub(pr(labels=('area: docs',)))
        hub.files[7] = files('README.md')
        run(hub)
        self.assertEqual(hub.added, {})
        self.assertFalse(any('/events' in p for _, p in hub.calls))

    def test_a_label_someone_removed_is_not_added_back(self):
        hub = Hub(pr())
        hub.files[7] = files('README.md', '.github/x.yml')
        hub.events[7] = [{'event': 'labeled', 'label': {'name': 'area: ci'}}, {'event': 'unlabeled', 'label': {'name': 'area: docs'}}]
        run(hub)
        self.assertEqual(hub.added, {7: ['area: ci']})

    def test_a_dry_run_adds_nothing(self):
        hub = Hub(pr())
        hub.files[7] = files('README.md')
        run(hub, ['--dry-run'])
        self.assertEqual(hub.added, {})

    def test_old_pull_requests_are_not_read(self):
        hub = Hub(pr(7), pr(8, updated=STALE))
        hub.files[7] = hub.files[8] = files('README.md')
        run(hub)
        self.assertEqual(hub.added, {7: ['area: docs']})
        self.assertFalse(any('/pulls/8/' in p for _, p in hub.calls))
        hub = Hub(pr(8, updated=STALE))
        hub.files[8] = files('README.md')
        run(hub, ['--since-hours', '72'])
        self.assertEqual(hub.added, {8: ['area: docs']})

    def test_requests_are_bounded(self):
        hub = Hub(*[pr(n) for n in range(1, 200)])
        for n in hub.files:
            hub.files[n] = files(*[f'app/f{i}.ts' for i in range(1000)])
        run(hub)
        self.assertEqual(len(hub.added), al.MAX_PRS)
        reads = [p for m, p in hub.calls if m == 'GET']
        self.assertLessEqual(len(reads), 1 + al.MAX_PRS * (al.MAX_FILE_PAGES + al.MAX_EVENT_PAGES))

    def test_one_failing_pull_request_does_not_stop_the_run(self):
        hub = Hub(pr(7), pr(8))
        hub.files[7] = hub.files[8] = files('README.md')
        hub.fail = '/pulls/7/files'
        self.assertEqual(run(hub), 1)
        self.assertEqual(hub.added, {8: ['area: docs']})


class RepositoryFiles(unittest.TestCase):
    def test_the_workflow_runs_from_main_on_a_schedule_with_a_narrow_token(self):
        text = (ROOT / '.github/workflows/area-labels.yml').read_text(encoding='utf-8')
        triggers = text.split('\non:\n', 1)[1].split('\npermissions:', 1)[0]
        self.assertEqual(re.findall(r'^  (\w+):', triggers, flags=re.M), ['workflow_dispatch', 'schedule'])
        self.assertNotIn('github.event', text)
        self.assertNotIn('secrets.', text)
        self.assertIn("if: github.repository == 'graysonclay/OpticalShift-OpenSource' && github.ref == 'refs/heads/main'", text)
        job = text.split('\n    permissions:\n', 1)[1].split('\n    steps:', 1)[0]
        self.assertEqual(sorted(job.split()), sorted('contents: read pull-requests: write'.split()))
        self.assertIn('persist-credentials: false', text)
        self.assertIn('python3 .github/scripts/area_labels.py', text)

    def test_scheduled_jobs_do_not_start_in_the_same_minute(self):
        minutes = {}
        for path in sorted((ROOT / '.github/workflows').glob('*.yml')):
            for cron in re.findall(r"cron: '([^']+)'", path.read_text(encoding='utf-8')):
                for m in cron.split()[0].split(','):
                    self.assertNotIn(m, minutes, f'{path.name} and {minutes.get(m)}')
                    minutes[m] = path.name
        self.assertIn('area-labels.yml', minutes.values())
        self.assertIn('cla.yml', minutes.values())


if __name__ == '__main__':
    unittest.main()
