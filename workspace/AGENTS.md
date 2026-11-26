# CARTA workspace

This folder is a CARTA workspace. CARTA is a web image viewer for radio astronomy. Its frontend
(TypeScript, React) talks to its backend (C++) over a WebSocket, in protobuf messages that the ICD
(interface control document) defines.

These docs give the direction and the traps. The repositories hold the details: read their READMEs,
Dockerfiles, CI workflows and scripts, and trust them over these docs.

## Repositories

Clone a repository into this folder, under its GitHub name, when a task needs it. Clone from
`https://github.com/CARTAvis/<name>.git`, and follow its README for submodules and branches.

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

- `carta-tools/docs/agents/local-stack.md`: building a backend or a frontend, running unit tests, starting a backend for a test, and where test images come from.
- `carta-tools/docs/agents/backend-icd-tests.md`: checking or pinning how the backend answers a message, or changing an ICD message.
- `carta-tools/docs/agents/frontend-e2e.md`: writing or running a browser test of the frontend.
- `carta-tools/docs/agents/regression-check.md`: showing that a change, such as a refactor, keeps the performance and the behaviour.

## Rules

- Work on a branch in each repository.
- A new feature or a bug fix comes with tests that show it works: unit tests, an ICD-RxJS test
  when the backend answers a message differently, and a carta_e2e_lite test when a user can see it.
- Ask the developer before downloading test images, before a run expected to take more than about
  an hour, and before dispatching a CI workflow.
- Keep local edits to test configuration, such as ICD-RxJS `src/test/config.json` or
  carta_e2e_lite `setting.env`, out of commits.
- An ICD message change spans carta-protobuf, carta-backend, carta-frontend and ICD-RxJS. The last
  three pin carta-protobuf as a submodule, and all three must point to the same commit.
