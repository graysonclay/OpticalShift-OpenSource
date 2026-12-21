#!/usr/bin/env python3
"""Close open pull requests that name a blocked AI model (.github/blocked-models.txt).

It can only see what a pull request says about itself. It reads, for each open pull request:

- the title and the branch name;
- the description, without its HTML comments (its last line names the model: CONTRIBUTING.md);
- every commit message, with its trailers, and every commit's author and committer name and email (the first
  250 commits: GitHub lists no more for a pull request).

It does not read comments or the changed files, and it never checks out or runs a pull request's code. A pull
request written with a blocked model that does not say so anywhere is not caught: that is for review.

Not closed: pull requests opened by the repository owner, and pull requests carrying the label
"model-policy-reviewed" (the maintainer adds it to keep a wrongly closed pull request open).

Runs in GitHub Actions from main (.github/workflows/model-policy.yml). Needs GITHUB_TOKEN and GITHUB_REPOSITORY.

usage: model_policy.py [--dry-run] [--no-exempt]
"""
import argparse
import http.client
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = HERE.parent / 'blocked-models.txt'
REVIEWED = 'model-policy-reviewed'          # label: the maintainer has looked, leave this pull request alone
CLOSED = 'blocked-model'                    # label put on a pull request this closes
MARKER = '<!-- model-policy -->'            # in the closing comment, so it is never posted twice
BOT = 'github-actions[bot]'                 # who the scheduled job comments as
API = 'https://api.github.com'
MAX_COMMIT_PAGES = 3                        # 100 commits a page; GitHub stops at 250 for a pull request


def load_models(path=MODELS):
    """The model names in the list: non-empty lines that are not comments."""
    lines = (line.strip() for line in Path(path).read_text(encoding='utf-8').splitlines())
    return [line for line in lines if line and not line.startswith('#')]


# Characters that read as a dot between version numbers, besides '.'.
DOTS = dict.fromkeys(map(ord, '\u00b7\u2022\u2024\u2027\u2219\u22c5\u30fb\uff61'), '.')


def normalise(text):
    """Text as the matcher reads it, so a name cannot hide behind Unicode look-alikes: compatibility forms folded
    (full-width letters and digits, ligatures), accents and invisible format characters (zero-width space, soft
    hyphen, word joiner) removed, any Unicode dash read as '-', any Unicode space as ' ' and dot-like characters
    (middle dot, bullet, katakana middle dot) as '.'."""
    out = []
    for ch in unicodedata.normalize('NFKD', str(text)):
        cat = unicodedata.category(ch)
        if cat in ('Cf', 'Mn', 'Me'):
            continue
        out.append('-' if cat == 'Pd' else ' ' if cat == 'Zs' else ch)
    return ''.join(out).translate(DOTS)


def pattern(name):
    """A regex for one model name: its letter and digit runs in order, with any spaces or punctuation (or none)
    between them, not inside a longer word or number. 'Grok 4.7' gives grok, 4, 7. Match it against normalise(text)."""
    parts = re.findall(r'[a-z]+|\d+', normalise(name).lower())
    if not parts:
        raise ValueError(f'not a model name: {name!r}')
    return re.compile(r'(?<![a-z0-9])' + r'[\s._\-/:]*'.join(parts) + r'(?![a-z0-9])(?!\.\d)', re.I)


# A review bot may add its own block to the description, between a pair of comments like these. It is not the author's.
BOT_BLOCK = re.compile(r'<!-- This is an auto-generated comment\b.*?<!-- end of auto-generated comment\b.*?-->', re.S)


def declared(body):
    """The description without HTML comments, so the template's own instructions never count, and without a block
    a review bot added, so a bot's summary that names a model never closes someone's pull request."""
    return re.sub(r'<!--.*?-->', '', BOT_BLOCK.sub('', body or ''), flags=re.S)


def find(fields, models):
    """[(where, model)] for every blocked model named in fields, a {where: text} dict, in the list's order."""
    hits, fields = [], {where: normalise(text) for where, text in fields.items() if text}
    for model in models:
        rx = pattern(model)
        for where, text in fields.items():
            if rx.search(text):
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
    if labelled(pr, REVIEWED):
        return f'labelled {REVIEWED}'
    return None


def labelled(pr, name):
    return any((label.get('name') or '') == name for label in pr.get('labels') or [])


def same(a, b):
    """True when two readings of a pull request show the same commit, title and description."""
    return all((a.get(k) or '') == (b.get(k) or '') for k in ('title', 'body')) and \
        (a.get('head') or {}).get('sha') == (b.get('head') or {}).get('sha')


def close(pr, hits, repo, token):
    """Comment, label, close; True when it closed. Every step can be repeated after a failure.

    The pull request is read again first: if it was closed, exempted or edited since the run listed it, it is left
    for the next run to judge afresh. The comment is posted only if this job's comment is not there already."""
    n = pr['number']
    now = call('GET', f'{API}/repos/{repo}/pulls/{n}', token)
    if now.get('state') != 'open' or exempt(now) or not same(pr, now):
        return False
    said = any(MARKER in (c.get('body') or '') and ((c.get('user') or {}).get('login') == BOT or c.get('author_association') == 'OWNER')
               for c in pages(f'{API}/repos/{repo}/issues/{n}/comments', token, 5))
    if not said:
        call('POST', f'{API}/repos/{repo}/issues/{n}/comments', token, {'body': comment(hits, repo)})
    call('POST', f'{API}/repos/{repo}/issues/{n}/labels', token, {'labels': [CLOSED]})
    call('PATCH', f'{API}/repos/{repo}/pulls/{n}', token, {'state': 'closed'})
    return True


def comment(hits, repo):
    named = '; '.join(f'**{model}** in {where}' for where, model in hits)
    return (f'{MARKER}\nThis pull request was closed automatically. It names a model this repository does not accept code from: {named}.\n\n'
            f'The rule is in [CONTRIBUTING.md](https://github.com/{repo}/blob/main/CONTRIBUTING.md#ai-written-code), and the list is '
            f'[.github/blocked-models.txt](https://github.com/{repo}/blob/main/.github/blocked-models.txt).\n\n'
            'If this is a mistake, reply here and the maintainer will take a look. Please do not open the same change again.')


def call(method, url, token, data=None):
    req = urllib.request.Request(url, method=method, data=None if data is None else json.dumps(data).encode('utf-8'),
                                 headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'model-policy'})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode('utf-8') or 'null')


def pages(url, token, limit=None):
    """Every item of a paged list, or the first `limit` pages of 100."""
    out, page = [], 1
    while limit is None or page <= limit:
        got = call('GET', f"{url}{'&' if '?' in url else '?'}per_page=100&page={page}", token)
        out += got
        if len(got) < 100:
            break
        page += 1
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
    closed = failed = 0
    for pr in pages(f'{API}/repos/{repo}/pulls?state=open', token):
        n = pr['number']
        why = exempt(pr)
        if why and not a.no_exempt:
            print(f'#{n}: skipped, {why}')
            continue
        try:                                            # one pull request failing must not stop the others
            hits = find(fields(pr, pages(f'{API}/repos/{repo}/pulls/{n}/commits', token, MAX_COMMIT_PAGES)), models)
            if not hits:
                print(f'#{n}: names no blocked model')
                continue
            print(f"#{n}: {'would close' if a.dry_run else 'closing'}: " + '; '.join(f'{m} in {w}' for w, m in hits))
            if a.dry_run:
                continue
            if close(pr, hits, repo, token):
                closed += 1
            else:
                print(f'#{n}: changed since it was listed, left for the next run')
        except (OSError, http.client.HTTPException, ValueError) as e:      # HTTP errors, timeouts, cut-off or bad replies
            failed += 1
            print(f'#{n}: failed, left for the next run: {e}')
    print(f'{closed} pull request(s) closed, {failed} failed; {len(models)} model(s) on the list')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
