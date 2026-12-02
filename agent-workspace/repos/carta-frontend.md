# carta-frontend

## Build

- The WebAssembly libraries need Emscripten. Clone emsdk into the workspace, and install and
  activate the version in the image tag of `build_wasm_libs_docker.sh`. Source `emsdk_env.sh` in the
  shell before a build. With Docker, the README's Docker commands do the same without emsdk.
- The WebAssembly libraries need a build only once, and again when they change. The dev server
  builds neither the WebAssembly nor the protobuf messages. Build the libraries, then run a full
  build, before the first start.
- `npm run build` also builds the WebAssembly wrappers and the protobuf messages, so it needs
  Emscripten. After a change to TypeScript only, `npm run build-ts` is enough.
- `npm run link-schemas` links `node_modules/carta-schemas` to `../schemas`. Run it once after
  `npm ci`. The build reads the schemas through this link, and the unit tests read `schemas/`
  directly, so the two can disagree. Check where the link points before trusting a build.
- `npm start` serves the frontend on port 3000. Choose the backend with
  `?socketUrl=ws://localhost:<port>`.

## Test and lint

- Lint with `npm run check-eslint` and `npm run checkformat`. There is no `npm run lint`.
- The husky hooks need installed packages. `pre-commit` runs Prettier and `eslint --fix` on the
  staged files. A commit that touches `docs_website/` also needs `npm --prefix docs_website install`.
  `pre-push` runs ESLint, the format check and all unit tests, so a push takes a few minutes. Do not
  skip the hooks with `--no-verify`.
- A change that a user can see also needs a carta_e2e_lite test. See
  `carta-tools/agent-workspace/guides/frontend-e2e.md`.

## What a change also touches

- **Workspaces.** A workspace saves a session so that another user, on another machine, sees the
  same thing and gets the same results from it. When a change adds session state, or a preference
  that changes what the user makes next, decide how a workspace saves and restores it. Declare the
  new fields in the workspace schema in `schemas/`, and test the save and the restore.
- **Where workspaces go.** `ApiService` saves user data through the server's `/api/database` when
  the runtime config from `/config` has an `apiAddress`. It saves it in the browser's local storage
  when the runtime config has none. The server is the backend, or the controller when a controller
  serves the frontend. Under `npm start` there is no `/config`, so saves go to local storage, and
  no server checks them. A change that makes a workspace larger, or changes what it saves, must work
  with all three: the controller limits the size of a request, the backend and the controller check
  the schema, and local storage holds about 5 MB for each site, for all saved workspaces together.
  See `carta-tools/agent-workspace/repos/carta-controller.md`.
- **Scripting.** carta-python drives the frontend through `AppStore` and its enums.
  `npm run check-python-api` and `npm run check-python-enum` check a carta-python manifest
  against them: `npm run check-python-api -- --manifest FILE`. carta-python does not keep the manifest on its default branch
  yet: ask the developer where it is.
- **Changelog.** `CHANGELOG.md` is for users. Describe what a user sees, and link the issue as the
  other entries do. Leave out schemas and other internals.
- **Developer docs.** `docs_website/docs/` documents the next release for developers, with the
  contributing guide and the code snippet tutorial. The user manual is in `CARTAvis/manual_source`. Leave `versioned_docs/` as it is:
  it documents released versions.

## Pull requests

`.github/pull_request_template.md` lists what a pull request covers. Fill in each item, or say why it
does not apply.

## Done

The checks above pass, the unit tests pass, and the tests that the workspace's `AGENTS.md` asks for
are in place.
