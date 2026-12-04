# Changelog

## Unreleased (v0.1.0)

- Raised the 3MF assembled triangle limit from 2 million to 8 million.

- Added upload progress and processing wait time. Increased the 3MF mesh record limit to 12 million.
- Raised the expanded 3MF model XML limit to 1 GiB and the total expanded archive limit to 2 GiB. The 500 MiB upload and geometry limits remain unchanged.
- Expanded Library Details with local import time, readable and exact file size, and explicitly embedded creator and license information for supported model files.
- Added initial project principles, scope, architecture, roadmap, agent guidance, contribution workflow and acceptance criteria.
- Added directory placeholders and project-specific Git ignore rules.
- Added the Phase 1 FastAPI backend, configurable paths, initial SQLite catalog migration, and read-only health, version, and model APIs.
- Added the React and TypeScript shell with five pages, live connection status, catalog empty states, and persistent system, dark, and light appearance settings.
- Verified Windows startup, four backend tests, Alembic migration and schema checks, the TypeScript/Vite production build, and browser-to-API connectivity in Edge. The test client emits one HTTPX deprecation warning.
- Documented native startup and path configuration.
- Added single-file ASCII and binary STL import with a 10 MiB limit, byte-preserving local storage, and SHA-256 recording.
- Added filename search and catalog rename with portable filename validation and collision reporting. The migration preserves original filenames and existing records.
- Verified nine backend tests, the frontend production build, and the browser workflow across a backend restart. The project owner confirmed STL import and rename in the local app.
- Added a Docker Compose stack with a multi-stage build, loopback port, startup migrations, and persistent storage. Documented Dockge deployment and prepared a source bundle.
- Validated Compose configuration and the production web entry point on Windows. Built the image on Docker Desktop and verified that an imported and renamed STL retained its catalog entry and original SHA-256 after container recreation. Dockge host verification remains pending.
- Added on-demand 3D previews for ASCII and binary STLs with rotate, zoom, reset, and an unavailable-preview message. The preview API checks that the file is inside model storage and matches the original SHA-256.
- Verified 10 backend tests, the frontend and Docker builds, and rendering and fallback in Edge.
- Added CPU-rendered STL thumbnails to Library rows for existing and new imports. The PNG cache survives rename and restart. Missing or invalid model files show a placeholder.
- Verified 14 backend tests, the frontend and Docker builds, and Library thumbnails in Edge with WebGL disabled.
- Added exact STL duplicate detection by SHA-256. Import reports the existing entry's current name and keeps the existing copy, even when the incoming file uses a different name.
- Verified 18 backend tests, the frontend and Docker builds, and the duplicate and filename-conflict messages in Edge.
- Added single-file 3MF import with mesh thumbnails, interactive previews, exact duplicate detection, and catalog rename. The original archive and embedded slicer settings are preserved.
- Verified 33 backend tests, the frontend and Docker builds, and the 3MF Library workflow in Edge using synthetic mesh packages. Confirmed the Docker volume preserved the imported archive and its slicer settings.
- Added a confirmed Delete action for Library models and a Recently deleted view with Restore. The original files remain in storage.
- Verified 36 backend tests, the frontend production build, the catalog migration, and deletion and restore in Edge against an isolated library.
- Added bulk permanent deletion in Recently deleted. Select individual models or all shown, then confirm to remove the stored copies and their catalog entries. Failed removals can be retried.
- Verified 39 backend tests, the catalog migration, the frontend production build, and browser selection and file removal in an isolated library.
- Added single-file OBJ import, original byte preservation, exact duplicate feedback, automatic thumbnails, and interactive mesh previews.
- Raised the default upload limit from 10 to 50 MiB. The server setting supports 1 to 128 MiB, and the Import page shows the current limit.
- Verified 51 backend tests, the frontend build, Compose configuration, and an 11 MiB OBJ import and preview in Edge against an isolated library.
- Added a GitHub Checks workflow for pull requests targeting `development`.
- Added batch file selection and drag-and-drop import with per-file results and retry.
- Added Library Details with triangle counts, dimensions, and units where available.
- Verified 54 backend tests on Windows and Linux, the frontend build, Compose configuration, and batch import and geometry details in Edge.
- Streamed 3MF model XML and raised its expansion and mesh limits. A synthetic multicolor model above the old 24 MiB XML limit imported with its original bytes intact.
- Added local backup, verification, and restore commands for the catalog and original files. Restore creates a separate library directory. Documented opening it from the existing Compose project.
- Verified 57 backend tests on Windows and Linux, including larger 3MF geometry, backup integrity checks, and restoration of catalog states.
- Added **Download backup** and **Restore backup** in Settings. A verified ZIP opens as a separate recovered library, and Settings can switch between libraries. Browser backups support archives under 2 GiB. The directory-based commands remain available for larger libraries.
- Verified 61 backend tests, the frontend production build, and download, invalid archive feedback, recovery, and library switching in Edge. The Settings feature is ready for review on `codex/settings-backup-restore` before Docker Desktop deployment.
- Raised the per-file upload ceiling and Compose default to 500 MiB. Docker Desktop imported an exact 500 MiB synthetic 3MF in isolated storage, served its preview and thumbnail, and rejected a request one byte over the limit. The live deployment uses one replacement container with the existing volumes.
- Added Library downloads for original STL, 3MF, and OBJ files. Interrupted uploads release their processing slot and can be retried. Isolated Docker Desktop testing verified clean retries and a byte-exact 500 MiB download.

- Retrying an interrupted import now verifies and reuses the stored bytes from that attempt. A disposable Docker crash test verifies catalog, download, and disk contents.

- Settings restore replaces the default Library after confirmation. Existing ZIPs remain supported. New browser backups also carry the selected theme.

- Verified the backup download and restore buttons end to end across two disposable hosts, including appearance and the default Library URL.
