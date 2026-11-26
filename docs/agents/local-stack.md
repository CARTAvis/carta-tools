# Local stack: build, unit tests, test images

## Backend

- The backend's `Dockerfiles/` are the full list of dependencies, and the commands that install them.
- It needs CARTA's own casacore build, carta-casacore, not a distribution's casacore. Ubuntu has a
  package in the CARTA PPA. Elsewhere, build it from source. Casacore also needs its measures data.
- Branches with Zarr support also need carta-zarr, which has no package yet. Build and install it,
  and pass its prefix to CMake. The branch's `CMakeLists.txt` names the version it needs.
- Unit tests need the CMake option `test`, GTest and the Git LFS files of the `test/data` submodule.
- Build with `CMAKE_BUILD_TYPE=Release` to measure performance.

## Frontend

- The WebAssembly libraries need Emscripten. Clone emsdk into the workspace, and install and
  activate the version in the image tag of `build_wasm_libs_docker.sh`. Source `emsdk_env.sh` in the
  shell before a build. With Docker, the README's Docker commands do the same without emsdk.
- The WebAssembly libraries need a build only once, and again when they change. The dev server
  builds neither the WebAssembly nor the protobuf messages, so run a full build before the first
  start.
- A task that only needs a frontend to look at the backend can use the production frontend from npm.

## Start a backend for a test

Run it without authentication and without a frontend, on its own port, with the test images as its
starting and top-level folder. `carta_backend --help` lists the flags.

## Test images

The ICD-RxJS tests read the `set_*` folders from https://carta.asiaa.sinica.edu.tw/images/. Each
stage needs only some of them. carta_e2e_lite brings its own small images in `test_data/`.
