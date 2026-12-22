#!/usr/bin/env python3
"""Check a pull request's title and description against CONTRIBUTING.md, "Title and description".

- Title: a conventional commit in plain language: type(scope): what is different now.
- Description: opens with a short gist above the first heading, then "## Change" and "## Verification",
  each with something in it, and ends by naming the AI model that did the work, or saying none did.

Reads PR_TITLE and PR_BODY from the environment (.github/workflows/pr-format.yml sets them). Exits 1 and prints
what to fix when something is off.

usage: pr_format.py
"""
import os
import re
import sys

TYPES = ('feat', 'fix', 'perf', 'docs', 'test', 'chore', 'revert')
SCOPES = ('app', 'planner', 'optics', 'plates', 'checkers', 'ci', 'docs', 'repo')
TITLE = re.compile(r'^(?P<type>[a-z]+)(\((?P<scope>[a-z0-9]+(,[a-z0-9]+)*)\))?: (?P<summary>\S.*)$')
TITLE_MAX = 100
GIST_MAX_WORDS = 90                 # two sentences; this only catches a gist that has turned into the whole description
SECTIONS = ('Change', 'Verification')
MODEL_LINE = re.compile(r'^(Written with \S.* in \S.*\.|No AI model was used\.)$')
# A review bot may add its own block to the description, between a pair of comments like these. It is not the author's.
BOT_BLOCK = re.compile(r'<!-- This is an auto-generated comment\b.*?<!-- end of auto-generated comment\b.*?-->', re.S)
FOOTER = re.compile(r'^\W*Generated with \[')        # a tool's own signature may follow the model line
HTML_LINE = re.compile(r'^<')                        # a trailing HTML badge, such as a Cursor agent footer


def title_problems(title):
    title = title or ''
    m = TITLE.match(title)
    if not m:
        return ['title: write it as type(scope): what is different now, for example '
                '"fix(app): the tilt preview no longer flickers while a plan is running"']
    out = []
    if m.group('type') not in TYPES:
        out.append(f"title: type {m.group('type')!r} is not one of {', '.join(TYPES)}")
    for scope in (m.group('scope') or '').split(','):
        if scope and scope not in SCOPES:
            out.append(f"title: scope {scope!r} is not one of {', '.join(SCOPES)}")
    if len(title) > TITLE_MAX:
        out.append(f'title: {len(title)} characters; keep it to {TITLE_MAX}')
    if m.group('summary').rstrip().endswith('.'):
        out.append('title: no full stop at the end')
    return out


def split(text):
    """[(heading, text)] in order, the first heading being '' for what comes before any. A "## " line inside a code
    fence is text, not a heading."""
    out, fence = [['', []]], None
    for line in text.split('\n'):
        mark = re.match(r' {0,3}(`{3,}|~{3,})', line)
        if mark and fence is None:
            fence = mark.group(1)
        elif mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence) and not line.strip(' `~'):
            fence = None
        heading = None if fence or mark else re.match(r'## +(.+?)[ \t]*$', line)
        if heading:
            out.append([heading.group(1).strip(), []])
        else:
            out[-1][1].append(line)
    return [(h, '\n'.join(t).strip()) for h, t in out]


def body_problems(body):
    text = re.sub(r'<!--.*?-->', '', BOT_BLOCK.sub('', body or ''), flags=re.S).replace('\r\n', '\n')
    lines = text.rstrip().split('\n')
    while lines and (not lines[-1].strip() or FOOTER.match(lines[-1].strip()) or HTML_LINE.match(lines[-1].strip())):
        lines.pop()
    last = lines[-1].strip() if lines else ''
    has_model = bool(MODEL_LINE.match(last)) and last != 'Written with MODEL in TOOL.'      # the template's own words
    if has_model:
        lines.pop()
    parts = split('\n'.join(lines))
    out = []
    gist = parts[0][1]
    if not gist:
        out.append('description: start with the gist, two sentences above the first heading')
    elif len(gist.split()) > GIST_MAX_WORDS:
        out.append(f'description: the gist is {len(gist.split())} words; keep it to two sentences and move the rest under "## Change"')
    sections = {heading.lower(): text for heading, text in parts[1:]}
    for name in SECTIONS:
        if name.lower() not in sections:
            out.append(f'description: add a "## {name}" section')
        elif not sections[name.lower()]:
            out.append(f'description: "## {name}" is empty')
    order = [heading.lower() for heading, _ in parts[1:] if heading.lower() in [s.lower() for s in SECTIONS]]
    if sorted(set(order), key=order.index) != [s.lower() for s in SECTIONS if s.lower() in order]:
        out.append('description: put ' + ' before '.join(f'"## {s}"' for s in SECTIONS))
    if not has_model:
        out.append('description: end with the model line, exactly "Written with MODEL in TOOL." or "No AI model was used."')
    return out


def problems(title, body):
    return title_problems(title) + body_problems(body)


def main():
    found = problems(os.environ.get('PR_TITLE'), os.environ.get('PR_BODY'))
    for p in found:
        print(p)
    if found:
        print('\nThe rules, with an example: CONTRIBUTING.md, "Title and description".')
        return 1
    print('title and description follow the format')
    return 0


if __name__ == '__main__':
    sys.exit(main())
