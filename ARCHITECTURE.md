# Architecture

The local foundation includes STL, 3MF, and OBJ import and Library workflows. The broader v0.1.0 design follows below.

## Implemented foundation

- FastAPI uses an application factory and exposes `/api/health` and `/api/version`. The OpenAPI JSON is available at `/openapi.json`. Interactive API documentation is disabled to avoid loading assets from external CDNs.
- Alembic explicitly upgrades SQLite before startup. The API opens an existing catalog and checks the database revision for readiness. Missing or unmigrated databases return HTTP 503. Uvicorn logs startup and request status, and catalog query failures return generic errors.
- SQLAlchemy maps catalog IDs, original filenames, unique relative storage paths, indexed SHA-256 hashes, formats, byte counts, and UTC creation times. Model bytes live under the independently configured storage directory.
- React uses hash-based navigation and browser-local theme preferences. Vite development and preview proxy same-origin API calls to the loopback backend. The browser polls health and distinguishes a reachable API with an unavailable catalog from a failed connection.
- Python 3.13 uses pinned runtime and test requirement files. The npm lockfile pins React, TypeScript, Vite and their transitive dependencies. Build and runtime use local assets and system fonts.

## Model import and catalog actions

- `POST /api/models` accepts one STL, 3MF, or OBJ file as `application/octet-stream` with a UTF-8 percent-encoded filename in `X-Filename`. `PRINTHOARDER_MAX_UPLOAD_MIB` accepts 1 to 500 MiB and defaults to 500 MiB in Compose and 50 MiB for native runs. `GET /api/import-options` supplies the effective limit to the Import page. The app checks the declared size and streamed bytes and holds one of two model-processing slots from upload through validation and storage. Thumbnail and preview generation share these slots.
- The browser accepts a batch through the file picker or drag-and-drop and sends one request per eligible file, in order. Each file commits independently. Successful and duplicate results stay visible while failed uploads can be retried.
- Model imports start validation and persistent writes after receiving the complete request body. A disconnect during upload releases the processing slot and leaves the catalog and managed files untouched.
- `GET /api/models?q=…` matches literal substrings of original and current filenames using Unicode case folding and normalization. It returns up to 100 active models, newest first. With `deleted=true`, it returns recently deleted models in deletion order, newest first. `PATCH /api/models/{id}` accepts a JSON `filename` and updates an active catalog entry. Migration `0002_current_filename` lets existing rows continue to show their original names.
- An immediate SQLite transaction serializes the indexed SHA-256 lookup, filename check, and write. A hash matching an active model returns HTTP 409 with `detail.code` set to `duplicate_stl`, `duplicate_3mf`, or `duplicate_obj` and the existing catalog record in `detail.existing`. The API selects the lowest matching catalog ID if the Library contains several exact copies. Existing catalog entries and stored files are preserved.
- A new import uses an exclusively created file inside a generated directory, syncs the bytes, and commits the catalog entry. Rename leaves the stored copy, hash, and original filename intact. A failed write before commit rolls back the catalog entry and cleans up the managed copy. A crash or uncertain commit may leave an unreferenced file for manual inspection.
- `DELETE /api/models/{id}` sets the nullable `deleted_at` column added by migration `0003_deleted_at`. `POST /api/models/{id}/restore` clears it after checking for an active filename collision. Both operations are safe to retry. Deleted models retain the original file and catalog ID. They are available through the deleted-model listing, and their thumbnail and preview routes return HTTP 404 until restored.
- `POST /api/models/purge` accepts a JSON list of up to 100 selected IDs in `ids`. It rejects the entire selection if it contains an active entry. It commits the pending state for selected deleted entries before processing each original and catalog row. Migration `0004_permanent_delete` adds that state and makes the catalog generate IDs without reuse. If removal fails or stops after deleting the file, the entry stays in Recently deleted with Restore disabled and can be retried.
- Permanent deletion verifies the managed storage path, file size, and hash, then unlinks the stored copy and removes its catalog row. It attempts to clear the current cached thumbnail once no other catalog entry shares the hash. Failed entries and completed entries are reported together so the Library can keep failed entries selected.

## 3MF archive handling

- The 3MF reader follows the package root model relationship and resolves build items, components, and same-package Production model references. It applies placement transforms and scales coordinates to millimeters for rendering. The original package, including slicer settings, is stored byte for byte. [3MF Core specification](https://3mf.io/spec/core-v1-3-0/) and [3MF Production extension](https://3mf.io/wp-content/uploads/sites/55/2025/02/3MF_Production_Extension_v1_1_2.pdf)
- The reader streams model XML and discards processed elements. Vertices and faces are stored in packed arrays. Archive parsing rejects unsafe paths, encrypted or linked members, XML DTDs, external model targets, unsupported required extensions, and cyclic assemblies. Limits cover ZIP expansion, XML bytes, structure, mesh records, objects, assembly depth, references, and assembled triangles.

## OBJ mesh handling

- The OBJ reader handles polygon faces, positive and relative indices, vertex texture and normal references, and continued lines. It triangulates simple polygons in their dominant plane and preserves the original file byte for byte. [Wavefront Advanced Visualizer OBJ specification](https://sources.debian.org/src/openscenegraph/3.6.5%2Bdfsg1-8/src/osgPlugins/obj/spec_obj.txt)
- Rendering uses geometric positions and a uniform material. Companion MTL and textures stay with the source model. The reader rejects free-form geometry and script directives and limits statement length, face corners, mesh size, and concave triangulation work.

## Interactive model preview

- `GET /api/models/{id}/preview` reads the original through its catalog ID and verifies the managed path, byte count, and SHA-256. It returns original STL bytes for STL files and generates a binary STL mesh in memory for 3MF and OBJ. The read is bounded by the catalog size and absolute storage limit, so reducing the upload setting preserves access to earlier imports.
- `GET /api/models/{id}/download` uses the same verified read and returns the original bytes as a browser attachment with the current catalog filename. The request uses the tab's selected library and holds a model-processing slot while serving the attachment.
- The Library loads Three.js and its STL loader on demand. The WebGL 2 renderer centers and scales the mesh for display and draws on camera changes and resize. All reads stay on the app's origin. File and graphics errors appear in the preview dialog while catalog operations remain available.

## Library geometry details

- `GET /api/models/{id}/details` uses the same verified storage read, mesh decoders, and worker slots as previews. It computes triangle count and the axis-aligned X, Y, and Z extents from the full mesh. 3MF geometry is measured in millimeters after build placement and unit conversion. STL and OBJ dimensions retain their coordinate values and have unspecified units. The result is derived on demand and works without WebGL.

## Automatic model thumbnails

- `GET /api/models/{id}/thumbnail` uses the same managed-path, size, and SHA-256 checks as the 3D preview. Import validation and thumbnail rendering share the model decoders. Pillow rasterizes a shaded, orthographic 192 × 144 PNG on the CPU. Meshes with more than 225,000 triangles use a bounded sample for the thumbnail.
- Library rows load these images lazily. The backend caches successful PNGs by file SHA-256 and renderer version in the local data directory. Cached images are reused across rename and restart, and the API can still serve an image if the cache is unwritable. Thumbnails are derived files and can be regenerated.
- The Library displays a placeholder if the model file or thumbnail is unavailable. Search, rename, and the user's 3D preview action remain available.

## Shared core
The FastAPI, React/TypeScript and SQLite foundation runs without containers. Three.js renders interactive previews and Pillow renders thumbnails for STL, 3MF, and OBJ. Trimesh remains a candidate for deeper model inspection. Docker Compose is the initial deployment format. Desktop wrapper technology remains undecided (Tauri/Electron candidates).

## Container deployment

- The multi-stage build uses Node 26.13.1 to build the frontend and runs the app under Python 3.13.18. The runtime serves the built frontend and API from FastAPI on one origin and runs Alembic before starting Uvicorn.
- The Compose service runs as an unprivileged user with a read-only root filesystem and separate writable volumes for the SQLite catalog and original model bytes. The Docker build context includes only the sources and dependency files needed to build it.
- The host port binds to loopback by default and the health check probes the migrated catalog. See the [Dockge guide](docs/dockge.md) for host access and persistent storage options.

## Components
- API: uploads, model queries, approved naming, settings and processing status.
- Storage service: configurable roots, safe paths, collision handling, immutable original bytes, staged writes and recovery.
- Catalog: stable IDs, original/current filename, relative storage path, SHA-256, format, size, dimensions with units/unknown, timestamps, previews, status and optional metadata/provenance.
- Processing: validate files, hash, extract metadata and render without rewriting the original. Bound memory, file size and archive expansion; isolate parsing; handle unsupported/corrupt data.
- UI: dashboard, library grid/list, import, review queue, settings, theme; 3D viewer with graceful fallback if graphics unavailable.
- Future provider interface: configurable AI endpoint, no AI required; local inference preferred, opt-in external providers later.

## Storage and portability
Keep SQLite on a local filesystem of the application host; do not share a live SQLite file across SMB clients. Model storage can be a local folder or mounted NAS path. Keep original filenames and provenance in catalog; use relative paths under configurable roots. Never follow unsafe archive paths, overwrite on rename, or assume STL units. Preserve 3MF settings and OBJ companion assets where present; define explicit unsupported cases before claiming support. Use one writer per library. No direct shared-database desktop access; future clients use the server API.

Backup holds an immediate SQLite transaction while it snapshots the catalog and copies referenced files. The backup manifest records the catalog SHA-256 and counts. Verify and restore check the catalog revision, path safety, file sizes, and original hashes. Restore writes to a new directory and preserves catalog states, including interrupted permanent deletes.

Settings uses the same snapshot and verification logic for local ZIP downloads and uploads. Verified recoveries are published under `restored-libraries` in the catalog data directory. A `library` query parameter identifies the recovered copy for catalog and model requests. Tabs and existing clients using the default URL keep addressing the original catalog. Directory-based recovery is available through the CLI and Compose environment settings. [Backup and restore guide](docs/backup.md)

## Security and deployment
Default to trusted local access; authentication and authorization requirements must be addressed before exposing a network service beyond a trusted single-user environment. No public exposure by default. Use bounded uploads, safe path validation, least privilege and no secrets in logs. Document LAN risk and deployment boundaries.

## Open decisions
Rendering engine, concrete dependencies and versions, supported minimum OS/hardware, upload limits, OBJ companion workflow, recovery strategy, desktop packaging, authentication model and license. Record decisions and test results here as implementation progresses.
