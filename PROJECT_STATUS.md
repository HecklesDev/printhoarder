# Project status

3MF import supports up to 8 million assembled triangles. A synthetic 2,250,015-triangle assembly imported with matching details and unchanged original bytes. All 71 backend tests passed. Very large previews require additional memory. Retry the Impala file after deployment.

Edge verified intermediate upload progress, processing, and a successful import of a synthetic 3MF with 4,000,008 records. The original bytes matched. All 71 backend tests passed. The 3MF record limit is now 12 million. Retry the original Impala file after deployment.

On the larger 3MF XML branch, a synthetic 3MF exceeding 256 MiB of expanded XML imported successfully, reported four triangles, and retained identical original bytes. All 70 backend tests passed. The reported Bambu file was unavailable. Next, deploy the change and retry that file.

Last updated: 2026-11-29

## Current milestone: v0.1.0 foundation
3MF import, thumbnails, and interactive previews are merged into `development` through [PR #6](https://github.com/HecklesDev/printhoarder/pull/6).

Recoverable Library deletion is merged into `development` at `4d890cc`. [PR #7](https://github.com/HecklesDev/printhoarder/pull/7)

Bulk permanent deletion is merged into `development` at `7126871`. [PR #8](https://github.com/HecklesDev/printhoarder/pull/8)

OBJ support and configurable larger uploads are merged into `development` at `7bcd6c3`. [PR #9](https://github.com/HecklesDev/printhoarder/pull/9)

PR checks, batch imports, and Library geometry details are merged into `development` at `c62b0a0`. [PR #10](https://github.com/HecklesDev/printhoarder/pull/10)

Library backup, verification, restore, and support for larger 3MF meshes are merged into `development` at `09a64d8` and deployed on Docker Desktop. [PR #11](https://github.com/HecklesDev/printhoarder/pull/11)

Settings backup, restore, and library switching are merged into `development` at `fe470cb` and deployed on Docker Desktop. [PR #12](https://github.com/HecklesDev/printhoarder/pull/12)

The 500 MiB upload limit is merged into `development` at `9d57a90` and Docker Desktop is running an image built from that merge. [PR #13](https://github.com/HecklesDev/printhoarder/pull/13)

- FastAPI exposes health, version, and catalog operations. Alembic manages the SQLite schema. The data directory and model storage directory can be configured independently.
- The React app has Dashboard, Library, Import, Review Queue, and Settings pages and supports system, light, and dark themes. Import accepts one STL, 3MF, or polygonal OBJ and reports exact duplicates. The upload limit accepts 1 to 500 MiB. It defaults to 500 MiB with Compose and 50 MiB for native runs. The Library supports search, rename with case-insensitive collision checks, automatic thumbnails, and interactive 3D previews. Review Queue is a placeholder.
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

## Docker Compose preparation

- Added a multi-stage image and a Compose stack with loopback publishing, automatic migration, and separate local catalog and model volumes. The deployment guide covers Dockge discovery, optional model storage, and a persistence check. A source bundle is prepared for the owner to deploy.
- Docker Compose v5.6.0 validated the default stack and confirmed that custom bind address and port settings resolve alongside both volume mounts. The Windows backend suite passed 9 tests and the frontend production build passed.
- Headless Edge verified the built frontend and API on one origin with the production ASGI entry point on Windows. It imported and renamed a synthetic STL, found it after restarting the backend, and verified its SHA-256.
- After a Windows restart, Docker Desktop's Linux engine and Compose v5.7.1 built and ran the image on x86-64. The test used a separate Compose project with fresh catalog and model volumes. `docker compose up -d --no-build --force-recreate --wait` replaced the original container. The API returned the same catalog ID, original filename, and renamed filename. The stored STL's SHA-256 matched the synthetic source before and after recreation.
- Tightened the Docker build context to allow only the source files and dependency inputs used by the image. Refreshed the Dockge source bundle. Dockge deployment and mounted NAS storage still need host verification.

## Interactive STL preview verification

- `python -m pytest --basetemp data/stl-preview-pytest` passed 10 tests on Windows. Coverage includes exact ASCII and binary preview bytes after rename and restart and rejection of missing, altered, and out-of-storage files.
- The Windows frontend production build passed. Docker Desktop built and started a healthy separate preview stack. Vite reports its size warning for the 562 kB viewer chunk, which loads only when a preview opens.
- Headless Edge rendered synthetic ASCII and binary STLs through the Docker app. The browser check verified rotate, drag, zoom, reset, keyboard close and focus restoration, a 360 px viewport, unavailable-file handling, and same-origin requests. Edge also verified the fallback with WebGL disabled and that catalog rename remained available.

## Automatic STL thumbnail verification

- `python -m pytest --basetemp data/stl-thumbnail-pytest` passed 14 tests on Windows. Tests covered ASCII and binary PNG generation, SHA-256 cache reuse after rename and restart, preserving the preview bytes, invalid-file handling, and serving an image when the cache is unwritable.
- The frontend and Docker Desktop builds passed. Edge with WebGL disabled showed thumbnails for existing ASCII and binary imports and a new model on the Docker stack. It checked that different shapes had different images, search and rename, mobile layout, and the unavailable-thumbnail placeholder. No 3D viewer assets loaded before opening the preview.
- A synthetic 209,713-triangle binary STL near the upload limit rendered in about 5.5 seconds on the Windows development machine. The first render is CPU-bound. Later requests reuse the PNG.

## Exact STL duplicate detection verification

- `python -m pytest --basetemp data/stl-duplicate-pytest` passed 18 tests on Windows. Tests covered ASCII and binary duplicate detection across rename and restart, simultaneous imports, filename conflicts with different bytes, and preservation of existing duplicate records.
- The frontend production build passed and Docker Desktop rebuilt the existing preview stack with its catalog and model volumes. Edge verified the duplicate notice for the same filename and a different filename, the current Library name after rename, and the separate filename-conflict message. The test found one catalog record and confirmed that the stored STL still matched the imported bytes.

## 3MF verification

- `python -m pytest --basetemp data/3mf-commit-pytest` passed 33 tests on Windows. Added coverage for core meshes, placed assemblies, units, Production references, geometry thumbnails and previews, exact archive and slicer settings preservation, rename, duplicates, package limits, and malformed or unsafe files.
- The frontend production build passed. Docker Desktop rebuilt and replaced the existing container with its catalog and model volumes, leaving one PrintHoarder container. Edge verified 3MF import, thumbnail display, rotation in the interactive preview, duplicate and malformed-file messages, and continued STL thumbnail availability. The stored archive's SHA-256 and its embedded slicer settings matched the uploaded fixture.
- 3MF previews show geometry in a uniform color. Testing used synthetic archives. Unsupported required extensions, encrypted packages, and builds without mesh geometry are rejected.

## Library deletion verification

- `python -m pytest --basetemp data/library-delete-commit-pytest` passed 36 tests on Windows. New coverage includes STL and 3MF deletion and restore across restart, original bytes, thumbnails and previews after restoration, retries, re-import, and filename conflicts.
- Alembic upgraded an isolated catalog from `0002_current_filename` to `0003_deleted_at` and reported no schema differences. The frontend production build passed. Headless Edge at 360 px verified delete confirmation, keyboard cancellation and focus, catalog error feedback, persistence across page reload, a restore conflict and retry, and the restored thumbnail through the production web entry point.
- Deleted models remain recoverable in **Recently deleted** and still use storage.

## Bulk permanent deletion verification

- `python -m pytest --basetemp data/permanent-delete-commit-pytest` passed 39 tests on Windows. New coverage verifies selected originals leave storage, active and unselected models are protected, shared thumbnails survive, altered files are retained, and interrupted deletions can be retried across restart without reusing catalog IDs.
- Alembic upgraded an isolated catalog from `0003_deleted_at` to `0004_permanent_delete`, and `check` reported no schema differences. The frontend production build passed. Edge at 360 px verified individual and filtered select-all, keyboard cancel and focus, removal of a selected STL and 3MF, and restoration of the unselected STL. Only the unselected file remained in isolated storage.
- Selections are limited to the models shown in Recently deleted, up to 100 per request. The app reports failures per model and supports retry.

## OBJ and larger upload verification

- `python -m pytest --basetemp data/obj-upload-commit-pytest` passed 51 tests on Windows. Coverage includes OBJ triangle and concave polygon geometry, index types, original bytes, duplicates, rename, delete and restore, malformed input, size configuration, and chunked oversize requests. A synthetic 250,000-face STL over 10 MiB retained its preview and thumbnail after lowering the upload limit to 1 MiB.
- The frontend production build and Alembic schema check passed. Docker Compose resolved 50 MiB by default and a 96 MiB override. Edge used a 12 MiB limit on an isolated catalog. It rejected a 13 MiB selection before upload, imported an 11 MiB synthetic OBJ, displayed its thumbnail and rotatable preview, and reported an exact duplicate. The stored SHA-256 matched the upload and browser requests stayed local.
- OBJ previews show polygon geometry in one color. Companion MTL and textures stay with the source model. Very dense meshes use sampled thumbnails.

## PR checks, batch import, and Library details verification

- `python -m pytest --basetemp data/v01-workflow-commit-pytest` passed 54 tests on Windows. The same suite passed in a Linux x86-64 Docker build. New coverage verifies dimensions, triangle counts, format units, and rejection of deleted, modified, missing, or out-of-storage files.
- The frontend production build and `docker compose config --quiet` passed. The workflow YAML parsed and targets pull requests into `development`. The first hosted GitHub Actions run is pending publication of the branch and creation of its pull request.
- Edge at 360 px verified the multi-file picker, drag-and-drop, continued processing after errors, duplicate feedback, per-file size checks, and retry. It verified OBJ and 3MF Details with WebGL disabled and without external requests. The batch sends sequential uploads. Geometry measurements are computed on demand.

## Larger 3MF and backup verification

- `python -m pytest --basetemp data/backup-large-3mf-commit-pytest` passed 57 tests on Windows. The same suite passed in a Linux x86-64 Docker build. A synthetic multicolor 3MF with over 24 MiB of model XML and 450,003 triangles imported and retained its original bytes and measured geometry. The reader now streams XML and stores mesh records in packed arrays, with separate limits of 256 MiB of parsed XML, 512 MiB expanded package data, and 2,000,000 assembled triangles.
- Backup round-trip tests preserved original files, renamed catalog entries, and deleted and pending purge states. Verification rejected altered data and unsafe paths, and restore refused an existing destination. The create, verify, and restore commands passed on Linux and Windows. The recovered Windows fixture produced a PNG thumbnail and the full 450,003-triangle preview mesh. Compose validated the default and optional restored paths on the existing project.
- Directory-based backup covers referenced originals and catalog records. Restoration targets a new directory and requires a matching catalog revision.

## Settings backup and restore verification

- `codex/settings-backup-restore`, based on `09a64d8`, adds backup download, ZIP recovery, and library switching in Settings. Each restore creates a separate library on the catalog volume. The URL identifies the active library in each browser tab.
- `python -m pytest --basetemp data/settings-backup-verified-pytest -q` passed 61 tests on Windows. Coverage includes file and deletion-state recovery, independent catalog operations and media, restart persistence, unsafe paths, and oversized upload rejection. The existing Starlette test-client deprecation warning remains.
- The frontend production build passed. Edge at 360 px downloaded a ZIP, showed an error for an invalid archive, restored a model and its thumbnail, switched both ways, and verified that another tab still addressed the original library. App requests stayed on localhost.
- Browser backup supports PrintHoarder ZIPs under 2 GiB with up to 40,000 archive entries. Temporary disk space is needed for the ZIP and staged copy. The CLI supports directory backups.

## 500 MiB upload verification

- `codex/500-mib-model-uploads`, based on `fe470cb`, raises the backend ceiling and uses 500 MiB as the Compose default. `python -m pytest --basetemp data/500-mib-upload-pytest -q` passed 62 tests on Windows. The existing Starlette test-client deprecation warning remains.
- Docker Compose resolved the limit to 500 MiB. Docker Desktop replaced the existing container with the local build. Exactly one healthy PrintHoarder container serves `127.0.0.1:8092` with the original volumes. The catalog and stored SHA-256 matched a verified pre-update ZIP in the ignored `data/500-mib-upload-deploy/20261129-77255295/` directory. The live API reported 524,288,000 bytes and Edge displayed 500 MiB per file.
- The deployed image imported a synthetic 3MF of exactly 500 MiB in isolated storage. Its stored SHA-256 matched, it produced a thumbnail and preview, it could be backed up with a lower configured upload limit, and a request one byte over received HTTP 413. The test used a small mesh with a large metadata part. Existing archive and mesh limits still apply, and the server buffers each upload in memory.

## Interrupted uploads and model downloads

- `codex/model-download-upload-retry`, based on `9d57a90`, adds a Library Download link using the current catalog filename. Downloads preserve original model bytes, follow the tab's selected library, and use verified reads for active models.
- In an isolated library inside the existing Docker Desktop container, two requests disconnected after each sent 64 MiB of a 500 MiB 3MF. The catalog and model directory stayed empty after both disconnects. A full retry created exactly one entry. The candidate backend repeated the test without an ASGI traceback and downloaded the full file under its renamed filename with a matching SHA-256. The running deployment remains on `9d57a90`.
- `python -m pytest --basetemp data/model-download-final-pytest -q` passed 66 tests on Windows, with the existing Starlette test-client warning. The frontend build passed, and Edge downloaded a synthetic STL from the Library and matched its original bytes.

## Library file details
The local `codex/library-file-details` branch adds import timestamps, file sizes, and on-demand attribution to Library Details. Existing records use their stored UTC import times. Attribution recognizes labeled STL headers and OBJ comments and root 3MF model metadata. Unrecognized fields display as unknown. Review this branch before Docker deployment.

All 69 Windows backend tests and the frontend production build passed. Edge at 360 px verified the imported time, byte count, creator, and license using a synthetic STL.

## Next session
1. Review and merge the Library Download and interrupted upload changes before updating Docker Desktop.
2. Deploy the prepared Compose stack on the owner's Dockge host and validate persistence there.
3. Continue storage recovery and metadata work within v0.1.

## Deferred
Dedicated AI server assembly/setup, optional AI integration, online provenance lookup, NAS scanning, desktop installers and public release.

## Open items
Native macOS and complete native Linux deployment, ARM64, Dockge, and mounted NAS storage remain unverified. Keep the SQLite data directory on a local disk. The app is intended for trusted local use. The STL check validates file structure without testing mesh printability. Duplicate detection compares exact file bytes by SHA-256. Crash recovery for unreferenced copies, multipart imports, branding finalization, trademark clearance, and licensing remain open.

## Handoff rule
At each session end, record branch/commit, completed work, test commands/results, known issues and next action here; commit and push reviewed changes to the relevant branch.

Import crash recovery on codex/import-crash-recovery: Docker SIGKILL after original fsync and before catalog commit reproduced an extra original on the deployed build. On the fixed build, restarting and retrying the exact upload produced one entry, an identical download, and one stored file. All 75 backend tests passed. Recovery requires retrying the same file and does not sweep old unreferenced originals. Live Docker Desktop was untouched. Next, review and deploy the fix.

On codex/restore-default-library, Settings verifies a backup and replaces the default catalog. A disposable old-to-new Docker migration preserved active and deleted records, three original downloads, and the default URL after recreation. Invalid ZIP left the destination unchanged. All 76 backend tests and the frontend production build passed. Existing uncataloged originals and legacy recovered libraries are retained. Next, review and deploy before retrying Dockge.

Verified Settings-to-Settings migration in two isolated Edge browser sessions and two disposable Docker containers using the updated app. Restoring the downloaded ZIP replaced the destination Library. The normal URL showed all three renamed models and the saved theme after reopening, without a library selector.
