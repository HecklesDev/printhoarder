# Back up and restore a library

A PrintHoarder backup is a directory containing a SQLite catalog, its referenced model files, and a verification manifest. It preserves current and original filenames, Recently deleted state, and the byte contents of each stored original. Keep the whole directory together and copy it to another drive for recovery from drive failure.

Create takes a consistent catalog snapshot and checks each copied model against its catalog hash. Library writes can wait while a backup copies files. Allow enough space for a second copy of the library. Thumbnail caches can be regenerated. Recovery requires a backup with a catalog revision compatible with the installed app.

## Windows native setup

From the repository root, use a new directory name for each backup and restore. The parent directory must already exist.

```powershell
$env:PYTHONPATH = (Resolve-Path backend).Path
New-Item -ItemType Directory -Force .\backups | Out-Null
.\.venv\Scripts\python.exe -m printhoarder.backup create .\backups\library-1
.\.venv\Scripts\python.exe -m printhoarder.backup verify .\backups\library-1
.\.venv\Scripts\python.exe -m printhoarder.backup restore .\backups\library-1 .\backups\recovered-1
```

To open the recovered copy, stop the native backend, set both paths below in its startup terminal, and start it again. The original library remains available at its previous paths.

```powershell
$env:PRINTHOARDER_DATA_DIR = (Resolve-Path .\backups\recovered-1).Path
$env:PRINTHOARDER_STORAGE_DIR = (Resolve-Path .\backups\recovered-1\library).Path
```

For native macOS or Linux, use `.venv/bin/python` and the same module commands with your platform's paths and environment syntax.

## Docker Desktop and Dockge

Run these commands from the existing Compose project directory. The example creates a backup inside the catalog volume, then copies it to the host. Create the host `backups` directory before the copy. Use a fresh backup name each time.

```sh
docker compose exec -T printhoarder mkdir -p /var/lib/printhoarder/catalog/backups
docker compose exec -T -e PYTHONPATH=/app/backend printhoarder python -m printhoarder.backup create /var/lib/printhoarder/catalog/backups/library-1
docker compose exec -T -e PYTHONPATH=/app/backend printhoarder python -m printhoarder.backup verify /var/lib/printhoarder/catalog/backups/library-1
docker compose cp printhoarder:/var/lib/printhoarder/catalog/backups/library-1 ./backups/
```

To restore a host backup, copy it into a fresh name inside `/var/lib/printhoarder/catalog/backups`. Use that new path as the source in the restore command. If the backup is already in the volume, use its existing path.

```sh
docker compose exec -T printhoarder mkdir -p /var/lib/printhoarder/catalog/backups
docker compose cp ./backups/library-1 printhoarder:/var/lib/printhoarder/catalog/backups/imported-1
```

Restore writes into a new path and refuses an existing destination. This example uses the backup already in the volume from the create command.

```sh
docker compose exec -T printhoarder mkdir -p /var/lib/printhoarder/catalog/restores
docker compose exec -T -e PYTHONPATH=/app/backend printhoarder python -m printhoarder.backup restore /var/lib/printhoarder/catalog/backups/library-1 /var/lib/printhoarder/catalog/restores/recovered-1
```

To switch the running app, add these paths to the existing Compose project's `.env` and run `docker compose up -d --wait` in the same directory. This switches the existing service to the recovered copy. Keep the original volumes until you have checked the recovered library.

```dotenv
PRINTHOARDER_COMPOSE_DATA_DIR=/var/lib/printhoarder/catalog/restores/recovered-1
PRINTHOARDER_COMPOSE_STORAGE_DIR=/var/lib/printhoarder/catalog/restores/recovered-1/library
```
