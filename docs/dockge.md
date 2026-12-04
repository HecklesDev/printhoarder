# Deploy PrintHoarder with Dockge

Use a Linux Docker host with the Docker Compose plugin and an existing Dockge installation. Build the image from the PrintHoarder source bundle or a checkout of the repository. The host needs registry access for the base images and dependencies on the first build. The running app serves its UI and API on one port and works offline.

## Add the stack to Dockge

1. On the Docker host, find Dockge's configured stacks directory. In that directory, create a new `printhoarder` folder and extract the supplied archive there. Substitute the actual path where you copied the archive. You can also place a source checkout at that location if you have access to the private repository. Keep the folder name stable because it determines the Compose project and volume names.

   ```sh
   mkdir printhoarder
   tar -xzf /path/to/printhoarder-dockge.tar.gz -C printhoarder
   cd printhoarder
   ```
2. Run the following from that directory. The health check waits for the API to respond after Alembic upgrades the SQLite catalog.

   ```sh
   docker compose config -q
   docker compose up -d --build --wait
   docker compose ps
   ```

3. In Dockge, use **Scan Stacks Folder** if `printhoarder` is absent. Open the stack to inspect its status and logs. When updating the source, rerun the build command from the same directory. To bring up the already built image offline, use `docker compose up -d --no-build --wait`.

## Open the app

On the host, use `http://127.0.0.1:8080`. From another computer, forward the port over SSH and open the same address on your computer. Replace `USER@DOCKGE_HOST` with your SSH target.

```sh
ssh -N -L 8080:127.0.0.1:8080 USER@DOCKGE_HOST
```

If port 8080 on the Docker host is already in use, set `PRINTHOARDER_PORT` in a local `.env` beside `compose.yaml` and use the new port on the right side of the SSH forwarding rule. For direct access on a trusted private network, set `PRINTHOARDER_BIND_IP` to the host's private IPv4 address in that file. The app has no authentication. Keep the port off the public internet.

The default limit is 500 MiB per uploaded file. To change it, set `PRINTHOARDER_MAX_UPLOAD_MIB` to a whole number from 1 to 500 in the same `.env` and run `docker compose up -d --wait` in the existing stack directory. The Import page shows the effective limit.

## Persistent storage

The stack uses two Docker volumes on the host. Keep the catalog volume and Docker's data root on local disk so SQLite can manage its own locking and journal files.

| Volume | Container path | Contents |
| --- | --- | --- |
| `catalog` | `/var/lib/printhoarder/catalog` | SQLite catalog, journal files, and thumbnail cache |
| `models` | `/var/lib/printhoarder/models` | Original model bytes |

The container runs as UID and GID `10001`. To use a host directory or a host-mounted NAS for model storage, replace the `models:/var/lib/printhoarder/models` service mount with the following long-form bind mount and set `PRINTHOARDER_MODELS_PATH` in `.env` to its absolute host path. Set the directory's permissions or NAS mapping so UID and GID `10001` can write. Verify the share is mounted before starting the stack. Keep one running instance per catalog and model store.

```yaml
      - type: bind
        source: ${PRINTHOARDER_MODELS_PATH:?Set PRINTHOARDER_MODELS_PATH}
        target: /var/lib/printhoarder/models
        bind:
          create_host_path: false
```

Make the storage choice before importing models. If you later move the library, stop the app and copy the managed model tree and SQLite catalog together. Keep the named volumes during routine updates and recreation. Removing them deletes the data they contain.

Use the local backup commands to snapshot the catalog and original files. The recovery procedure restores into a new directory that the existing stack can open. [Backup and restore guide](backup.md)

## Verify persistence with a synthetic STL

Run this from the Docker host, using the stack's actual URL if you changed the bind address or port. Use a fresh test library or choose a unique filename if you already have a `dockge-smoke.stl` entry.

```sh
smoke_dir="$(mktemp -d)"
cat > "$smoke_dir/dockge-smoke.stl" <<'STL'
solid smoke
  facet normal 0 0 1
    outer loop
      vertex 0 0 0
      vertex 1 0 0
      vertex 0 1 0
    endloop
  endfacet
endsolid smoke
STL
sha256sum "$smoke_dir/dockge-smoke.stl"
curl -fsS http://127.0.0.1:8080/api/models \
  -H 'Content-Type: application/octet-stream' \
  -H 'X-Filename: dockge-smoke.stl' \
  --data-binary "@$smoke_dir/dockge-smoke.stl"
```

In the browser, rename the entry to `dockge-renamed.stl`. Recreate the service and query the same model.

```sh
docker compose up -d --force-recreate --no-build --wait
curl -fsS 'http://127.0.0.1:8080/api/models?q=dockge-renamed'
```

Confirm the response contains both `dockge-smoke.stl` as the original filename and `dockge-renamed.stl` as the current filename. Get the stored hash for that renamed entry with the following command. It must match the source hash printed before upload.

```sh
docker compose exec -T printhoarder python - <<'PY'
from hashlib import file_digest
from pathlib import Path
import os
import sqlite3

database = Path(os.environ["PRINTHOARDER_DATA_DIR"]) / "catalog.sqlite3"
with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as catalog:
    relative, expected = catalog.execute(
        "SELECT storage_path, sha256 FROM catalog_models "
        "WHERE original_filename = ? AND current_filename = ?",
        ("dockge-smoke.stl", "dockge-renamed.stl"),
    ).fetchone()
with (Path(os.environ["PRINTHOARDER_STORAGE_DIR"]) / relative).open("rb") as original:
    actual = file_digest(original, "sha256").hexdigest()
if actual != expected:
    raise SystemExit("The stored bytes differ from the catalog hash.")
print(actual)
PY
```

## Pull updates from GitHub Container Registry
For a Dockge host that has LAN and Tailscale IPv4 addresses, paste the contents of [compose.dockge.yaml](compose.dockge.yaml) into the existing stack. Keep the same stack name and volumes. Set PRINTHOARDER_BIND_IP and PRINTHOARDER_TAILSCALE_IP in the stack .env. The latest image tracks successful image builds from development. Use Dockge Update to pull and recreate. To roll back, replace latest with a previously published full commit SHA. Back up your Library before updates.
