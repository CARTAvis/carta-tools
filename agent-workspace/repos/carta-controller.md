# carta-controller

carta-controller is the multi-user server. It signs users in, starts a backend for each user, and
serves the frontend. It also keeps each user's preferences, layouts, snippets and workspaces.

## Set up and test

- CI installs `libpam0g`, then runs `npm ci --ignore-scripts`, `npm run checkformat-and-lint`
  (Biome), `npm run prepare` (TypeScript) and `npm run unit-test` (Vitest). See
  `.github/workflows/build.yml`.
- `package-lock.json` resolves some packages, such as `node-linux-pam`, from GitHub over SSH. `npm ci`
  fails without SSH access to GitHub. Ask the developer how to install them.
- A running controller needs MongoDB and a config file. The documentation on ReadTheDocs, from
  `docs/`, describes the config.

## What a change also touches

- **User data.** The controller starts each backend with `--no_database`. So under a controller,
  the controller keeps the user data, not the backend. `src/database.ts` stores it in MongoDB, one
  document for each user's preferences, and one for each workspace, layout and snippet.
- **Workspaces.** `src/database.ts` checks a saved workspace against `workspace_schema_<N>.json` in
  the `schemas` submodule, and refuses a workspace whose `workspaceVersion` differs from
  `WORKSPACE_SCHEMA_VERSION`. A new workspace version needs this submodule and the version moved too.
- **Request size.** `src/index.ts` parses `/api/database` requests with `bodyParser.json()`. Its
  default limit is 100 kB, and a larger request gets 413. A change that makes a saved workspace
  larger, such as a thumbnail or catalog data, must stay under the limit that the controller
  accepts. Try a save through a controller, not only through a backend.
- **Runtime config.** `src/config.ts` builds the runtime config that `/config` returns to the
  frontend. A field that the frontend reads from it must also come from the backend's `/config`,
  in `src/HttpServer/HttpServer.cc` of carta-backend.
- **Config schema.** A new config option needs a field in `controller_config_schema_2.json` in
  `schemas`. The controller skips a config file that the schema does not accept.

## Done

The Biome check, the TypeScript build and the unit tests pass.
