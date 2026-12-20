#!/usr/bin/env python3
"""The blocked-model check (.github/scripts/model_policy.py): what it matches, what it leaves alone, and that the
pull request template, the list and the contributing guide still fit it. No network: the GitHub calls are not run."""
import os
import sys
import unittest
import urllib.error
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '.github/scripts'))
import model_policy as mp  # noqa: E402

MODELS = ['GPT-6 Luna', 'Grok 4.7']


def pr(**kw):
    base = {'number': 7, 'title': 'Fix the rib spacing', 'body': '', 'head': {'ref': 'fix-ribs'}, 'labels': [],
            'author_association': 'CONTRIBUTOR'}
    return {**base, **kw}


def commit(message, name='Ada', email='ada@example.org', sha='0123456789abcdef'):
    who = {'name': name, 'email': email}
    return {'sha': sha, 'commit': {'message': message, 'author': who, 'committer': who}}


class Matching(unittest.TestCase):
    def test_a_name_matches_however_it_is_spaced_or_cased(self):
        for text in ('GPT-6 Luna', 'gpt6-luna', 'GPT 6 Luna', 'gpt-6-luna', 'Written with GPT-6 Luna.', 'openai/gpt-6-luna'):
            with self.subTest(text=text):
                self.assertTrue(mp.pattern('GPT-6 Luna').search(text))
        for text in ('Grok 4.7', 'grok-4.7', 'grok4.7', 'GROK 4-7', 'xai/grok-4.7:latest', 'Co-Authored-By: Grok 4.7 <bot@example.org>'):
            with self.subTest(text=text):
                self.assertTrue(mp.pattern('Grok 4.7').search(text))

    def test_it_matches_that_model_only(self):
        for text in ('GPT-6', 'GPT-6 Sol', 'GPT-5 Luna', 'GPT-60 Luna', 'Lunar GPT-6', 'the luna moth'):
            with self.subTest(text=text):
                self.assertIsNone(mp.pattern('GPT-6 Luna').search(text))
        for text in ('Grok 4', 'Grok 4.75', 'Grok 4.7.1', 'Grok 14.7', 'Grok 5', 'groks 4.7', 'grok 4, 7 ribs'):
            with self.subTest(text=text):
                self.assertIsNone(mp.pattern('Grok 4.7').search(text))
        self.assertRaises(ValueError, mp.pattern, '---')

    def test_words_after_the_name_still_match(self):
        self.assertTrue(mp.pattern('Grok 4.7').search('Written with Grok 4.7 Fast in X.'))
        self.assertTrue(mp.pattern('GPT-6 Luna').search('gpt-6-luna-pro'))

    def test_the_description_counts_without_its_html_comments(self):
        body = ('Ribs print cleaner.\n\n## Change\n\n<!-- e.g. Written with Grok 4.7 in X. -->\nWider beads.\n\n'
                '## Verification\n\nSliced it.\n\nNo AI model was used.\n')
        self.assertNotIn('Grok', mp.declared(body))
        self.assertEqual(mp.find(mp.fields(pr(body=body), []), MODELS), [])
        used = body.replace('No AI model was used.', 'Written with GPT-6 Luna in Codex.')
        self.assertEqual(mp.find(mp.fields(pr(body=used), []), MODELS), [('the description', 'GPT-6 Luna')])
        self.assertEqual(mp.find(mp.fields(pr(body='Made with grok-4.7'), []), MODELS), [('the description', 'Grok 4.7')])
        self.assertEqual(mp.declared(None), '')

    def test_it_reads_the_title_the_branch_and_the_commits(self):
        self.assertEqual(mp.find(mp.fields(pr(title='[Grok 4.7] tidy'), []), MODELS), [('the title', 'Grok 4.7')])
        self.assertEqual(mp.find(mp.fields(pr(head={'ref': 'gpt-6-luna/fix'}), []), MODELS), [('the branch name', 'GPT-6 Luna')])
        trailer = commit('Fix it\n\nCo-Authored-By: Grok 4.7 <noreply@example.org>', sha='abcdef0123')
        self.assertEqual(mp.find(mp.fields(pr(), [commit('ok'), trailer]), MODELS), [('commit abcdef0', 'Grok 4.7')])
        author = commit('Fix it', name='GPT-6 Luna', email='bot@example.org')
        self.assertEqual(mp.find(mp.fields(pr(), [author]), MODELS), [('commit 0123456', 'GPT-6 Luna')])
        self.assertEqual(mp.find(mp.fields(pr(), [commit('Fix it')]), MODELS), [])

    def test_each_model_is_reported_once_at_its_first_place(self):
        hits = mp.find(mp.fields(pr(title='Grok 4.7 and GPT-6 Luna', body='grok 4.7'), [commit('by grok-4.7')]), MODELS)
        self.assertEqual(hits, [('the title', 'GPT-6 Luna'), ('the title', 'Grok 4.7')])


class Exemptions(unittest.TestCase):
    def test_the_owner_and_reviewed_pull_requests_are_left_alone(self):
        self.assertIsNone(mp.exempt(pr()))
        self.assertIsNone(mp.exempt(pr(author_association='MEMBER', labels=[{'name': 'bug'}])))
        self.assertIn('owner', mp.exempt(pr(author_association='OWNER')))
        self.assertIn(mp.REVIEWED, mp.exempt(pr(labels=[{'name': mp.REVIEWED}])))

    def test_closing_comments_once_and_a_failure_does_not_stop_the_run(self):
        calls = []

        def fake(method, url, token, data=None):
            calls.append((method, url.rsplit('/', 2)[-2:]))
            if method == 'PATCH' and url.endswith('/pulls/7'):
                raise urllib.error.HTTPError(url, 500, 'boom', None, None)

        with mock.patch.object(mp, 'call', fake):
            self.assertRaises(urllib.error.HTTPError, mp.close, pr(), [('the title', 'Grok 4.7')], 'o/r', 't')
            self.assertEqual([m for m, _ in calls], ['POST', 'POST', 'PATCH'])
            del calls[:]
            mp.close(pr(number=8, labels=[{'name': mp.CLOSED}]), [('the title', 'Grok 4.7')], 'o/r', 't')
            self.assertEqual(calls, [('PATCH', ['pulls', '8'])])          # labelled already: no second comment

        bad, good = pr(number=7, title='Written with Grok 4.7'), pr(number=8, title='Written with Grok 4.7')

        def api(method, url, token, data=None):
            calls.append((method, url))
            if method == 'GET':
                return [bad, good] if 'state=open' in url else []
            if method == 'PATCH' and url.endswith('/pulls/7'):
                raise urllib.error.HTTPError(url, 500, 'boom', None, None)

        del calls[:]
        env = {'GITHUB_TOKEN': 't', 'GITHUB_REPOSITORY': 'o/r'}
        with mock.patch.object(mp, 'call', api), mock.patch.dict(os.environ, env), mock.patch.object(mp, 'load_models', lambda: MODELS):
            self.assertEqual(mp.main([]), 1)
        self.assertIn(('PATCH', 'https://api.github.com/repos/o/r/pulls/8'), calls)

    def test_a_block_a_review_bot_added_does_not_count(self):
        body = 'Ribs print cleaner.\n\nNo AI model was used.' + '\n\n<!-- This is an auto-generated comment: release notes by coderabbit.ai -->\n\n## Summary by CodeRabbit\n\n* Blocks Grok 4.7.\n\n<!-- end of auto-generated comment: release notes by coderabbit.ai -->\n'
        self.assertEqual(mp.find(mp.fields(pr(body=body), []), MODELS), [])
        self.assertEqual(mp.find(mp.fields(pr(body=body + 'Grok 4.7'), []), MODELS), [('the description', 'Grok 4.7')])

    def test_only_a_dry_run_may_ignore_exemptions(self):
        with self.assertRaises(SystemExit):
            mp.main(['--no-exempt'])


class RepositoryFiles(unittest.TestCase):
    def test_the_list_loads_and_every_name_makes_a_pattern(self):
        models = mp.load_models()
        self.assertTrue(models)
        for m in models:
            self.assertTrue(mp.pattern(m).search(m))

    def test_an_untouched_template_names_no_blocked_model(self):
        template = (ROOT / '.github/PULL_REQUEST_TEMPLATE.md').read_text(encoding='utf-8')
        self.assertEqual(mp.find(mp.fields(pr(body=template), []), mp.load_models()), [])
        self.assertIn('.github/blocked-models.txt', template)

    def test_the_guide_and_the_closing_comment_point_at_the_rule(self):
        guide = (ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8')
        self.assertIn('\n## AI-written code\n', guide)
        self.assertIn('.github/blocked-models.txt', guide)
        text = mp.comment([('the title', 'Grok 4.7')], 'someone/repo')
        self.assertIn('CONTRIBUTING.md#ai-written-code', text)
        self.assertIn('**Grok 4.7** in the title', text)


if __name__ == '__main__':
    unittest.main()
