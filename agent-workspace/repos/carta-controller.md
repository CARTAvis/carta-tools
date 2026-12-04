# carta-controller

carta-controller is the multi-user server. It signs users in, starts a backend for each user, and
serves the frontend. It also keeps each user's preferences, layouts, snippets and workspaces.

## Set up and test

- CI installs `libpam0g`, then runs `npm ci --ignore-scripts`, `npm run checkformat-and-lint`
  (Biome), `npm run prepare` (TypeScript) and `npm run unit-test` (Vitest). See
  `.github/workflows/build.yml`.
- `package-lock.json` takes two packages, `node-linux-pam` and `node-pre-gyp`, from GitHub as git
  dependencies. npm 12 refuses git dependencies by default (`EALLOWGIT`). CI uses the npm of
  Node 22 and 24. Ask the developer before changing an npm setting.
- Use `--ignore-scripts`, as CI does. Without it, `node-linux-pam` tries to build, and it needs the
  PAM headers of Linux.
- `npm test` is not the unit tests. It checks a deployed config with a user.
- A running controller needs MongoDB and a config file. The documentation on ReadTheDocs, from
  `docs/`, describes the config.

## What a change also touches

- **User data.** The controller starts each backend with `--no_database`. So under a controller,
  the controller keeps the user data, not the backend. `src/database.ts` stores it in MongoDB, in
  one collection each for preferences, layouts, snippets and workspaces.
- **Workspaces.** `src/database.ts` checks a saved workspace against `workspace_schema_1.json` in
  the `schemas` submodule. It also refuses, with 400, a workspace whose `workspaceVersion` is not
  exactly `WORKSPACE_SCHEMA_VERSION`. On `dev` that constant is 0, not the 1 of the file name, and
  the frontend saves 0. A new workspace version must change the constant, the schema file name and
  the submodule together. A controller accepts only one version.
- **What it stores.** The check fills in schema defaults before the controller stores a workspace,
  a layout or a snippet. So the stored item can differ from the one that the frontend sent. On
  read, an invalid workspace is logged and still returned.
- **Request size.** `src/index.ts` parses `/api/database` requests with `bodyParser.json()`. Its
  default limit is 100 kB, and a larger request gets 413. The limit applies to preferences,
  layouts and snippets too. A MongoDB document cannot be larger than 16 MB, whatever the request
  limit. A change that makes a saved workspace larger, such as a thumbnail or catalog data, must
  stay under the limit that the controller accepts. Try a save through a controller, not only
  through a backend. CARTAvis/carta-controller#303 proposes a larger limit.
- **Runtime config.** `src/config.ts` builds the runtime config that `/config` returns to the
  frontend. The backend has its own `/config`, in `src/HttpServer/HttpServer.cc` of carta-backend,
  and it returns only `apiAddress`. A field that the frontend needs under both servers must be
  added to both. The frontend must still work when a field is missing.
- **Config schema.** A new config option needs a field in `controller_config_schema_2.json` in
  `schemas`, and in `CartaServerConfig` in `src/types.ts`. The schema allows no unknown top-level
  field. The controller skips a file in `config.d` that the schema does not accept, and it exits
  when the merged config is not valid.
- **Scripting and carta-python.** carta-python signs in to a controller and sends its calls
  through it. It reads `tokenRefreshAddress` and `apiAddress` from `/config`, keeps the
  `Refresh-Token` cookie, and posts `{"scripting": true}` to the refresh address
  (`/api/auth/refresh` by default) to get a scripting token. On a controller with local
  authentication it can also sign in at `/api/auth/login`. It posts its calls to
  `/api/scripting/action`. `/api/scripting/*` accepts only a scripting token, starts the user's
  backend if it is not running, and passes the request on to it. `scriptingAccess` in the config
  decides whether the local and Google refresh handlers give scripting tokens, and
  `scriptingTokenAge` sets how long they last. carta-python reads `access_token`, `expires_in` and
  `username` from the refresh response, and recognizes the message "Scripting access not enabled".
  A change to these paths, the cookie, the refresh response or the refusal messages must be checked
  against `carta/auth.py` and `carta/protocol.py` of carta-python.

## Done

The Biome check, the TypeScript build and the unit tests pass.
