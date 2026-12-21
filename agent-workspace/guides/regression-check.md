# Regression check: before and after a change

A regression check compares a change with its baseline, the commit it branches from (`git
merge-base`). A result without the baseline beside it shows nothing.

1. Build the baseline and the change in two git worktrees, each with its own submodules and build
   folder, both in Release (see `carta-tools/agent-workspace/repos/carta-backend.md`). The workspace's
   `AGENTS.md` says where worktrees go.
2. Choose the tests from the code that the change touches. Find the ICD messages whose handling goes
   through that code, then the ICD-RxJS stages and the carta_e2e_lite groups that send them. Add
   the backend unit tests.
3. Run the same tests on both builds. Stop the other build's backend before each run. When a test
   fails on the change, run it on the baseline too: a test that also fails there is not caused by
   the change.
4. Measure performance on one machine, with the same images, alternating the two builds and running
   each case several times. ICD-RxJS `src/performance/` and carta_robot_test `psrecord_test/` hold
   ready-made cases. Report the median of each build, and the difference in percent.
   `carta-tools/measure/carta-usage` records the CPU, memory and file reads of the backend during a case, and its
   `compare` command alternates the two builds and reports the medians.

## Done

The two builds' results stand side by side. Each test that differs, and each performance
difference larger than the spread between runs of one build, has an explanation.
