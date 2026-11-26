# Backend behaviour tests: ICD-RxJS

An ICD-RxJS test opens a WebSocket to a running backend, sends ICD messages as the frontend does,
and compares the replies with expected values. Its README, `scripts/` and `.github/workflows/` say
how to set it up and run it. CI runs a stage with `scripts/run_test_stage.sh`.

## Traps

- Run Jest with `CI=true`. Without it, Jest starts watch mode and never returns. Some scripts in
  `scripts/` call `npm test` without it.
- `scripts/start_backend.sh` first stops any backend on its port. Start a local backend yourself
  (see `local-stack.md`).
- Run one test file at a time against one backend.
- CI runs only the files listed in `ICD_test_stages/*.tests`. Add a new test to a stage.
- `icdVersion` in `src/test/config.json` must equal the backend's ICD version. Otherwise the backend
  refuses the connection.
- An ICD message change: point all three carta-protobuf submodules (backend, frontend, ICD-RxJS)
  to the same commit, build the messages again in the frontend and ICD-RxJS, and raise the ICD
  version in all three when it changes.

## Done

- Set-up is done when `src/test/ACCESS_WEBSOCKET.test.ts` passes.
- A new test, of a feature or of a bug, fails on the baseline build, passes on the change, and
  passes twice in a row.
