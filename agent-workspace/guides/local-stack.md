# Local stack: set-up, builds, a backend for ICD-RxJS, test images

## Set up a new machine

Set up both the backend and the frontend, whatever the task. A frontend change is checked against a
running backend, and a backend change that a user can see needs a carta_e2e_lite test.

Follow this order. Installing a system package can upgrade a library that an earlier build links
to, so install everything before building anything.

1. Install the system packages, after asking the developer:
   - the backend's build dependencies (see `carta-tools/agent-workspace/repos/carta-backend.md`);
   - git-lfs, for the backend's test data;
   - fits2idia, which makes HDF5 test images. Install a package, as its README says. Install it
     now, even when the task does not need it yet, so that a later install does not upgrade a
     library under a build.
2. Run `git lfs install` once, before any clone.
3. Clone carta-backend, carta-frontend, carta-python, carta-casacore, carta-zarr and emsdk, with
   their submodules.
4. Build carta-casacore, unless a package of it suits this system. Build carta-zarr when the
   backend branch needs it.
5. Build the backend, and run its unit tests.
6. Build the frontend's WebAssembly libraries, then the frontend (see
   `carta-tools/agent-workspace/repos/carta-frontend.md`).

A task that only needs a frontend to look at the backend can use the production frontend from npm,
when its ICD version equals the backend's.

## After a system package changes

Installing or upgrading a system package, such as with `brew install`, can replace a library that a
build links to. Then rebuild what links to it: carta-casacore, carta-zarr and the backend. To check
a build, list the libraries it links to with `otool -L` (macOS) or `ldd` (Linux).

## Start a backend for ICD-RxJS

Run it as ICD-RxJS CI does: without authentication, a frontend or a database, on its own port, with
the test images as its starting folder and its top-level folder:

```
carta_backend <images> --top_level_folder <images> --debug_no_auth --no_frontend --no_database --port <port>
```

The starting folder must be inside the top-level folder, or the backend exits. Without the first
`<images>`, the starting folder is the current folder. `carta_backend --help` lists the other flags.

carta_e2e_lite starts its own backend, from the backend and frontend builds that its set-up asks
for.

## Test images

The ICD-RxJS tests read the `set_*` folders from https://carta.asiaa.sinica.edu.tw/images/. Each
stage needs only some of them. carta_e2e_lite brings its own small images in `test_data/`. To make
an HDF5 copy of a FITS image, run `fits2idia -o <out>.hdf5 <in>.fits`.

## Done

The backend's unit tests pass, and a browser shows an image through the built frontend and
backend.
