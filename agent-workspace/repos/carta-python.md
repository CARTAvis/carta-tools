# carta-python

carta-python scripts a running CARTA session. It calls frontend actions through the backend's HTTP
interface, so most of what it does is defined in carta-frontend.

## Set up and test

- `uv sync` makes the development environment, as the README says. CI runs
  `uv sync --locked --no-group dev --group test`, then `uv run --no-sync pytest -v tests/`, on each
  Python version from 3.10 up.
- CI also checks the code with `ruff check`, and builds the docs with Sphinx, with warnings as
  errors.

## What a change also touches

- A new or changed call needs the frontend action that it calls. Check that the action exists in
  carta-frontend at the commit that the change targets.
- carta-frontend's `check-python-api` and `check-python-enum` check a carta-python manifest against
  the frontend. See `carta-tools/agent-workspace/repos/carta-frontend.md`.

## Done

`ruff check`, the unit tests and the Sphinx build pass.
