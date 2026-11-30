# carta-backend

## Build

- `Dockerfiles/` list the dependencies on Linux, and the commands that install them. macOS has no
  such list: its CI workflow shows what the build expects.
- The backend needs CARTA's own casacore build, carta-casacore, not a distribution's casacore.
  Ubuntu and AlmaLinux have a package, as the Dockerfiles show. Elsewhere, such as macOS, build it
  from source. Casacore also needs its measures data.
- Branches with Zarr support also need carta-zarr, which has no package yet. Build and install it,
  and pass its prefix to CMake. The branch's `CMakeLists.txt` names the version it needs.
- Fetch the submodules with `git submodule update --init`, not `--recursive`.
- On macOS, `brew install` of another tool, such as fits2idia, can upgrade a library that the
  backend links to, such as HDF5. `carta-tools/agent-workspace/guides/local-stack.md` says what to
  rebuild then.
- The default build type is RelWithDebInfo, and CI builds Debug. Measure performance on a Release
  build.

## Test

- Unit tests need the CMake option `test`, GTest and the Git LFS files of the `test/data` submodule,
  carta-backend-test-data. If git-lfs was set up after the submodule was fetched, run
  `git lfs pull` in `test/data`. CMake copies `test/data` into the build folder when it configures.
  Run CMake again after the LFS files arrive or change.
- Run the unit tests with `./carta_backend_tests` in `build/test`, as CI does.
- A change in how the backend answers an ICD message also needs an ICD-RxJS test. See
  `carta-tools/agent-workspace/guides/backend-icd-tests.md`.

## Code

- `CODESTYLE.md` gives the formatting and naming rules. CI checks the formatting with
  `./scripts/style.py --clang-format clang-format-14 all check`, and `all fix` fixes it. `all` covers
  the licence header, clang-format, the final newline and the header guards. It does not check the
  names: follow the naming rules by hand.
- `src/Util/Json.cc` checks a saved workspace and the preferences against the `schemas` submodule,
  so `schemas` must declare every field that the frontend saves.

## Pull requests

`.github/pull_request_template.md` lists what a pull request covers: the changelog, the e2e and ICD
tests, and the protobuf submodule and version.

## Done

The format check and the unit tests pass, and the tests that the workspace's `AGENTS.md` asks for
are in place.
