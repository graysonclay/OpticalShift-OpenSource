#!/usr/bin/env python3
"""Close open pull requests that name a blocked AI model (.github/blocked-models.txt).

It can only see what a pull request says about itself. It reads, for each open pull request:

- the title and the branch name;
- the answer under "## AI models used" in the description (the whole description if that heading is gone);
- every commit message, with its trailers, and every commit's author and committer name and email.

It does not read comments or the changed files, and it never checks out or runs a pull request's code. A pull
request written with a blocked model that does not say so anywhere is not caught: that is for review.

Not closed: pull requests opened by the repository owner, and pull requests carrying the label
"model-policy-reviewed" (the maintainer adds it to keep a wrongly closed pull request open).

Runs in GitHub Actions from main (.github/workflows/model-policy.yml). Needs GITHUB_TOKEN and GITHUB_REPOSITORY.

usage: model_policy.py [--dry-run] [--no-exempt]
"""
import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = HERE.parent / 'blocked-models.txt'
HEADING = '## AI models used'               # the pull request template's heading; test_model_policy.py holds them together
REVIEWED = 'model-policy-reviewed'          # label: the maintainer has looked, leave this pull request alone
CLOSED = 'blocked-model'                    # label put on a pull request this closes
API = 'https://api.github.com'
MAX_COMMIT_PAGES = 3                        # 100 commits a page


def load_models(path=MODELS):
    """The model names in the list: non-empty lines that are not comments."""
    lines = (line.strip() for line in Path(path).read_text(encoding='utf-8').splitlines())
    return [line for line in lines if line and not line.startswith('#')]


def pattern(name):
    """A regex for one model name: its letter and digit runs in order, with any spaces or punctuation (or none)
    between them, not inside a longer word or number. 'Grok 4.7' gives grok, 4, 7."""
    parts = re.findall(r'[a-z]+|\d+', name.lower())
    if not parts:
        raise ValueError(f'not a model name: {name!r}')
    return re.compile(r'(?<![a-z0-9])' + r'[\s._\-/:]*'.join(parts) + r'(?![a-z0-9])(?!\.\d)', re.I)


def declared(body):
    """What the description says under the template's heading, without HTML comments. The whole description if
    the heading is not there."""
    body = re.sub(r'<!--.*?-->', '', body or '', flags=re.S)
    m = re.search(r'^' + re.escape(HEADING) + r'[ \t]*$(.*?)(?=^## |\Z)', body, flags=re.M | re.S | re.I)
    return m.group(1) if m else body


def find(fields, models):
    """[(where, model)] for every blocked model named in fields, a {where: text} dict, in the list's order."""
    hits = []
    for model in models:
        rx = pattern(model)
        for where, text in fields.items():
            if text and rx.search(text):
                hits.append((where, model))
                break
    return hits


def fields(pr, commits):
    """{where: text} for one pull request and its commits, as the GitHub API returns them."""
    out = {'the title': pr.get('title') or '', 'the branch name': (pr.get('head') or {}).get('ref') or '',
           'the description': declared(pr.get('body'))}
    for c in commits:
        commit = c.get('commit') or {}
        people = ' '.join(str((commit.get(k) or {}).get(f) or '') for k in ('author', 'committer') for f in ('name', 'email'))
        out[f"commit {str(c.get('sha'))[:7]}"] = (commit.get('message') or '') + '\n' + people
    return out


def exempt(pr):
    """Why this pull request is left alone, or None."""
    if pr.get('author_association') == 'OWNER':
        return 'opened by the repository owner'
    if any((label.get('name') or '') == REVIEWED for label in pr.get('labels') or []):
        return f'labelled {REVIEWED}'
    return None


def comment(hits, repo):
    named = '; '.join(f'**{model}** in {where}' for where, model in hits)
    return (f'This pull request was closed automatically. It names a model this repository does not accept code from: {named}.\n\n'
            f'The rule is in [CONTRIBUTING.md](https://github.com/{repo}/blob/main/CONTRIBUTING.md#ai-written-code), and the list is '
            f'[.github/blocked-models.txt](https://github.com/{repo}/blob/main/.github/blocked-models.txt).\n\n'
            'If this is a mistake, reply here and the maintainer will take a look. Please do not open the same change again.')


def call(method, url, token, data=None):
    req = urllib.request.Request(url, method=method, data=None if data is None else json.dumps(data).encode('utf-8'),
                                 headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'model-policy'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8') or 'null')


def pages(url, token, limit):
    out = []
    for page in range(1, limit + 1):
        got = call('GET', f"{url}{'&' if '?' in url else '?'}per_page=100&page={page}", token)
        out += got
        if len(got) < 100:
            break
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dry-run', action='store_true', help='report what would be closed and change nothing')
    ap.add_argument('--no-exempt', action='store_true', help='with --dry-run: also check exempt pull requests')
    a = ap.parse_args(argv)
    if a.no_exempt and not a.dry_run:
        ap.error('--no-exempt needs --dry-run')
    token, repo = os.environ['GITHUB_TOKEN'], os.environ['GITHUB_REPOSITORY']
    models = load_models()
    closed = 0
    for pr in pages(f'{API}/repos/{repo}/pulls?state=open', token, 10):
        n = pr['number']
        why = exempt(pr)
        if why and not a.no_exempt:
            print(f'#{n}: skipped, {why}')
            continue
        hits = find(fields(pr, pages(f'{API}/repos/{repo}/pulls/{n}/commits', token, MAX_COMMIT_PAGES)), models)
        if not hits:
            print(f'#{n}: names no blocked model')
            continue
        print(f"#{n}: {'would close' if a.dry_run else 'closing'}: " + '; '.join(f'{m} in {w}' for w, m in hits))
        if a.dry_run:
            continue
        call('POST', f'{API}/repos/{repo}/issues/{n}/comments', token, {'body': comment(hits, repo)})
        call('POST', f'{API}/repos/{repo}/issues/{n}/labels', token, {'labels': [CLOSED]})
        call('PATCH', f'{API}/repos/{repo}/pulls/{n}', token, {'state': 'closed'})
        closed += 1
    print(f'{closed} pull request(s) closed; {len(models)} model(s) on the list')


if __name__ == '__main__':
    sys.exit(main())
