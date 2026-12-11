# Backend behaviour tests: ICD-RxJS

An ICD-RxJS test opens a WebSocket to a running backend, sends ICD messages as the frontend does,
and compares the replies with expected values. Its README, `scripts/` and `.github/` say how to set
it up and run it. Its own CI runs a stage with `scripts/run_test_stage.sh`.

## Traps

- Run Jest with `CI=true`. Without it, Jest starts watch mode and never returns. Some scripts in
  `scripts/` call `npm test` without it.
- Start a local backend yourself (see `carta-tools/agent-workspace/guides/local-stack.md`). Do not use `scripts/start_backend.sh`: it
  stops any backend on its port, and reads the images from the fixed folder `/images`.
  `run_test_stage.sh` calls it when the backend crashes.
- The tests read `serverURL0` in `src/test/config.json`. The README's `serverURL` is not read.
- `icdVersion` in `src/test/config.json` must equal the backend's ICD version. Otherwise the backend
  answers `REGISTER_VIEWER` with `success` false, and every test fails.
- CI runs only the files listed in `ICD_test_stages/*.tests`. Add a new test to a stage.
- A backend change that keeps the messages and their flow, such as one that makes the backend
  faster, needs no new ICD-RxJS test. It can still break existing tests:
  - A test that compares a double exactly, or byte by byte. Its last digits change when a sum
    runs in another order.
  - A test that waits for a number of progress messages. The number depends on how fast the
    backend is.

  Run the tests that use the changed code. Fix the ones that break, in an ICD-RxJS pull request
  that the backend pull request names.
- An ICD message change: the carta-protobuf commit must be on GitHub before the three submodules
  (backend, frontend, ICD-RxJS) point at it. Build the messages again in the frontend and ICD-RxJS.
- When the ICD version changes, raise it in all three: `ICD_VERSION` in the backend's
  `src/Util/Message.h`, `IcdVersion` in the frontend's `src/services/BackendService.ts`, and
  `icdVersion` in ICD-RxJS `src/test/config.json`.

## Done

Set-up is done when `src/test/ACCESS_CARTA_DEFAULT.test.ts` passes, and one test file that opens an
image passes.
