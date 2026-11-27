# Frontend browser tests: carta_e2e_lite

carta_e2e_lite holds the Playwright tests of the frontend with a real backend. Its README says how
to set it up and run it, its `AGENTS.md` says how to write a test, and `test-plans/` lists what each
widget's tests cover.

- carta_robot_test is the older suite. Read its `.robot` files as a catalogue of what users do, and
  of what to check, when a behaviour has no test in carta_e2e_lite yet.
- A robot locator `data:testid:x` is Playwright's `getByTestId('x')`. The test ids are
  `data-testid` attributes in carta-frontend `src/`.
- The image snapshots were taken on macOS. On another system, a snapshot test fails, or has no
  snapshot to compare with, until someone records snapshots for that system.
- Playwright retries a failed test. Turn retries off to check that a new test fails on the baseline
  and passes twice in a row.
- The runner uses a backend that already runs on its port, whatever `setting.env` names.
- Some tests change the `~/.carta/config` of the user who runs them, such as `preferences.json` and
  `layouts/`. Back the folder up before a run, and put it back after.
- `file:line` points at another test once the file changes above that line. After editing a spec,
  run one test with `-g` and its title.

Done: the new test meets the test rule in the workspace's `AGENTS.md`, and its widget's file in
`test-plans/` lists it.
