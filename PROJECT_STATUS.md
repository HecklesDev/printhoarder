# Project status

Last updated: 2026-11-25

## Current milestone: v0.1.0 foundation
Phase 1 is complete on `development` in the `feat: build Phase 1 application foundation` commit.

- FastAPI exposes health, version, and a read-only catalog. Alembic manages the initial SQLite schema. The data directory and model storage directory can be configured independently.
- The React app has Dashboard, Library, Import, Review Queue, and Settings pages. It supports system, light, and dark themes. The Library reads actual catalog records. Import and Review Queue are placeholders for later workflows.
- The development setup runs natively on Windows with loopback services. No Docker or WSL is required.

## Verification

- `python -m pytest --basetemp data/phase1-pytest` passed 4 tests on Windows with Python 3.13.17. Tests exercised missing and current databases, configurable paths with spaces and a hash character, the empty catalog, persisted synthetic metadata, and migration downgrade and re-upgrade. Starlette emitted one test-client deprecation warning for HTTPX. `python -m pip check` passed.
- `python -m alembic -c backend/alembic.ini upgrade head` and `check` passed against independently configured data and storage paths. Uvicorn and Vite started on ports 8000 and 5173.
- Headless Microsoft Edge verified the real proxied health and catalog responses, five-page navigation, all theme modes, theme persistence, and no horizontal overflow at 360 px. It verified offline and degraded UI states using simulated health failures, then recovered against the live API. The application made zero external requests during that browser run.
- `npm.cmd --prefix frontend run build` passed on Node 26.13.1 and npm 11.20.0. Git inventory and ignore checks covered the virtual environment, dependencies, build output, and SQLite runtime files.

## Next session
1. Implement the first synthetic STL import/list/rename/search slice. Verify original byte hashes, filename collision handling, and persistence after restart.
2. Add Docker Compose and validate on the owner's Dockge host.
3. Expand within v0.1 scope to additional formats, duplicate detection, metadata, previews, and the viewer.

## Deferred
Dedicated AI server assembly/setup, optional AI integration, online provenance lookup, NAS scanning, desktop installers and public release.

## Open items
macOS, Linux, ARM64, Docker, and mounted NAS storage remain unverified. Operators must keep the SQLite data directory on a local disk. The navigation shell has no authentication and is intended for local development. Renderer selection, safe multipart handling, backup/restore, branding finalization, trademark clearance, and licensing remain open.

## Handoff rule
At each session end, record branch/commit, completed work, test commands/results, known issues and next action here; commit and push reviewed changes to the relevant branch.
