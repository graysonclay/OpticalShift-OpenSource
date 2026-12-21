#!/usr/bin/env python3
"""The blocked-model check (.github/scripts/model_policy.py): what it matches, what it leaves alone, and that the
pull request template, the list and the contributing guide still fit it. No network: the GitHub calls are not run."""
import os
import re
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


HITS = [('the title', 'Grok 4.7')]


def page(url):
    return int(re.search(r'[?&]page=(\d+)', url).group(1))


class Hub:
    """A stand-in for the GitHub API: pull requests, their comments, and one call that can be made to fail."""

    def __init__(self, *prs):
        self.prs = {p['number']: {'state': 'open', **p} for p in prs}
        self.comments = {n: [] for n in self.prs}
        self.writes, self.fail, self.error = [], None, None

    def __call__(self, method, url, token, data=None):
        path = url.split('/repos/o/r', 1)[1]
        if self.fail and method == self.fail[0] and path.split('?')[0] == self.fail[1]:
            raise self.error or urllib.error.HTTPError(url, 500, 'boom', None, None)
        n = int(re.search(r'/(\d+)', path).group(1)) if re.search(r'/(\d+)', path) else None
        if method == 'GET':
            if path.startswith('/pulls?'):
                return [p for p in self.prs.values() if p['state'] == 'open'] if page(path) == 1 else []
            if '/commits' in path:
                return []
            if '/comments' in path:
                return self.comments[n] if page(path) == 1 else []
            return self.prs[n]
        self.writes.append((method, path))
        if path.endswith('/comments'):
            self.comments[n].append({'body': data['body'], 'user': {'login': mp.BOT}})
        elif path.endswith('/labels'):
            self.prs[n] = {**self.prs[n], 'labels': self.prs[n]['labels'] + [{'name': x} for x in data['labels']]}
        elif method == 'PATCH':
            self.prs[n] = {**self.prs[n], **data}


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

    def test_unicode_look_alikes_still_match(self):
        for text in ('Grok\u20114.7',            # non-breaking hyphen
                     'Grok\u20134.7',            # en dash
                     'Grok\u2014 4.7',           # em dash
                     'Gro\u200bk 4.7',           # zero-width space inside the name
                     'G\u00adrok\u2060 4.7',     # soft hyphen, word joiner
                     'GROK\uff14.\uff17',        # full-width digits
                     '\uff27\uff32\uff2f\uff2b\u3000\uff14\uff0e\uff17',   # all full width, ideographic space
                     'Grok\u00a04\u00b77',        # no-break space, middle dot
                     'Gro\u0301k 4.7'):          # a combining accent
            with self.subTest(text=text):
                self.assertEqual(mp.find({'the title': text}, MODELS), [('the title', 'Grok 4.7')])
        self.assertEqual(mp.find({'the title': 'GPT\u20116\u200b Luna'}, MODELS), [('the title', 'GPT-6 Luna')])

    def test_unicode_does_not_widen_what_matches(self):
        for text in ('Grok 4\uff0c 7 ribs', 'Grok 4\u00b77\u00b71', 'Grok \uff11\uff14.7', 'Groks\u2011 4.7'):
            with self.subTest(text=text):
                self.assertEqual(mp.find({'the title': text}, MODELS), [])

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

    def test_closing_can_be_repeated_and_never_comments_twice(self):
        hub = Hub(pr(number=7, title='Written with Grok 4.7'))
        hub.fail = ('POST', '/issues/7/labels')
        with mock.patch.object(mp, 'call', hub):
            self.assertRaises(urllib.error.HTTPError, mp.close, hub.prs[7], HITS, 'o/r', 't')     # commented, then failed
            hub.fail = None
            self.assertTrue(mp.close(hub.prs[7], HITS, 'o/r', 't'))
        self.assertEqual(len(hub.comments[7]), 1)
        self.assertIn(mp.MARKER, hub.comments[7][0]['body'])
        self.assertEqual(hub.prs[7]['state'], 'closed')
        self.assertTrue(mp.labelled(hub.prs[7], mp.CLOSED))

    def test_a_marker_typed_by_someone_else_does_not_stop_the_comment(self):
        hub = Hub(pr(number=7))
        hub.comments[7] = [{'body': mp.MARKER, 'user': {'login': 'someone'}, 'author_association': 'CONTRIBUTOR'}]
        with mock.patch.object(mp, 'call', hub):
            self.assertTrue(mp.close(hub.prs[7], HITS, 'o/r', 't'))
        self.assertEqual(len(hub.comments[7]), 2)

    def test_a_pull_request_that_changed_since_it_was_listed_is_left_alone(self):
        listed = pr(number=7, title='Written with Grok 4.7')
        for change in ({'labels': [{'name': mp.REVIEWED}]}, {'title': 'Fix the rib spacing'}, {'state': 'closed'},
                       {'head': {'ref': 'fix-ribs', 'sha': 'b' * 40}}, {'body': 'No AI model was used.'}):
            with self.subTest(change=change):
                hub = Hub({**listed, **change})
                with mock.patch.object(mp, 'call', hub):
                    self.assertFalse(mp.close(listed, HITS, 'o/r', 't'))
                self.assertEqual(hub.writes, [])

    def test_one_failing_pull_request_does_not_stop_the_run(self):
        env = {'GITHUB_TOKEN': 't', 'GITHUB_REPOSITORY': 'o/r'}
        for error in (urllib.error.HTTPError('u', 500, 'boom', None, None), TimeoutError('slow'), ValueError('not JSON')):
            with self.subTest(error=error):
                hub = Hub(pr(number=7, title='Written with Grok 4.7'), pr(number=8, title='Written with Grok 4.7'))
                hub.fail, hub.error = ('PATCH', '/pulls/7'), error
                with mock.patch.object(mp, 'call', hub), mock.patch.dict(os.environ, env), mock.patch.object(mp, 'load_models', lambda: MODELS):
                    self.assertEqual(mp.main([]), 1)
                self.assertEqual((hub.prs[7]['state'], hub.prs[8]['state']), ('open', 'closed'))

    def test_every_page_of_open_pull_requests_is_read(self):
        asked = []

        def api(method, url, token, data=None):
            asked.append(url)
            return [{}] * (100 if page(url) < 3 else 3)

        with mock.patch.object(mp, 'call', api):
            self.assertEqual(len(mp.pages('https://x/pulls?state=open', 't')), 203)
            self.assertEqual(len(mp.pages('https://x/commits', 't', 2)), 200)
        self.assertEqual(len(asked), 5)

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
