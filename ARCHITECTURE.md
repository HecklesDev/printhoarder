# Architecture

Status: proposed technical baseline, not implemented or benchmarked.

## Shared core
Python/FastAPI REST backend, React/TypeScript frontend, SQLite with Alembic migrations, Three.js viewer, Trimesh-based inspection; CPU-compatible thumbnail renderer to be evaluated. Docker Compose is the initial distribution. Desktop wrapper technology remains undecided (Tauri/Electron candidates). Avoid coupling core logic to containers, GPU vendors or specific operating systems.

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
