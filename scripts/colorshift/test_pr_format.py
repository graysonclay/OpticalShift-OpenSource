#!/usr/bin/env python3
"""The pull request title and description check (.github/scripts/pr_format.py), and that the template, the guide
and the check still say the same thing."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / '.github/scripts'))
import pr_format as pf  # noqa: E402

TITLE = 'fix(app): the tilt preview no longer flickers while a plan is running'
BODY = '''<!-- TITLE: ... -->
The tilt preview flickered whenever a plan was still running. It now keeps the last finished picture until the next one is ready.

## Change

- The preview holds the last frame while the worker plans.

## Verification

- `corepack pnpm test`: 54 passed.
- Dragged the tilt slider during a plan in Edge: no flicker. [sim]

Written with Claude Fable 5.2 in Claude Code.
'''


class Title(unittest.TestCase):
    def test_conventional_titles_in_plain_language_pass(self):
        for title in (TITLE, 'feat: plan three pictures', 'perf(planner): wall search is twice as fast on wide plates',
                      'docs(optics): explain TD', 'revert(app,planner): remove the cap blend option', 'chore(ci): run on Node 26'):
            with self.subTest(title=title):
                self.assertEqual(pf.title_problems(title), [])

    def test_other_titles_say_what_to_fix(self):
        for title, word in (('Fix the tilt preview', 'type(scope)'), ('fix(App): flicker', 'type(scope)'), ('fix:flicker', 'type(scope)'),
                            ('', 'type(scope)'), (None, 'type(scope)'), ('bugfix(app): flicker', "'bugfix' is not one of"),
                            ('fix(preview): flicker', "'preview' is not one of"), ('fix(app,ui): flicker', "'ui' is not one of"),
                            ('fix(app): the preview no longer flickers.', 'no full stop'), ('fix(app): ' + 'x' * 100, 'keep it to 100')):
            with self.subTest(title=title):
                found = pf.title_problems(title)
                self.assertEqual(len(found), 1)
                self.assertIn(word, found[0])


class Description(unittest.TestCase):
    def test_gist_then_sections_then_the_model_line_passes(self):
        self.assertEqual(pf.problems(TITLE, BODY), [])
        self.assertEqual(pf.body_problems(BODY.replace('Written with Claude Fable 5.2 in Claude Code.', 'No AI model was used.')), [])
        self.assertEqual(pf.body_problems(BODY.replace('\n', '\r\n')), [])
        # a tool's own signature may come after the model line, and extra sections are fine
        self.assertEqual(pf.body_problems(BODY + '\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n'), [])
        cursor_footer = (
            '\n<div><a href="https://cursor.com/agents/example">'
            '<img alt="Open in Web" src="https://cursor.com/assets/images/open-in-web-dark.png"></a></div>\n'
        )
        self.assertEqual(pf.body_problems(BODY + cursor_footer), [])
        wrapped = ('<!-- CURSOR_AGENT_PR_BODY_BEGIN -->\n' + BODY +
                   '<!-- CURSOR_AGENT_PR_BODY_END -->\n' + cursor_footer)
        self.assertEqual(pf.body_problems(wrapped), [])
        self.assertEqual(pf.body_problems(BODY.replace('## Verification', '## Before and after\n\nA table.\n\n## Verification')), [])

    def test_a_heading_inside_a_code_fence_is_text(self):
        fenced = '- Shows the template:\n\n```markdown\n## Change\n## Verification\n```\n\n~~~~\n## Change\n~~~\n## Verification\n~~~~\n'
        body = BODY.replace('- The preview holds the last frame while the worker plans.\n', fenced)
        self.assertNotEqual(body, BODY)
        self.assertEqual(pf.body_problems(body), [])
        self.assertIn('## Verification\n```', dict(pf.split(body))['Change'])

    def test_the_sections_come_in_order(self):
        a, rest = BODY.split('## Change', 1)
        change, verification = rest.split('## Verification', 1)
        model = verification[verification.index('Written with'):]
        swapped = a + '## Verification' + verification[:verification.index('Written with')] + '## Change' + change + model
        self.assertEqual(pf.body_problems(swapped), ['description: put "## Change" before "## Verification"'])

    def test_a_block_a_review_bot_added_after_the_model_line_is_ignored(self):
        bot = ('\n<!-- This is an auto-generated comment: release notes by coderabbit.ai -->\n\n## Summary by CodeRabbit\n\n'
               '* Fixed the flicker.\n\n<!-- end of auto-generated comment: release notes by coderabbit.ai -->\n')
        self.assertEqual(pf.body_problems(BODY + bot), [])
        self.assertEqual(pf.body_problems(BODY + '\n🤖 Generated with [Claude Code](https://claude.com/claude-code)\n' + bot), [])
        self.assertTrue(pf.body_problems(BODY + '\n## Summary by someone\n\n* Fixed the flicker.\n'))     # only a marked block

    def test_each_missing_part_is_named(self):
        cases = (
            (BODY.split('## Change')[0].join(['', '## Change' + BODY.split('## Change')[1]]).replace(BODY.split('\n')[1], '', 1), 'start with the gist'),
            (BODY.replace('## Change\n\n- The preview holds the last frame while the worker plans.\n\n', ''), 'add a "## Change" section'),
            (BODY.replace('- The preview holds the last frame while the worker plans.\n', ''), '"## Change" is empty'),
            (BODY.replace('- `corepack pnpm test`: 54 passed.\n- Dragged the tilt slider during a plan in Edge: no flicker. [sim]\n', ''),
             '"## Verification" is empty'),
            (BODY.replace('Written with Claude Fable 5.2 in Claude Code.\n', ''), 'end with the model line'),
            (BODY.replace('Written with Claude Fable 5.2 in Claude Code.', 'Made by a robot'), 'end with the model line'),
            (BODY.replace('Written with Claude Fable 5.2 in Claude Code.', 'Written with MODEL in TOOL.'), 'end with the model line'),
            (BODY.replace('The tilt preview flickered', 'word ' * 90 + 'The tilt preview flickered'), 'keep it to two sentences'),
        )
        for body, word in cases:
            with self.subTest(word=word):
                found = pf.body_problems(body)
                self.assertEqual(len(found), 1, found)
                self.assertIn(word, found[0])

    def test_an_empty_or_untouched_description_fails_on_every_part(self):
        template = (ROOT / '.github/PULL_REQUEST_TEMPLATE.md').read_text(encoding='utf-8')
        for body in (None, '', template):
            with self.subTest(body=(body or '')[:20]):
                found = pf.body_problems(body)
                self.assertEqual(len(found), 4 if not body else 3 + ('"## Change" is empty' in ' '.join(found)), found)
                self.assertIn('start with the gist', found[0])
                self.assertIn('end with the model line', found[-1])

    def test_the_command_exits_1_with_the_problems_and_0_when_clean(self):
        with mock.patch.dict(os.environ, {'PR_TITLE': TITLE, 'PR_BODY': BODY}):
            self.assertEqual(pf.main(), 0)
        with mock.patch.dict(os.environ, {'PR_TITLE': 'Update stuff', 'PR_BODY': ''}):
            self.assertEqual(pf.main(), 1)


class RepositoryFiles(unittest.TestCase):
    def test_the_template_and_the_guide_teach_what_the_check_wants(self):
        template = (ROOT / '.github/PULL_REQUEST_TEMPLATE.md').read_text(encoding='utf-8')
        guide = (ROOT / 'CONTRIBUTING.md').read_text(encoding='utf-8')
        for name in pf.SECTIONS:
            self.assertIn(f'\n## {name}\n', template)
        self.assertIn(f"Types: {', '.join(pf.TYPES)}.", template)
        self.assertIn(f"Scope (optional): {', '.join(pf.SCOPES)}.", template)
        for word in pf.TYPES + pf.SCOPES:
            self.assertIn(f'`{word}`', guide)
        for text in (template, guide):
            self.assertIn('Written with MODEL in TOOL.', text)
            self.assertIn('No AI model was used.', text)
        self.assertIn('\n## Title and description\n', guide)
        # the guide's worked example passes the check it describes
        example = guide.split('<!-- example: start -->')[1].split('<!-- example: end -->')[0]
        title = example.split('**Title:** `')[1].split('`')[0]
        body = example.split('```markdown\n')[1].split('\n```')[0]
        self.assertEqual(pf.problems(title, body), [])


if __name__ == '__main__':
    unittest.main()
