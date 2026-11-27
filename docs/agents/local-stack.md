# Local stack: set-up, builds, unit tests, test images

## Backend

- The backend's `Dockerfiles/` list the dependencies on Linux, and the commands that install them.
  macOS has no such list: its CI workflow shows what the build expects.
- It needs CARTA's own casacore build, carta-casacore, not a distribution's casacore. Ubuntu and
  AlmaLinux have a package, as the Dockerfiles show. Elsewhere, such as macOS, build it from source.
  Casacore also needs its measures data.
- Branches with Zarr support also need carta-zarr, which has no package yet. Build and install it,
  and pass its prefix to CMake. The branch's `CMakeLists.txt` names the version it needs.
- Unit tests need the CMake option `test`, GTest and the Git LFS files of the `test/data` submodule.
  CMake copies `test/data` into the build folder when it configures. Run CMake again after the LFS
  files arrive or change.
- The default build type is RelWithDebInfo, and CI builds Debug. Measure performance on a Release
  build.

## Frontend

- The WebAssembly libraries need Emscripten. Clone emsdk into the workspace, and install and
  activate the version in the image tag of `build_wasm_libs_docker.sh`. Source `emsdk_env.sh` in the
  shell before a build. With Docker, the README's Docker commands do the same without emsdk.
- The WebAssembly libraries need a build only once, and again when they change. The dev server
  builds neither the WebAssembly nor the protobuf messages. Build the libraries, then run a full
  build, before the first start.
- `npm run build` also builds the WebAssembly wrappers and the protobuf messages, so it needs
  Emscripten. After a change to TypeScript only, `npm run link-schemas` and `npm run build-ts` are
  enough.
- `npm test` runs the unit tests, with the runner that `package.json` names.
- A task that only needs a frontend to look at the backend can use the production frontend from
  npm, when its ICD version equals the backend's.

## Start a backend for ICD-RxJS

Run it without authentication and without a frontend, on its own port, with the test images as its
starting and top-level folder. `carta_backend --help` lists the flags. carta_e2e_lite starts its own
backend, from the backend and frontend builds that its set-up asks for.

## Test images

The ICD-RxJS tests read the `set_*` folders from https://carta.asiaa.sinica.edu.tw/images/. Each
stage needs only some of them. carta_e2e_lite brings its own small images in `test_data/`.

## Done

For the parts that the task needs: the backend's unit tests pass, and a browser shows an image
through the built frontend and backend.
