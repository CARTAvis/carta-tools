# carta-frontend

This file is written as the repository's own `AGENTS.md`. It lives in carta-tools until the
repository keeps one.

## Build

- The WebAssembly libraries need Emscripten. Clone emsdk into the workspace, and install and
  activate the version in the image tag of `build_wasm_libs_docker.sh`. Source `emsdk_env.sh` in the
  shell before a build. With Docker, the README's Docker commands do the same without emsdk.
- The WebAssembly libraries need a build only once, and again when they change. The dev server
  builds neither the WebAssembly nor the protobuf messages. Build the libraries, then run a full
  build, before the first start.
- `npm run build` also builds the WebAssembly wrappers and the protobuf messages, so it needs
  Emscripten. After a change to TypeScript only, `npm run link-schemas` and `npm run build-ts` are
  enough.
- `npm run link-schemas` links `node_modules/carta-schemas` to `../schemas`. The unit tests and the
  build read the schemas through this link, so check where it points before trusting a result
  about a schema.

## Test and lint

- `npm test` runs the unit tests, with the runner that `package.json` names.
- Lint with `npm run check-eslint` and `npm run checkformat`. There is no `npm run lint`. The
  `.husky/pre-push` hook checks the formatting again before a push.
- A change that a user can see also needs a carta_e2e_lite test. See
  `carta-tools/docs/agents/frontend-e2e.md`.

## What a change also touches

- **Workspaces.** A workspace saves a session so that another user, on another machine, sees the
  same thing and gets the same results from it. A change that adds state to a session, or a
  preference that changes what the user makes next, decides how a workspace saves and restores it.
  Declare the new fields in the workspace schema in `schemas/`, and test the save and the restore.
- **Scripting.** carta-python drives the frontend through `AppStore` and its enums.
  `npm run check-python-api` and `npm run check-python-enum` check a carta-python manifest
  (`--manifest FILE`) against them. carta-python does not keep the manifest on its default branch
  yet: ask the developer where it is.
- **Changelog.** `CHANGELOG.md` is for users. Describe what a user sees, and link the issue as the
  other entries do. Leave out schemas and other internals.
- **User docs.** `docs_website/docs/` documents the next release. Leave `versioned_docs/` as it is:
  it documents released versions.

## Pull requests

`.github/pull_request_template.md` lists what a pull request covers. Fill in each item, or say why it
does not apply.

## Done

The checks above pass, the unit tests pass, and the tests that the workspace's `AGENTS.md` asks for
are in place.
