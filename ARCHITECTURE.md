# Architecture

Phase 1 implements the local application foundation. The broader v0.1.0 design follows below.

## Implemented in Phase 1

- FastAPI uses an application factory. The API exposes `/api/health`, `/api/version`, and a bounded, read-only list of the 100 most recent model records at `/api/models`. The OpenAPI JSON is available at `/openapi.json`. Interactive API documentation is disabled to avoid loading assets from external CDNs.
- Alembic explicitly upgrades SQLite before startup. The API opens the catalog read-only and checks the database revision for readiness. Missing or unmigrated databases return HTTP 503. Uvicorn logs startup and request status, and catalog query failures return generic errors.
- SQLAlchemy maps catalog IDs, original filenames, unique relative storage paths, indexed SHA-256 hashes, formats, byte counts, and UTC creation times. Model bytes will live under the independently configured storage directory.
- React uses hash-based navigation and browser-local theme preferences. Vite development and preview proxy same-origin API calls to the loopback backend. The browser polls health and distinguishes a reachable API with an unavailable catalog from a failed connection.
- Python 3.13 uses pinned runtime and test requirement files. The npm lockfile pins React, TypeScript, Vite and their transitive dependencies. Build and runtime use local assets and system fonts.

## Shared core
The FastAPI, React/TypeScript and SQLite foundation runs without containers. Three.js, Trimesh and a CPU-compatible thumbnail renderer remain candidates for later phases. Docker Compose is planned for initial distribution. Desktop wrapper technology remains undecided (Tauri/Electron candidates).

## Components
- API: uploads, model queries, approved naming, settings and processing status.
- Storage service: configurable roots, safe paths, collision handling, immutable original bytes, staged writes and recovery.
- Catalog: stable IDs, original/current filename, relative storage path, SHA-256, format, size, dimensions with units/unknown, timestamps, previews, status and optional metadata/provenance.
- Processing: validate files, hash, extract metadata and render without rewriting the original. Bound memory, file size and archive expansion; isolate parsing; handle unsupported/corrupt data.
- UI: dashboard, library grid/list, import, review queue, settings, theme; 3D viewer with graceful fallback if graphics unavailable.
- Future provider interface: configurable AI endpoint, no AI required; local inference preferred, opt-in external providers later.

## Storage and portability
Keep SQLite on a local filesystem of the application host; do not share a live SQLite file across SMB clients. Model storage can be a local folder or mounted NAS path. Keep original filenames and provenance in catalog; use relative paths under configurable roots. Never follow unsafe archive paths, overwrite on rename, or assume STL units. Preserve 3MF settings and OBJ companion assets where present; define explicit unsupported cases before claiming support. Use one writer per library and plan consistent backup/restore and migration of database plus assets. No direct shared-database desktop access; future clients use the server API.

## Security and deployment
Default to trusted local access; authentication and authorization requirements must be addressed before exposing a network service beyond a trusted single-user environment. No public exposure by default. Use bounded uploads, safe path validation, least privilege and no secrets in logs. Document LAN risk and deployment boundaries.

## Open decisions
Rendering engine, concrete dependencies and versions, supported minimum OS/hardware, upload limits, OBJ companion workflow, recovery strategy, desktop packaging, authentication model and license. Record decisions and test results here as implementation progresses.
