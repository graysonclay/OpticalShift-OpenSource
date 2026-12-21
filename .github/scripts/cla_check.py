#!/usr/bin/env python3
"""Set the `cla` commit status on every open pull request (CLA.md, CONTRIBUTING.md).

For each open pull request it reads, through the GitHub API:

- who opened it, and the GitHub account linked to the author of each commit (the first 250 commits: GitHub lists
  no more for a pull request);
- its comments, to find, for each of those accounts, a comment of their own with the line SIGN on it.

Then it sets a commit status named `cla` on the pull request's head commit:

- success: everyone who has to agree has done so (or nobody has to);
- pending: someone has not agreed yet; the status names them;
- failure: a commit's author email is not linked to any GitHub account, so nobody can agree for it, or the pull
  request has too many commits to read.

The repository owner and known bots (BOTS) need not agree. Each agreement found is logged with the comment's id and
when it was posted. Known limits: a comment edited after it was posted counts as it reads now; co-authors named only
in a commit message trailer are not read (the maintainer checks those by hand).

It never checks out or runs a pull request's code, and it talks to nothing but the GitHub API. A head commit that
already has a `cla` success is skipped, so a quiet run costs one request a pull request.

Runs in GitHub Actions from main (.github/workflows/cla.yml). Needs GITHUB_TOKEN and GITHUB_REPOSITORY.

usage: cla_check.py [--dry-run]
"""
import argparse
import http.client
import json
import os
import re
import sys
import urllib.request

API = 'https://api.github.com'
SIGN = 'I agree to the CLA in CLA.md.'
CONTEXT = 'cla'
BOTS = {'dependabot[bot]', 'github-actions[bot]'}
MAX_COMMIT_PAGES = 3                        # 100 commits a page; GitHub stops at 250 for a pull request
MAX_COMMITS = 250
MAX_COMMENT_PAGES = 10
MAX_DESCRIPTION = 140                       # GitHub's limit for a status description


def guide(repo):
    return f'https://github.com/{repo}/blob/main/CONTRIBUTING.md#contributor-license-agreement-cla'


def signs(body):
    """True when a comment has the agreement as plain text on a line of its own. Marked as a quote ('>', and the
    lines GitHub shows inside that quote) or as code it counts only when the comment says nothing else, since people
    paste it that way from CONTRIBUTING.md; beside other words it is a quote of the line, which may be there to
    question or refuse it. An HTML comment block, which nobody sees on the page, never counts."""
    said, fence, hidden, quoted = [], None, False, False
    for line in (body or '').splitlines():
        if fence is None and (hidden or re.match(r' {0,3}<!--', line)):
            hidden = '-->' not in line
            continue
        mark = re.match(r' {0,3}(`{3,}(?!.*`)|~{3,})', line)
        if mark and fence is None:
            fence, quoted = mark.group(1), False
        elif mark and mark.group(1)[0] == fence[0] and len(mark.group(1)) >= len(fence) and not line.strip(' `~'):
            fence = None
        else:
            # a line right under a quoted one belongs to that quote; a blank line ends it
            quoted = fence is None and bool(line.strip()) and (quoted or line.lstrip().startswith('>'))
            if fence is None and not quoted and re.fullmatch(r' {0,3}' + re.escape(SIGN) + r'\s*', line):
                return True
            text = line.strip().lstrip('>').strip().strip('`').strip()
            if text:
                said.append(text)
    return said == [SIGN]


def needed(pr, commits, owner):
    """(logins that must agree, in first-seen order; short shas of commits with no linked GitHub account)."""
    logins, unlinked = [], []

    def add(login):
        if login and login.lower() != owner.lower() and login not in BOTS and login not in logins:
            logins.append(login)

    if pr.get('author_association') != 'OWNER':
        add((pr.get('user') or {}).get('login'))
    for c in commits:
        login = (c.get('author') or {}).get('login')
        if login:
            add(login)
        else:
            unlinked.append(str(c.get('sha'))[:7])
    return logins, unlinked


def agreements(comments, logins):
    """{login: comment} with each login's first comment that signs."""
    want = {x.lower(): x for x in logins}
    found = {}
    for c in comments:
        who = ((c.get('user') or {}).get('login') or '').lower()
        if who in want and want[who] not in found and signs(c.get('body')):
            found[want[who]] = c
    return found


def short(text):
    return text if len(text) <= MAX_DESCRIPTION else text[:MAX_DESCRIPTION - 3].rstrip() + '...'


def verdict(logins, unlinked, found, too_many=False):
    """(state, description) for the status."""
    if too_many:
        return 'failure', short(f'{MAX_COMMITS} or more commits: too many to check. Squash or split the pull request.')
    if unlinked:
        return 'failure', short(f"Commit {', '.join(unlinked)}: author email not linked to a GitHub account. "
                                'Recommit with an email linked to your account.')
    missing = [x for x in logins if x not in found]
    if missing:
        return 'pending', short(f"Waiting for {', '.join('@' + x for x in missing)} to comment, as plain text: {SIGN}")
    if not logins:
        return 'success', 'No CLA needed: the owner or a known bot wrote this.'
    return 'success', short(f"Agreed: {', '.join('@' + x for x in logins)}")


def current(repo, sha, token):
    """The latest `cla` status on a commit, or None."""
    got = call('GET', f'{API}/repos/{repo}/commits/{sha}/status?per_page=100', token)
    for s in (got or {}).get('statuses') or []:
        if s.get('context') == CONTEXT:
            return s
    return None


def check(pr, repo, token, dry_run=False):
    """Work out and set the status for one pull request. Returns the (state, description) it set or would set,
    or None when the head commit already has a success."""
    n, sha = pr['number'], pr['head']['sha']
    before = current(repo, sha, token)
    if before and before.get('state') == 'success':
        return None
    commits = pages(f'{API}/repos/{repo}/pulls/{n}/commits', token, MAX_COMMIT_PAGES)
    logins, unlinked = needed(pr, commits, repo.split('/')[0])
    found = {}
    if logins:
        found = agreements(pages(f'{API}/repos/{repo}/issues/{n}/comments', token, MAX_COMMENT_PAGES), logins)
    for login, c in found.items():
        print(f"#{n}: @{login} agreed in comment {c.get('id')} posted {c.get('created_at')}"
              + (f" (edited {c.get('updated_at')})" if c.get('updated_at') not in (None, c.get('created_at')) else ''))
    state, description = verdict(logins, unlinked, found, too_many=len(commits) >= MAX_COMMITS)
    if before and (before.get('state'), before.get('description')) == (state, description):
        return state, description
    if not dry_run:
        call('POST', f'{API}/repos/{repo}/statuses/{sha}', token,
             {'state': state, 'context': CONTEXT, 'description': description, 'target_url': guide(repo)})
    return state, description


def call(method, url, token, data=None):
    req = urllib.request.Request(url, method=method, data=None if data is None else json.dumps(data).encode('utf-8'),
                                 headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'cla-check'})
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
    ap.add_argument('--dry-run', action='store_true', help='report what would be set and change nothing')
    a = ap.parse_args(argv)
    token, repo = os.environ['GITHUB_TOKEN'], os.environ['GITHUB_REPOSITORY']
    done = failed = 0
    for pr in pages(f'{API}/repos/{repo}/pulls?state=open', token):
        n = pr['number']
        try:                                            # one pull request failing must not stop the others
            got = check(pr, repo, token, a.dry_run)
            print(f'#{n}: already agreed at this commit' if got is None else f'#{n}: {got[0]}: {got[1]}')
            done += 1
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as e:
            failed += 1
            print(f'#{n}: failed, left for the next run: {e}')
    print(f'{done} pull request(s) checked, {failed} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
