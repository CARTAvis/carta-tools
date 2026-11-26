**Description**

* What is added, changed or fixed? Mention the linked issue(s), if any.
* Which tool does it change? Give a brief summary of how.
* Does another repository depend on this change (e.g. carta-zarr's test-set builder)?
* Is there anything else that reviewers should know (e.g. how it was measured, or exactly how to reproduce the issue)?

**Checklist**

- [ ] the tool's `CHANGELOG.md` updated / no changelog update needed
- [ ] the tool's `VERSION` raised for a release / no release
- [ ] tests added or updated / no test change needed
- [ ] the tool's README updated / no documentation change needed
- [ ] the lockfile updated with `uv lock --script` / dependencies unchanged
- [ ] `uvx ruff check .` and `uvx ruff format --check .` pass
- [ ] no machine paths, host names or credentials in the scripts or docs
- [ ] added reviewers and assignee
