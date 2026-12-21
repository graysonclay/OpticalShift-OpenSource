#!/usr/bin/env python3
"""Add `area: ...` labels to open pull requests from the files they change (CONTRIBUTING.md, "Area labels").

The rules are in RULES. A pull request gets every label whose rule matches one of its changed files (a renamed
file counts under its old and its new name). The script only adds labels, never removes one, and never adds back a
label that someone removed from that pull request.

Bounded: it looks only at the MAX_PRS pull requests updated most recently, and only those updated in the last
SINCE_HOURS hours; it reads at most MAX_FILE_PAGES pages of changed files each. It never checks out or runs a pull
request's code, and it talks to nothing but the GitHub API.

Runs in GitHub Actions from main (.github/workflows/area-labels.yml). Needs GITHUB_TOKEN and GITHUB_REPOSITORY.

usage: area_labels.py [--dry-run] [--since-hours H]
"""
import argparse
import datetime
import http.client
import json
import os
import posixpath
import sys
import urllib.request

API = 'https://api.github.com'
MAX_PRS = 50
MAX_FILE_PAGES = 3                          # 100 files a page
MAX_EVENT_PAGES = 3
SINCE_HOURS = 24
PLANNER_TS = {f'app/src/opticalshift/{name}.ts' for name in ('planner', 'targets', 'walls', 'plate')}
OPTICS = {'optics.py', 'optics.ts', 'OPTICS.md'}
# (label, does this changed path belong to it?)
RULES = (
    ('area: app', lambda p: p.startswith('app/')),
    ('area: planner', lambda p: p.startswith(('research/colorshift/view/', 'research/colorshift/image/')) or p in PLANNER_TS),
    ('area: optics', lambda p: posixpath.basename(p) in OPTICS),
    ('area: checkers', lambda p: p.startswith('scripts/colorshift/')),
    ('area: ci', lambda p: p.startswith('.github/')),
    ('area: docs', lambda p: p.endswith('.md')),
)
LABELS = tuple(label for label, _ in RULES)


def areas(paths):
    """The labels for a set of changed paths, in RULES order."""
    return [label for label, rule in RULES if any(rule(p) for p in paths)]


def changed(files):
    """Every path a pull request touches: each file's name, and its old name when it was renamed."""
    out = set()
    for f in files:
        out.update(x for x in (f.get('filename'), f.get('previous_filename')) if x)
    return out


def removed(events):
    """Labels someone took off this pull request."""
    return {(e.get('label') or {}).get('name') for e in events if e.get('event') == 'unlabeled'}


def recent(prs, now, hours):
    """The open pull requests updated in the last `hours` hours, most recent first, at most MAX_PRS."""
    since = now - datetime.timedelta(hours=hours)
    out = [p for p in prs if parse(p.get('updated_at')) >= since]
    return out[:MAX_PRS]


def parse(stamp):
    try:
        return datetime.datetime.strptime(stamp or '', '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)


def label(pr, repo, token, dry_run=False):
    """The labels added (or that would be) to one pull request."""
    n = pr['number']
    have = {(x.get('name') or '') for x in pr.get('labels') or []}
    want = [x for x in areas(changed(pages(f'{API}/repos/{repo}/pulls/{n}/files', token, MAX_FILE_PAGES))) if x not in have]
    if not want:
        return []
    gone = removed(pages(f'{API}/repos/{repo}/issues/{n}/events', token, MAX_EVENT_PAGES))
    want = [x for x in want if x not in gone]
    if want and not dry_run:
        call('POST', f'{API}/repos/{repo}/issues/{n}/labels', token, {'labels': want})
    return want


def call(method, url, token, data=None):
    req = urllib.request.Request(url, method=method, data=None if data is None else json.dumps(data).encode('utf-8'),
                                 headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'area-labels'})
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


def main(argv=None, now=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--dry-run', action='store_true', help='report what would be added and change nothing')
    ap.add_argument('--since-hours', type=float, default=SINCE_HOURS, help='look at pull requests updated this recently')
    a = ap.parse_args(argv)
    token, repo = os.environ['GITHUB_TOKEN'], os.environ['GITHUB_REPOSITORY']
    now = now or datetime.datetime.now(datetime.timezone.utc)
    listed = call('GET', f'{API}/repos/{repo}/pulls?state=open&sort=updated&direction=desc&per_page={MAX_PRS}&page=1', token)
    added = failed = 0
    for pr in recent(listed, now, a.since_hours):
        n = pr['number']
        try:                                            # one pull request failing must not stop the others
            got = label(pr, repo, token, a.dry_run)
            print(f"#{n}: {'would add' if a.dry_run else 'added'} {', '.join(got)}" if got else f'#{n}: nothing to add')
            added += bool(got)
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as e:
            failed += 1
            print(f'#{n}: failed, left for the next run: {e}')
    print(f'{added} pull request(s) labelled, {failed} failed')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
