# Changing the frontend

carta-frontend's `.github/pull_request_template.md` lists what a pull request must cover. This doc
explains the parts that are easy to miss.

## Checks

- Lint with `npm run check-eslint` and `npm run checkformat`. There is no `npm run lint`. The
  `.husky/pre-push` hook checks the formatting again before a push.
- `npm run link-schemas` links `node_modules/carta-schemas` to `../schemas`. The unit tests and the
  build read the schemas through this link, so check where it points before trusting a result
  about a schema.

## What a change also touches

- **Workspaces.** A workspace saves a session so that another user, on another machine, sees the
  same thing and gets the same results from it. A change that adds state to a session, or a
  preference that changes what the user makes next, decides how a workspace saves and restores it.
  Declare the new fields in the workspace schema in `schemas/`, and test the save and the restore.
- **Scripting.** carta-python drives the frontend through `AppStore` and its enums. A change to them
  can break it: run `npm run check-python-api` and `npm run check-python-enum`, and change
  carta-python with it when they fail.
- **Changelog.** `CHANGELOG.md` is for users. Describe what a user sees, and link the issue as the
  other entries do. Leave out schemas and other internals.
- **User docs.** `docs_website/docs/` documents the next release. Leave `versioned_docs/` as it is:
  it documents released versions.

## Done

The checks above pass, the unit tests pass, and the tests that the workspace's `AGENTS.md` asks for
are in place.
