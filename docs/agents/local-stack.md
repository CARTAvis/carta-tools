# Local stack: builds, a backend for ICD-RxJS, test images

## Builds

Build the parts that the task needs. `carta-tools/docs/repos/carta-backend.md` and
`carta-tools/docs/repos/carta-frontend.md` say how to build and test each one, and what to watch
for.

A task that only needs a frontend to look at the backend can use the production frontend from npm,
when its ICD version equals the backend's.

## Start a backend for ICD-RxJS

Run it without authentication and without a frontend, on its own port, with the test images as its
top-level folder, as ICD-RxJS CI does: `--debug_no_auth --no_frontend --port <port>
--top_level_folder <images>`. `carta_backend --help` lists the other flags.

carta_e2e_lite starts its own backend, from the backend and frontend builds that its set-up asks
for.

## Test images

The ICD-RxJS tests read the `set_*` folders from https://carta.asiaa.sinica.edu.tw/images/. Each
stage needs only some of them. carta_e2e_lite brings its own small images in `test_data/`.

## Done

For the parts that the task needs: the backend's unit tests pass, and a browser shows an image
through the built frontend and backend.
