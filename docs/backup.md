# Back up and restore a library

A PrintHoarder backup contains a SQLite catalog, its referenced model files, and a verification manifest. It preserves current and original filenames, Recently deleted state, and the bytes of each stored original. Keep a copy on another drive for recovery from drive failure.

Backup takes a consistent catalog snapshot and checks each copied model against its catalog hash. Library writes can wait while a backup copies files. Thumbnail caches can be regenerated. Recovery requires a backup with a catalog revision compatible with the installed app.

## From Settings

1. Open **Settings → Backup and restore** and choose **Download backup**. Save the ZIP to a location you can access if the host fails.
2. To recover a ZIP downloaded from PrintHoarder, choose it under **PrintHoarder backup ZIP** and select **Restore backup**. Confirm replacement of the default Library. Back up the destination first if it contains models you want to keep. After verification, the catalog at the regular app URL matches the snapshot, including model IDs, names, import dates and Recently deleted items. This works with existing PrintHoarder ZIP backups.
3. New UI backups also carry the selected theme. Old ZIPs leave the theme unchanged. Host-specific settings such as ports, volume mappings, upload limits and credentials remain on the destination. Thumbnails regenerate when needed. Previous versions' recovered libraries remain accessible in Settings. To migrate one, open it and download its backup before restoring.

Allow space on the catalog volume for the ZIP and its expanded contents, and space on the models volume for restored originals. Destination-only models disappear from the catalog. Existing uncataloged files are not automatically erased. Browser backup and restore support ZIP files under 2 GiB with up to 40,000 entries. Use the directory-based commands below for larger libraries and existing CLI backups.

## Directory-based backups

Keep each command-line backup directory together. Allow enough space for a second copy of the library.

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
