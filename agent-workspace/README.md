# agent-workspace

Docs that introduce CARTA to a coding agent, and a script that sets up a folder for them.

- `AGENTS.md`: the workspace rules an agent reads first. `setup.sh` links it into the workspace.
- `guides/`: how to run a local stack, ICD-RxJS tests, carta_e2e_lite tests and a regression check.
  `AGENTS.md` says when to read each.
- `repos/`: the `AGENTS.md` of each CARTA repository that does not keep one yet.

## Set up a workspace

Make a folder for CARTA, clone carta-tools into it and run the setup script:

```bash
mkdir ~/carta && cd ~/carta
git clone https://github.com/CARTAvis/carta-tools.git
carta-tools/agent-workspace/setup.sh
```

The script links `~/carta/AGENTS.md` to `carta-tools/agent-workspace/AGENTS.md`, so `git pull` in
carta-tools keeps it current, and writes `~/carta/CLAUDE.md` with the line `@AGENTS.md`. It refuses
a checkout that is not named `carta-tools`, or one directly in the home folder. It replaces a link
to the old path, `carta-tools/workspace/AGENTS.md`.

Then start the agent in `~/carta`, not inside a repository: some agents look for `AGENTS.md` only up
to the root of the repository they start in. The agent clones the other repositories when a task
needs them.

## Tests

`tests/run.sh` runs `setup.sh` in a scratch folder and checks that every `carta-tools/...` path the
docs name exists. CI runs it, and shellcheck, when this folder changes.
