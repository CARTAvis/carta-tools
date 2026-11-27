# CARTA workspace

This folder is a CARTA workspace. CARTA is a web image viewer for radio astronomy. Its frontend
(TypeScript, React) talks to its backend (C++) over a WebSocket, in protobuf messages that the ICD
(interface control document) defines.

These docs give the direction and the traps. The repositories hold the details: read their READMEs,
Dockerfiles, CI workflows and scripts, and trust them over these docs.

## Repositories

Clone a repository into this folder, under its GitHub name, when a task needs it. Clone it from the
CARTAvis organisation on GitHub, the way carta-tools was cloned, and follow its README for
submodules and branches.

| Repository | What it is |
|---|---|
| carta-frontend | The web client |
| carta-backend | The image server. Fetch its submodules with `git submodule update --init`, not `--recursive` |
| carta-protobuf | The ICD messages, a submodule of carta-frontend, carta-backend and ICD-RxJS |
| schemas | The JSON schemas of workspaces, layouts and preferences, a submodule of carta-frontend and carta-backend. Both check a saved workspace against it |
| ICD-RxJS | Behaviour and performance tests of the backend, through ICD messages |
| carta_e2e_lite | Playwright tests of the frontend with a real backend. From `loveluthien/carta_e2e_lite` until it moves to CARTAvis |
| carta_robot_test | Older Robot Framework browser tests: a catalogue of user behaviours |
| carta-python | Python scripting of a running session |
| carta-controller | The multi-user server that starts a backend for each user |
| carta-casacore | The casacore build that the backend needs |
| carta-zarr | The library that the backend reads Zarr images with |
| emsdk | The Emscripten SDK that builds the frontend's WebAssembly. From `emscripten-core/emsdk` |
| carta-tools | These docs, and converters such as fits2zarr |

## Docs

Paths are relative to this folder. Read the doc that matches the task before starting it:

- `carta-tools/docs/agents/local-stack.md`: setting up a new machine, building a backend or a frontend, running unit tests, starting a backend for ICD-RxJS, and where test images come from.
- `carta-tools/docs/agents/backend-icd-tests.md`: writing or running an ICD-RxJS test, for a backend feature or bug fix, or changing an ICD message.
- `carta-tools/docs/agents/frontend-changes.md`: changing the frontend, and what else such a change touches.
- `carta-tools/docs/agents/frontend-e2e.md`: writing or running a carta_e2e_lite browser test, for a frontend feature or bug fix.
- `carta-tools/docs/agents/regression-check.md`: showing that a change, such as a refactor, keeps the performance and the behaviour.

## Rules

- Before working in a repository, read its own `AGENTS.md` and `CLAUDE.md`, if it has them. They
  win over these docs on how to build, test and write code in that repository. The rules below
  still hold.
- Keep one clone of each repository in this folder, under its GitHub name. When the clone has
  uncommitted changes or is on another task's branch, or a task needs a second build, work in a git
  worktree of the clone, in a folder of its own under `worktrees/<repository>/`.
- A new worktree has no submodules, no installed packages, no build, and no settings files that git
  ignores, such as carta_e2e_lite `setting.env`. Set them up again there.
- Install packages in each worktree, such as with `npm ci`. Do not link `node_modules` to another
  checkout. carta-frontend links `node_modules/carta-schemas` to `../schemas`, so a shared
  `node_modules` tests and builds with the schemas of the other checkout.
- To save a slow build that rarely changes, such as the frontend's WebAssembly libraries in
  `wasm_libs/built`, copy it from another worktree. Do not link it: a branch that changes it would
  change the other worktree too.
- A worktree separates files, not ports. Give each backend its own port, and check which build
  answers on a port before trusting a test result.
- Never commit to a repository's default branch. Work on a branch. Write code, commits, issues and
  pull requests in English.
- A new feature or a bug fix comes with tests that show it works: unit tests, an ICD-RxJS test
  when the backend answers a message differently, and a carta_e2e_lite test when a user can see it.
- Each new test fails on the baseline build (the commit the change branches from), for the reason
  that the change addresses. It passes on the change, twice in a row.
- Ask the developer before downloading test images, before a run expected to take more than about
  an hour, and before dispatching a CI workflow.
- Ask the developer before pushing a branch, before a force-push, and before opening or commenting
  on an issue or a pull request. Open it in the repository that owns the code. For code in a
  submodule, that is the submodule's repository. Never turn on auto-merge or add a pull request to a
  merge queue unless the developer asks.
- In a stack of pull requests, each branching from the one below, ask which branch a fix goes to.
  A change to a lower branch must also reach every branch above it.
- Keep local edits that suit only this machine out of commits, such as ICD-RxJS
  `src/test/config.json` or local paths in a `CMakeLists.txt`.
- An ICD message change spans carta-protobuf, carta-backend, carta-frontend and ICD-RxJS, with one
  pull request in each. Each pull request names the others. See
  `carta-tools/docs/agents/backend-icd-tests.md`.
- A schema change spans schemas, carta-frontend and carta-backend. Push schemas first, then point
  both submodules at that commit. A backend with older schemas can reject a workspace that has the
  new fields.
