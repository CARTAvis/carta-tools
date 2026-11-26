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

Done: a test of a new feature fails on the baseline build (the commit the change branches from),
passes on the change, and passes twice in a row. Its widget's file in `test-plans/` lists it.
