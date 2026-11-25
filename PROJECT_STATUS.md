# Project status

Last updated: 2026-11-25

## Current milestone: v0.1.0 foundation
Phase 1 was pushed to `origin/development` as `11f705f`. The first STL workflow is committed on `feature/stl-workflow` as `feat: add STL import, search, and rename`.

- FastAPI exposes health, version, and catalog operations. Alembic manages the SQLite schema. The data directory and model storage directory can be configured independently.
- The React app has Dashboard, Library, Import, Review Queue, and Settings pages and supports system, light, and dark themes. Import accepts one ASCII or binary STL up to 10 MiB. The Library searches original and current names and supports catalog rename with case-insensitive collision checks. Review Queue is a placeholder.
- The development setup runs natively on Windows with loopback services. No Docker or WSL is required.

## Verification

- `python -m pytest --basetemp data/phase1-pytest` passed 4 tests on Windows with Python 3.13.17. Tests exercised missing and current databases, configurable paths with spaces and a hash character, the empty catalog, persisted synthetic metadata, and migration downgrade and re-upgrade. Starlette emitted one test-client deprecation warning for HTTPX. `python -m pip check` passed.
- `python -m alembic -c backend/alembic.ini upgrade head` and `check` passed against independently configured data and storage paths. Uvicorn and Vite started on ports 8000 and 5173.
- Headless Microsoft Edge verified the real proxied health and catalog responses, five-page navigation, all theme modes, theme persistence, and no horizontal overflow at 360 px. It verified offline and degraded UI states using simulated health failures, then recovered against the live API. The application made zero external requests during that browser run.
- `npm.cmd --prefix frontend run build` passed on Node 26.13.1 and npm 11.20.0. Git inventory and ignore checks covered the virtual environment, dependencies, build output, and SQLite runtime files.

## STL workflow verification

- `python -m pytest --basetemp data/phase1-pytest` passed 9 tests on Windows. New coverage includes Phase 1 catalog migration, ASCII and binary STL byte preservation, normalized search, concurrent name collisions, malformed and oversized uploads, traversal rejection, and retry after simulated storage failure. The existing Starlette HTTPX deprecation warning remains.
- Alembic `upgrade head` and `check` passed against a separate catalog and storage directory. The TypeScript/Vite production build passed.
- Headless Edge imported a synthetic STL through the browser, reported import and rename collisions, searched original and current names, and found the renamed record with its original filename after an actual backend restart. The stored bytes and SHA-256 matched the source.
- The project owner manually confirmed import and rename in the local app.

## Next session
1. Add Docker Compose and validate persistence across container recreation on the owner's Dockge host.
2. Expand within v0.1 scope to additional formats, duplicate detection, recovery, metadata, previews, and the viewer.

## Deferred
Dedicated AI server assembly/setup, optional AI integration, online provenance lookup, NAS scanning, desktop installers and public release.

## Open items
macOS, Linux, ARM64, Docker, and mounted NAS storage remain unverified. Keep the SQLite data directory on a local disk. The app is intended for trusted local use. The STL check validates file structure without testing mesh printability. Exact-content duplicate reporting, crash recovery for unreferenced copies, multipart and batch imports, previews, rendering, backup/restore, branding finalization, trademark clearance, and licensing remain open.

## Handoff rule
At each session end, record branch/commit, completed work, test commands/results, known issues and next action here; commit and push reviewed changes to the relevant branch.
