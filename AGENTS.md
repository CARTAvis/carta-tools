# carta-tools

Tools for CARTA developers and site operators that do not ship with a CARTA release. A tool belongs
here when more than one person uses it and no single CARTA component owns it. The README's Tools
table lists them.

## One tool, one folder

Every tool lives in its own folder with a README and tests, and has a row in the README's Tools
table. Each tool has its own workflow in `.github/workflows/`, filtered to its folder; copy one when
you add a tool. The three kinds so far:

- **Command-line tool** (`convert/fits2zarr`): one PEP 723 script that `uv` runs, with pinned
  dependencies. After changing them, run `uv lock --script <script>`. A release raises `VERSION` in
  the script, adds a section to the tool's `CHANGELOG.md`, and tags the commit `<tool>-v<VERSION>`;
  CI rejects a tag that does not match `VERSION`. Run its tests with `tests/run.sh`.
- **Page** (`convert/zarr-chunk-advisor`): one HTML file, no version. The cost model sits between
  `// model:begin` and `// model:end` and uses no DOM, so `node --test` can load it; keep anything
  that touches the page outside that block. The `pages` workflow publishes it from `main`.
- **Docs and a script** (`agent-workspace`): `tests/run.sh` runs `setup.sh` and checks that every
  `carta-tools/...` path the docs name exists, so move files and their paths together.

## Every file

- Start each source file with the licence header that the other files carry: the three copyright
  lines and `SPDX-License-Identifier: GPL-3.0-or-later`, in the file's comment syntax.
- Python passes `ruff check` and `ruff format --check`.
- Scripts and docs hold no machine paths, host names or credentials.
- Docs are in English, in short, complete sentences: many readers are not native speakers.

## Traps

- fits2zarr pins XRADIO 1.3.1, which writes image schema 0.0.3. carta-zarr reads it from 0.5.0 on.
  XRADIO also reverses a decreasing frequency axis, so a store's channel N is not always the FITS
  file's channel N.
- fits2zarr always names its output `*.img.zarr`, and refuses an output named `*.zarr` without
  `.img`.
- fits2zarr's CI reads its output with `carta-zarr-bench` built from the carta-zarr ref in
  `CARTA_ZARR_REF`. Until carta-zarr tags 0.5.0, it is a commit of carta-zarr pull request 83.
  Raise it together with the carta-zarr version the tools target.
- zarr-chunk-advisor's measured presets and spectrum factors are fitted to carta-zarr's
  `docs/measurements/chunk-size/medians.csv`. A new measurement means fitting them again and
  updating the numbers in its README.

## Git

- Commit messages follow Conventional Commits: `<type>(<tool>): <summary>`, where the type is one
  of `feat`, `fix`, `docs`, `test`, `ci`, `build` or `refactor`, and the scope is the tool's folder
  name when the change is about one tool. For example, `fix(fits2zarr): refuse an output named .zarr`
  or `docs: name the agent-workspace paths in the README`.
- Every change goes through a pull request. Fill in `.github/pull_request_template.md`, and remove
  the checklist items that do not apply.
- Merge with squash. The squash commit takes the pull request's title, so give the title the same
  Conventional Commits form.
