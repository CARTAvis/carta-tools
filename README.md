# carta-tools

Tools for CARTA developers and site operators that are not part of a CARTA release: converting images
for CARTA, measuring how CARTA performs, and setting up coding agents to work on CARTA.

A tool belongs here when more than one person uses it and it does not belong to a single CARTA
component. A tool lives in its own directory, with a README. A command-line tool also has its
pinned dependencies and its tests.

## Tools

| Tool | What it does |
|---|---|
| [convert/fits2zarr](convert/fits2zarr) | Converts a FITS image to an XRADIO image Zarr store |
| [convert/zarr-chunk-advisor](convert/zarr-chunk-advisor) | Suggests a Zarr chunk and shard shape for a cube, as a page that runs in a browser |
| [measure/carta-usage](measure/carta-usage) | Records the CPU, memory and file reads of a backend while a scenario runs, plots runs, and compares two builds |
| [agent-workspace](agent-workspace) | Docs that introduce CARTA to a coding agent, and a script that sets up a workspace for them |

Each command-line tool is a single Python script that [uv](https://docs.astral.sh/uv/) runs with its
pinned dependencies:

```bash
uv run convert/fits2zarr/fits2zarr.py cube.fits
```

Each command-line tool has its own version, in `VERSION` in its script, and its own tags, such as
`fits2zarr-v1.0.0`. Its `CHANGELOG.md` lists its changes. To release a tool, raise `VERSION` and add
a section to its changelog, commit, and tag that commit `<tool>-v<VERSION>`. CI fails a tag that does
not match the script's `VERSION`.

zarr-chunk-advisor is a single HTML page instead. Open it in a browser; it has no version or tags.
Its tests run in Node. agent-workspace is a set of docs and a setup script, with no version either.

## CARTA repositories

The [CARTAvis organisation page](https://github.com/CARTAvis) lists the CARTA components (frontend,
backend, controller, protocol buffers, JSON schemas and the Python wrapper) and their documentation.
These repositories are not listed there:

**Releases and packaging**
- [carta](https://github.com/CARTAvis/carta): release packages, and where users report bugs and request features
- [carta-package](https://github.com/CARTAvis/carta-package): builds the release packages
- [homebrew-tap](https://github.com/CARTAvis/homebrew-tap): the Homebrew formula for fits2idia. CARTA itself is no longer installed with Homebrew since v6.0.

**Backend dependencies**
- [carta-casacore](https://github.com/CARTAvis/carta-casacore): the casacore build that the backend uses, with CASA image analysis
- [carta-zarr](https://github.com/CARTAvis/carta-zarr): the library that reads XRADIO image Zarr stores for the backend

**Image conversion**
- [fits2idia](https://github.com/CARTAvis/fits2idia): converts FITS to IDIA HDF5

**Testing**
- [ICD-RxJS](https://github.com/CARTAvis/ICD-RxJS): tests of the backend through the messages it exchanges with the frontend
- [carta_robot_test](https://github.com/CARTAvis/carta_robot_test): end-to-end tests in a browser, with Robot Framework and Selenium
- [carta-backend-test-data](https://github.com/CARTAvis/carta-backend-test-data): large test files for the backend tests, and the scripts that make them

**Documentation**
- [manual_source](https://github.com/CARTAvis/manual_source): the source of the user manual
- [CARTAvis.github.io](https://github.com/CARTAvis/CARTAvis.github.io): the CARTA website

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
