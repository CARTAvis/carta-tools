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
- `carta-tools/docs/agents/frontend-e2e.md`: writing or running a carta_e2e_lite browser test, for a frontend feature or bug fix.
- `carta-tools/docs/agents/regression-check.md`: showing that a change, such as a refactor, keeps the performance and the behaviour.

## Rules

- Never commit to a repository's default branch. Work on a branch.
- A new feature or a bug fix comes with tests that show it works: unit tests, an ICD-RxJS test
  when the backend answers a message differently, and a carta_e2e_lite test when a user can see it.
- Each new test fails on the baseline build (the commit the change branches from), for the reason
  that the change addresses. It passes on the change, twice in a row.
- Ask the developer before downloading test images, before a run expected to take more than about
  an hour, and before dispatching a CI workflow.
- Keep local edits to tracked test configuration, such as ICD-RxJS `src/test/config.json`, out of
  commits.
- An ICD message change spans carta-protobuf, carta-backend, carta-frontend and ICD-RxJS. See
  `carta-tools/docs/agents/backend-icd-tests.md`.
