# carta-backend

This file is written as the repository's own `AGENTS.md`. It lives in carta-tools until the
repository keeps one.

## Build

- `Dockerfiles/` list the dependencies on Linux, and the commands that install them. macOS has no
  such list: its CI workflow shows what the build expects.
- The backend needs CARTA's own casacore build, carta-casacore, not a distribution's casacore.
  Ubuntu and AlmaLinux have a package, as the Dockerfiles show. Elsewhere, such as macOS, build it
  from source. Casacore also needs its measures data.
- Branches with Zarr support also need carta-zarr, which has no package yet. Build and install it,
  and pass its prefix to CMake. The branch's `CMakeLists.txt` names the version it needs.
- Fetch the submodules with `git submodule update --init`, not `--recursive`.
- The default build type is RelWithDebInfo, and CI builds Debug. Measure performance on a Release
  build.

## Test

- Unit tests need the CMake option `test`, GTest and the Git LFS files of the `test/data` submodule.
  CMake copies `test/data` into the build folder when it configures. Run CMake again after the LFS
  files arrive or change.
- A change in how the backend answers an ICD message also needs an ICD-RxJS test. See
  `carta-tools/docs/agents/backend-icd-tests.md`.

## Code

- `CODESTYLE.md` gives the formatting and naming rules. CI checks them with
  `./scripts/style.py --clang-format clang-format-14 all check`. `./scripts/style.py ... all fix`
  fixes them.
- `src/Util/Json.cc` checks a saved workspace and the preferences against the `schemas` submodule.
  When the frontend saves new fields, point `schemas` at the commit that declares them.

## Pull requests

`.github/pull_request_template.md` lists what a pull request covers: the changelog, the e2e and ICD
tests, and the protobuf submodule and version.
