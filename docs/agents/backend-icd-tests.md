# Backend behaviour tests: ICD-RxJS

An ICD-RxJS test opens a WebSocket to a running backend, sends ICD messages as the frontend does,
and compares the replies with expected values. Its README, `scripts/` and `.github/` say how to set
it up and run it. Its own CI runs a stage with `scripts/run_test_stage.sh`.

## Traps

- Run Jest with `CI=true`. Without it, Jest starts watch mode and never returns. Some scripts in
  `scripts/` call `npm test` without it.
- `scripts/start_backend.sh` first stops any backend on its port, and reads the images from the
  fixed folder `/images`. Start a local backend yourself (see `local-stack.md`).
  `run_test_stage.sh` calls it to restart a backend that crashed.
- The tests read `serverURL0` in `src/test/config.json`. The README's `serverURL` is not read.
- `icdVersion` in `src/test/config.json` must equal the backend's ICD version. Otherwise the backend
  answers `REGISTER_VIEWER` with `success` false, and every test fails.
- CI runs only the files listed in `ICD_test_stages/*.tests`. Add a new test to a stage.
- An ICD message change: point all three carta-protobuf submodules (backend, frontend, ICD-RxJS)
  to the same commit, pushed to carta-protobuf. Build the messages again in the frontend and
  ICD-RxJS. When the ICD version changes, raise it in all three.

## Done

Set-up is done when `src/test/ACCESS_CARTA_DEFAULT.test.ts` passes, and one test file that opens an
image passes.
