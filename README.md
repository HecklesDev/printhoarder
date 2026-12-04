# PrintHoarder

**Hoard smarter. Print more.**

AI-assisted, cross-platform 3D printing model management.

PrintHoarder aims to make scattered 3D model collections easy to browse, identify and organize, regardless of operating system, hardware or budget.

## Principles
- Docker-first, never Docker-dependent. Windows, macOS and Linux desktop editions are future targets.
- Core features work offline, without AI, dedicated GPU, mandatory accounts, subscriptions or telemetry.
- Users own their files. Never silently overwrite, delete or alter original models.
- Respect creators: retain embedded attribution, licenses and source metadata; never invent provenance.
- Optional internet lookup and remote AI must be explicitly configurable; never transmit private model data without permission.

## Status
The v0.1.0 foundation runs locally and includes batch STL, 3MF, and OBJ import with exact duplicate detection, filename search, catalog rename, recoverable deletion, automatic thumbnails, mesh details, and an interactive 3D preview. The v0.1.0 release remains in development.

## Run with Docker Compose

From the checkout root on a Docker host, run `docker compose up -d --build --wait` and open `http://127.0.0.1:8080` on the host. See the [Dockge deployment guide](docs/dockge.md) for stack discovery, remote access, storage configuration, and the persistence check.

## Run locally

Install Python 3.13 and Node.js 22.12+ on the Node 22 line, or Node.js 24+. The development baseline is Python 3.13.17, pip 26.2.2, Node 26.13.1, and npm 11.20.0. Run the commands from the repository root. On Windows, skip the venv creation command if `.venv` already exists.

### Windows backend

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic -c backend/alembic.ini upgrade head
.\.venv\Scripts\python.exe -m uvicorn --app-dir backend printhoarder.main:create_app --factory --host 127.0.0.1 --port 8000
```

### Windows frontend

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

### macOS and Linux backend

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
.venv/bin/python -m uvicorn --app-dir backend printhoarder.main:create_app --factory --host 127.0.0.1 --port 8000
```

### macOS and Linux frontend

```sh
cd frontend
npm ci
npm run dev
```

Open [PrintHoarder](http://127.0.0.1:5173). Check the API at [`/api/health`](http://127.0.0.1:8000/api/health). Windows is the initial development platform. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for the validation results.

## Import and organize a model

1. In **Import**, drop or browse for one or more `.stl`, `.3mf`, or `.obj` files and select **Import files**. The page shows the effective per-file upload limit. The batch shows the result for each file and lets you retry failed uploads. Leaving the page stops the remaining batch.
2. Open **Library** to see thumbnails and use **Search filenames** to find the original or current name.
3. Select **Rename**, keep the file's `.stl` or `.3mf` extension, and save. Names must be portable and unique among current catalog names, ignoring case and equivalent Unicode spellings.
4. Select **Details** to see the local import date and time, original file size, embedded creator and license, triangle count, and X × Y × Z dimensions. PrintHoarder reads recognized attribution fields from root 3MF model metadata, labeled OBJ comments, and labeled STL headers. Missing or unrecognized attribution appears as **Unknown**. 3MF dimensions are in millimeters. STL and OBJ dimensions have unspecified units. Select **3D preview** to rotate and zoom or **Download** to save the original file under its current Library name.
5. Select **Delete** and confirm to move a model to **Recently deleted**. Select **Restore** there to return it to the Library.
6. In **Recently deleted**, check individual models or use **Select all shown** to select the current search results. Choose **Permanently delete** and confirm to free the space used by those files. This removes PrintHoarder’s stored copies and their catalog entries irreversibly.

PrintHoarder stores a byte-for-byte copy in its managed storage directory and records its SHA-256 hash and original filename. Rename changes the filename displayed in the catalog. Existing Phase 1 catalogs can be upgraded with the same Alembic startup command.

If you import a model file with bytes identical to an active Library entry, PrintHoarder shows that entry's current name and keeps the existing copy. This also catches a copy saved under a different filename. Names can be reused after deletion. If an active entry uses a deleted model's name, free the name before restoring the deleted entry.

Thumbnails are generated locally as model rows come into view. Very dense meshes use sampled thumbnails. The app caches the PNGs under `thumbnails/` in the application data directory. The interactive preview uses the full mesh and requires WebGL 2. Thumbnails, search, and rename are available without WebGL.

3MF previews show mesh geometry, including build placements and references to model parts within the archive. Previews use a uniform color. Slicer settings, colors, and metadata stay in the original archive. Import supports core mesh builds and same-unit Production assemblies, with limits of 512 ZIP entries, 2 GiB expanded archive data, 1 GiB of parsed model XML, 12,000,000 combined vertex and triangle records, and 8,000,000 assembled triangles.

OBJ import supports a single polygon mesh file with up to 2,000,000 vertices and 2,000,000 triangles after triangulation. OBJ thumbnails and previews show geometry in a uniform color. Keep any companion MTL and texture files alongside your source OBJ for use in other apps.

## Configure storage and uploads

Set `PRINTHOARDER_DATA_DIR` and optionally `PRINTHOARDER_STORAGE_DIR` in the backend terminal before running Alembic and Uvicorn. Absolute paths are recommended. Relative overrides resolve from the current working directory.

| Variable | Default | Purpose |
| --- | --- | --- |
| `PRINTHOARDER_DATA_DIR` | Repository `data/` | Local directory for `catalog.sqlite3` and the thumbnail cache. Use a local disk. |
| `PRINTHOARDER_STORAGE_DIR` | `library/` inside the data directory | Managed model storage directory. Use a local folder or a mounted NAS path. |
| `PRINTHOARDER_MAX_UPLOAD_MIB` | `500` in Compose, `50` for native runs | Per-file upload limit in MiB. Set a whole number from 1 to 500. |

Keep the SQLite data directory on a local filesystem even when model storage uses NAS. Keep custom data and storage directories outside Git's tracked tree. Both servers default to loopback and are intended for local development. Install dependencies once before working offline.

Set `PRINTHOARDER_MAX_UPLOAD_MIB` in the backend environment for native runs or in the Compose project’s `.env` for Docker. Restart the native backend or run `docker compose up -d --wait` after changing the setting. The server holds uploads in memory during validation. Each format also has its own validation limits. Previously imported files remain viewable if you lower the upload limit.

## Back up your library

Open **Settings → Backup and restore** to download a ZIP of your library, replace the default Library from a verified backup, or open a legacy recovered copy. The local backup commands also support directory-based backups. [Backup and restore guide](docs/backup.md)

## Verify and build

From the root on Windows, run `.\.venv\Scripts\python.exe -m pytest` and `npm.cmd --prefix frontend run build`. On macOS/Linux, use `.venv/bin/python -m pytest` and `npm --prefix frontend run build`. To serve the build locally with the backend running, use `npm.cmd --prefix frontend run preview` (or `npm` on macOS/Linux) and open [port 4173](http://127.0.0.1:4173). When serving the build separately, route `/api` to the backend on the same origin.

The GitHub Checks workflow runs the backend tests, frontend build, and `docker compose config --quiet` for pull requests targeting `development`.

Read [PROJECT_STATUS.md](PROJECT_STATUS.md), [ROADMAP.md](ROADMAP.md), [ARCHITECTURE.md](ARCHITECTURE.md), [CONTRIBUTING.md](CONTRIBUTING.md) and [AGENTS.md](AGENTS.md).

The repository is private. PrintHoarder is the approved development name; formal trademark clearance and licensing are pending before public distribution. The proposed tagline and amber/charcoal branding are not final.
