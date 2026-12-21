#!/usr/bin/env python3
"""The CLA check (.github/scripts/cla_check.py): who has to agree, what counts as agreeing, the status it sets, and
that the workflow, CLA.md and the contributing guide still fit it. No network: the GitHub calls are not run."""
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
import cla_check as cc  # noqa: E402

SHA = 'a' * 40


def pr(**kw):
    base = {'number': 7, 'head': {'sha': SHA}, 'user': {'login': 'ada'}, 'author_association': 'CONTRIBUTOR'}
    return {**base, **kw}


def commit(login='ada', sha='0123456789abcdef'):
    return {'sha': sha, 'author': {'login': login} if login else None, 'commit': {'author': {'email': 'x@example.org'}}}


def comment(login, body=cc.SIGN, id=1):
    return {'id': id, 'user': {'login': login}, 'body': body, 'created_at': '2026-12-01T00:00:00Z',
            'updated_at': '2026-12-01T00:00:00Z'}


def page(url):
    return int(re.search(r'[?&]page=(\d+)', url).group(1))


class Hub:
    """A stand-in for the GitHub API: pull requests, their commits and comments, and the statuses set."""

    def __init__(self, *prs):
        self.prs = {p['number']: p for p in prs}
        self.commits = {n: [commit()] for n in self.prs}
        self.comments = {n: [] for n in self.prs}
        self.statuses = {}                      # sha: [status, newest last]
        self.calls, self.fail = [], None

    def __call__(self, method, url, token, data=None):
        path = url.split('/repos/o/r', 1)[1]
        self.calls.append((method, path))
        if self.fail and self.fail in path:
            raise urllib.error.HTTPError(url, 500, 'boom', None, None)
        n = int(re.search(r'/(\d+)', path).group(1)) if re.search(r'/(\d+)/', path) else None
        if method == 'POST':
            self.statuses.setdefault(path.split('/statuses/')[1], []).append(data)
            return {}
        if path.startswith('/pulls?'):
            return list(self.prs.values()) if page(path) == 1 else []
        if '/status?' in path:
            sha = path.split('/commits/')[1].split('/')[0]
            return {'statuses': list(reversed(self.statuses.get(sha, [])))}
        if '/commits' in path:
            return self.commits[n][(page(path) - 1) * 100:page(path) * 100]
        if '/comments' in path:
            return self.comments[n] if page(path) == 1 else []
        raise AssertionError(path)

    def last(self, sha=SHA):
        return (self.statuses.get(sha) or [None])[-1]


def run(hub, *prs, argv=()):
    env = {'GITHUB_TOKEN': 't', 'GITHUB_REPOSITORY': 'o/r'}
    with mock.patch.object(cc, 'call', hub), mock.patch.dict(os.environ, env), redirect_stdout(io.StringIO()):
        return cc.main(list(argv))


class WhoMustAgree(unittest.TestCase):
    def test_the_opener_and_every_commit_author_once_each(self):
        logins, unlinked = cc.needed(pr(), [commit('ada'), commit('bo'), commit('ada'), commit('cy')], 'o')
        self.assertEqual((logins, unlinked), (['ada', 'bo', 'cy'], []))

    def test_the_owner_and_known_bots_need_not_agree(self):
        commits = [commit('o'), commit('O'), commit('dependabot[bot]'), commit('github-actions[bot]')]
        self.assertEqual(cc.needed(pr(user={'login': 'o'}, author_association='OWNER'), commits, 'o'), ([], []))
        self.assertEqual(cc.needed(pr(user={'login': 'dependabot[bot]'}), [], 'o'), ([], []))
        self.assertEqual(cc.needed(pr(user={'login': 'o'}, author_association='OWNER'), [commit('ada')], 'o'), (['ada'], []))

    def test_a_commit_with_no_linked_account_is_reported(self):
        self.assertEqual(cc.needed(pr(), [commit(None, sha='deadbeef99')], 'o'), (['ada'], ['deadbee']))


class WhatCountsAsAgreeing(unittest.TestCase):
    def test_the_line_on_its_own_counts(self):
        for body in (cc.SIGN, f'Thanks!\n\n{cc.SIGN}\n', f'> {cc.SIGN}', f'`{cc.SIGN}`', f'  {cc.SIGN}  \r\n',
                     f'```\n{cc.SIGN}\n```', f'> {cc.SIGN}\n\n{cc.SIGN}',
                     f'```{cc.SIGN}```', f'> {cc.SIGN}\n>', f'> ```\n> {cc.SIGN}\n> ```', f'<!-- a -->\n{cc.SIGN}',
                     f'I removed the `<!--` line.\n\n{cc.SIGN}', f'```html\n<!-- x\n```\n{cc.SIGN}'):
            with self.subTest(body=body):
                self.assertTrue(cc.signs(body))

    def test_anything_else_does_not(self):
        for body in (f'> {cc.SIGN}\n\nI do NOT agree to this. Can I contribute without it?', f'> {cc.SIGN}\nNo.',
                     f'> To sign, post:\n{cc.SIGN}\n\nI do not agree.',
                     f'Do I have to post this?\n```\n{cc.SIGN}\n```', f'Is it this line?\n\n`{cc.SIGN}`',
                     f'Is it this line?\n\n    {cc.SIGN}', f'No thanks.\n<!--\n{cc.SIGN}\n-->', f'<!-- {cc.SIGN}',
                     '', None, 'I agree to the CLA in CLA.md', 'i agree to the cla in cla.md.', f'I do not think {cc.SIGN}',
                     f'{cc.SIGN} Later.', 'I agree to the CLA.'):
            with self.subTest(body=body):
                self.assertFalse(cc.signs(body))

    def test_only_a_persons_own_comment_counts_for_them(self):
        found = cc.agreements([comment('bo', id=3), comment('ADA', 'hi', id=4), comment('Ada', id=5), comment('ada', id=6)],
                              ['ada', 'cy'])
        self.assertEqual({k: v['id'] for k, v in found.items()}, {'ada': 5})


class TheStatus(unittest.TestCase):
    def test_states_and_descriptions(self):
        self.assertEqual(cc.verdict(['ada'], [], {'ada': {}})[0], 'success')
        self.assertEqual(cc.verdict([], [], {})[0], 'success')
        state, text = cc.verdict(['ada', 'bo'], [], {'ada': {}})
        self.assertEqual(state, 'pending')
        self.assertIn('@bo', text)
        self.assertNotIn('@ada', text)
        state, text = cc.verdict(['ada'], ['deadbee'], {'ada': {}})
        self.assertEqual(state, 'failure')
        self.assertIn('deadbee', text)
        self.assertIn('not linked to a GitHub account', text)
        self.assertEqual(cc.verdict(['ada'], [], {'ada': {}}, too_many=True)[0], 'failure')

    def test_a_description_never_exceeds_githubs_limit(self):
        many = [f'person{i}' for i in range(40)]
        for args in ((many, [], {}), (['a'], [f'{i:07x}' for i in range(40)], {}), (many, [], {x: {} for x in many})):
            self.assertLessEqual(len(cc.verdict(*args)[1]), cc.MAX_DESCRIPTION)

    def test_a_missing_signature_sets_pending_and_signing_turns_it_green(self):
        hub = Hub(pr())
        hub.commits[7] = [commit('ada'), commit('bo')]
        hub.comments[7] = [comment('ada')]
        self.assertEqual(run(hub), 0)
        self.assertEqual(hub.last()['state'], 'pending')
        self.assertEqual(hub.last()['context'], 'cla')
        self.assertIn('@bo', hub.last()['description'])
        self.assertIn('CONTRIBUTING.md#contributor-license-agreement-cla', hub.last()['target_url'])
        run(hub)
        self.assertEqual(len(hub.statuses[SHA]), 1)                     # nothing changed: not set again
        hub.comments[7].append(comment('bo', f'Sure.\n{cc.SIGN}', id=9))
        run(hub)
        self.assertEqual(hub.last()['state'], 'success')

    def test_a_commit_by_an_unlinked_email_fails(self):
        hub = Hub(pr())
        hub.commits[7] = [commit('ada'), commit(None, sha='deadbeef99')]
        hub.comments[7] = [comment('ada')]
        run(hub)
        self.assertEqual(hub.last()['state'], 'failure')
        self.assertIn('deadbee', hub.last()['description'])

    def test_too_many_commits_to_read_fails(self):
        hub = Hub(pr())
        hub.commits[7] = [commit('ada')] * 300
        hub.comments[7] = [comment('ada')]
        run(hub)
        self.assertEqual(hub.last()['state'], 'failure')
        self.assertEqual(sum('/commits?' in p for _, p in hub.calls), cc.MAX_COMMIT_PAGES)

    def test_a_commit_that_already_passed_is_skipped_with_one_request(self):
        hub = Hub(pr())
        hub.statuses[SHA] = [{'state': 'success', 'context': 'cla', 'description': 'x'}]
        run(hub)
        self.assertEqual([p.split('?')[0] for _, p in hub.calls], ['/pulls', f'/commits/{SHA}/status'])

    def test_the_owners_pull_request_passes_without_a_comment(self):
        hub = Hub(pr(user={'login': 'o'}, author_association='OWNER'))
        hub.commits[7] = [commit('o')]
        run(hub)
        self.assertEqual(hub.last()['state'], 'success')
        self.assertFalse(any('/comments' in p for _, p in hub.calls))

    def test_a_dry_run_sets_nothing(self):
        hub = Hub(pr())
        self.assertEqual(run(hub, argv=['--dry-run']), 0)
        self.assertEqual(hub.statuses, {})

    def test_one_failing_pull_request_does_not_stop_the_run(self):
        hub = Hub(pr(number=7), pr(number=8, head={'sha': 'b' * 40}))
        hub.fail = '/pulls/7/commits'
        self.assertEqual(run(hub), 1)
        self.assertIsNone(hub.last())
        self.assertEqual(hub.last('b' * 40)['state'], 'pending')


class RepositoryFiles(unittest.TestCase):
    def workflow(self):
        return (ROOT / '.github/workflows/cla.yml').read_text(encoding='utf-8')

    def test_the_job_runs_from_main_on_a_schedule_with_a_narrow_token(self):
        text = self.workflow()
        triggers = text.split('\non:\n', 1)[1].split('\npermissions:', 1)[0]
        self.assertEqual(re.findall(r'^  (\w+):', triggers, flags=re.M), ['workflow_dispatch', 'schedule'])
        self.assertNotIn('github.event', text)
        self.assertNotIn('secrets.', text)
        self.assertIn("if: github.repository == 'graysonclay/OpticalShift-OpenSource' && github.ref == 'refs/heads/main'", text)
        job = text.split('\n    permissions:\n', 1)[1].split('\n    steps:', 1)[0]
        self.assertEqual(sorted(job.split()), sorted('contents: read pull-requests: read statuses: write'.split()))
        self.assertIn('persist-credentials: false', text)
        self.assertIn('python3 .github/scripts/cla_check.py', text)

    def test_every_action_is_pinned_to_a_commit(self):
        for name in ('cla.yml', 'area-labels.yml'):
            text = (ROOT / '.github/workflows' / name).read_text(encoding='utf-8')
            uses = re.findall(r'^\s*-?\s*uses: (\S+)(.*)$', text, flags=re.M)
            self.assertTrue(uses, name)
            for action, rest in uses:
                self.assertRegex(action, r'@[0-9a-f]{40}$', name)
                self.assertRegex(rest, r' # v\d+\.\d+\.\d+$', name)

    def test_the_agreement_line_matches_the_cla_and_the_guide(self):
        for name in ('CLA.md', 'CONTRIBUTING.md'):
            self.assertTrue(f'`{cc.SIGN}`' in (ROOT / name).read_text(encoding='utf-8'), name)
        self.assertIn('\n## Contributor License Agreement (CLA)\n', (ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
