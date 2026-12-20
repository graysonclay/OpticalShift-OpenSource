## Summary

<!-- What changed, and why. -->

## AI models used

<!-- Name every AI model that wrote or edited code in this pull request, or write "none".
     Some models are not accepted here: see "AI-written code" in CONTRIBUTING.md. -->

## Testing

- [ ] I ran `python -m unittest discover -s scripts/colorshift -p 'test_*.py' -v` locally and it passed
- [ ] If I changed `app/`: I ran `corepack pnpm typecheck` and `corepack pnpm test` in `app/` and they passed
- [ ] If I changed the planner, the image targets or the colour model: I changed the Python and the TypeScript, and regenerated the golden cases with `python scripts/colorshift/make_app_golden.py`
- [ ] I labelled every claim [sim], [slicer], [paper] or [print]
- [ ] I did not add another colour model’s code, fitted parameters, or outputs to this tree
- [ ] I did not change `LICENSE`

## Contributor License Agreement

All contributors must agree to [CLA.md](CLA.md) before this PR can be merged.

After opening this PR, please post a separate comment on the PR with this exact line:

> `I agree to the CLA in CLA.md.`

*(If this PR contains commits from multiple authors, each author must post this comment.)*
