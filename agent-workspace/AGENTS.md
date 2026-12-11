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
| carta-backend | The image server |
| carta-protobuf | The ICD messages, a submodule of carta-frontend, carta-backend and ICD-RxJS |
| schemas | The JSON schemas of workspaces, layouts and preferences, a submodule of carta-frontend, carta-backend and carta-controller. Each checks a saved workspace against it |
| ICD-RxJS | Behaviour and performance tests of the backend, through ICD messages |
| carta_e2e_lite | Playwright tests of the frontend with a real backend. From `loveluthien/carta_e2e_lite` until it moves to CARTAvis |
| carta_robot_test | Older Robot Framework browser tests: a catalogue of user behaviours |
| carta-python | Python scripting of a running session |
| carta-controller | The multi-user server that starts a backend for each user |
| carta-casacore | The casacore build that the backend needs |
| carta-zarr | The library that the backend reads Zarr images with |
| fits2idia | Converts FITS to IDIA HDF5. Install a package of it, as its README says |
| emsdk | The Emscripten SDK that builds the frontend's WebAssembly. From `emscripten-core/emsdk` |
| carta-tools | These docs, and converters such as fits2zarr |

## Docs

Paths are relative to this folder. Read the doc that matches the task before starting it:

- `carta-tools/agent-workspace/guides/local-stack.md`: setting up a new machine in order, rebuilding after a system package changes, starting a backend for ICD-RxJS, and where test images come from.
- `carta-tools/agent-workspace/guides/backend-icd-tests.md`: writing or running an ICD-RxJS test, for a backend feature or bug fix, or changing an ICD message.
- `carta-tools/agent-workspace/guides/frontend-e2e.md`: writing or running a carta_e2e_lite browser test, for a frontend feature or bug fix.
- `carta-tools/agent-workspace/guides/regression-check.md`: showing that a change, such as a refactor, keeps the performance and the behaviour.

## Rules

- Before working in a repository, read `carta-tools/agent-workspace/repos/<repository>.md`, if there is one,
  and the repository's own `AGENTS.md` and `CLAUDE.md`, if it has them. The repository's own files
  win over carta-tools on how to build, test and write code in that repository. The rules below
  still hold.
- Keep one clone of each repository in this folder, under its GitHub name. When the clone has
  uncommitted changes or is on another task's branch, or a task needs a second build, work in a git
  worktree of the clone, in a folder of its own under `worktrees/<repository>/`, such as
  `git -C carta-frontend worktree add ../worktrees/carta-frontend/<task> <branch>`.
- A new worktree has no submodules, no installed packages, no build, and no settings files that git
  ignores, such as carta_e2e_lite `setting.env`. Set them up again there.
- Install packages in each worktree, such as with `npm ci`. Do not link `node_modules` to another
  checkout. carta-frontend links `node_modules/carta-schemas` to `../schemas`, so a shared
  `node_modules` builds with the schemas of the other checkout.
- To save a slow build that rarely changes, copy it from another worktree, such as the frontend's
  WebAssembly libraries (`wasm_libs/built` and `wasm_libs/zstd/build/standalone_zstd.a`). Do not
  link it: a branch that changes it would change the other worktree too.
- Never rebuild in place a build that other runs use, such as a dev build that a backend serves
  with `--frontend_folder`. A rebuild deletes `build/` while a run may still serve it. Build a newer
  commit in a new worktree named after it, such as `worktrees/carta-frontend/dev-<sha>`, and point
  a link at the one to use: `ln -sfn dev-<sha> worktrees/carta-frontend/dev-current`.
- Install a library that other builds link, such as carta-zarr for the backend, into a folder in
  this workspace named after its commit, such as `worktrees/carta-zarr/prefix-<sha>`. Do not
  install it into a temporary folder such as `/tmp`, and do not install a newer version over it.
  A build that links a removed or replaced library fails when it starts or rebuilds.
- A worktree separates files, not ports. Give each backend its own port. Check that the port is
  free first, such as with `lsof -i :<port>`, and check which build answers on a port before
  trusting a test result.
- Never commit to a repository's default branch. Work on a branch from it. In most CARTA
  repositories the default branch is `dev`.
- Write code, commits, issues and pull requests in English.
- A new feature or a bug fix comes with tests that show it works: unit tests, an ICD-RxJS test
  when the change adds a message, uses a message in a new way, or adds or changes a message flow,
  and a carta_e2e_lite test when a user can see it. A fix that only changes the values in a message
  needs no ICD-RxJS test.
- Each new test fails on the baseline build (the commit the change branches from), for the reason
  that the change addresses. It passes on the change, twice in a row.
- To check that a new test fails on the baseline, you can revert only the code change in the same
  folder, keep the test, rebuild and run it, then restore the change. Build the baseline in its own
  worktree instead when the branch holds other changes, or when the change touches submodules,
  build settings or dependencies.
- Ask the developer before downloading test images, before a run expected to take more than about
  an hour, and before dispatching a CI workflow.
- Ask the developer before installing system packages, before stopping a process that you did not
  start, and before a run that changes files outside this folder, such as `~/.carta`. A package
  install can upgrade a library that a build links to: rebuild it afterwards (see
  `carta-tools/agent-workspace/guides/local-stack.md`).
- Ask the developer before removing or rebuilding a folder that you did not create. Before
  removing or rebuilding any folder, check that no process uses it, such as with
  `lsof +D <folder>`, and that `<folder>/.in-use/` holds no file of a running process.
- When several agents share this workspace, mark a build while a run uses it: put a file in
  `<folder>/.in-use/`, named after your session, with your process id and the start time. Remove it
  when the run ends.
- Ask the developer before the first push of a branch and before every force-push. Also ask before
  anything else that others see on GitHub: creating, editing, commenting on, closing or merging an
  issue or a pull request, requesting reviewers, or deleting a remote branch.
- Open an issue or a pull request in the repository that owns the code. For code in a submodule,
  that is the submodule's repository. Never turn on auto-merge or add a pull request to a merge
  queue unless the developer asks.
- In a stack of pull requests, each branching from the one below, ask which branch a fix goes to.
  A change to a lower branch must also reach every branch above it.
- Keep local edits that suit only this machine out of commits, such as ICD-RxJS
  `src/test/config.json` or local paths in a `CMakeLists.txt`.
- An ICD message change spans carta-protobuf, carta-backend, carta-frontend and ICD-RxJS, with one
  pull request in each. Each pull request names the others. See
  `carta-tools/agent-workspace/guides/backend-icd-tests.md`.
- A schema change spans schemas, carta-frontend, carta-backend and carta-controller. The schemas
  commit must be on GitHub before the submodules point at it. A backend or a controller with older
  schemas can reject a workspace that has the new fields.
- A saved workspace goes to one of three places: the backend (files under `~/.carta/config`), the
  controller (MongoDB), or the browser's local storage. The controller limits the size of a
  request, and local storage limits the total size. The backend and the controller each check the
  schema. See `carta-tools/agent-workspace/repos/carta-controller.md`.
- A change to sign-in, tokens or the scripting proxy of carta-controller also touches carta-python.
  See `carta-tools/agent-workspace/repos/carta-controller.md`.
