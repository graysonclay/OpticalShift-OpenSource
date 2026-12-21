# Security policy

## Supported versions

| Version | Supported |
|---|---|
| `main` | Yes |
| The latest release (see [Releases](https://github.com/graysonclay/OpticalShift-OpenSource/releases) and [CHANGELOG.md](CHANGELOG.md)) | Yes |
| Older releases | No: update to the latest release |

Fixes land on `main` first and go out in the next release.

## Reporting a vulnerability

Please report security issues privately. Do **not** open a public GitHub issue, pull request, or discussion for a vulnerability.

Use one of these channels:

1. **GitHub private vulnerability reporting:** on this repository, open **Security → Report a vulnerability** (GitHub private advisory).
2. **Email:** [admin@cmykforge.org](mailto:admin@cmykforge.org)

Include as much of the following as you can:

- a description of the issue and its impact
- steps to reproduce
- the release or commit you found it on, and the affected files or commands
- any suggested fix, if you have one

## What to expect

- The maintainer aims to acknowledge your report within 7 days.
- The maintainer will investigate, tell you whether the report is accepted, and work on a fix. You will hear how it is going at least every 14 days until it is resolved.
- Please give a reasonable window to fix the issue before any public disclosure. Once a fix is released, the advisory credits you unless you ask not to be named.

This is a one-maintainer project, so these are aims, not guarantees.

## Scope

This policy covers the OpticalShift source in this repository: the app, plate generators, the rib model, the open colour model, checkers, the GitHub workflows and their scripts, and related files. Reports about a third-party slicer, printer firmware, or a separate CMYKForge product should still go to the same private channels so they can be routed.

## Public issues

Use public issues for ordinary bugs and feature requests. Keep vulnerability details out of those threads.
