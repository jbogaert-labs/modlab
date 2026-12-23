# Backups

*English · [Nederlands](backups.nl.md)*

**Make a backup of your mods and saves before you start.** Many plugins are still *Experimental*.

- **Automatic backups**: every ModLab tool makes a backup on the game PC before it writes a game file, and refuses to
  write while the game is running. Each tool can put its own changes back.
- **Backup all** (Forza Horizon 6 → *FH6 Backup all*): a full copy of the engine audio (EngineSynth, ModularCars) and
  `zipmanifest`, with a sha256 manifest, stored on the game PC next to the game folder in `ModLab-backups/`. **Restore** first makes a
  backup of the current state, then puts back only the files that changed.
- **Crash log**: shows game crashes with error code and module, linked to what ModLab changed just before, and rolls
  back everything since a chosen moment in one go (dry run first).
- **Saves**: ModLab does not touch your saves, but copy your save folder yourself before you try experimental plugins.
- **ModLab's own data** is in the `data` folder next to `compose.yaml`: see below.

![The Backup all page with three backups](assets/screenshots/backup.png)

## ModLab's own data

Settings, the login, projects, engine sound banks and the database are in `data`. Make a backup while ModLab runs, in the
folder with `compose.yaml`:

```bash
docker compose exec -u app modlab python -m plugins.data_backup create
```

The file ends up in `data/own-backups`. It leaves out `data/uploads` and `data/jobs` (recordings and builds), because
those can be very large; add `--full` to include them. **Copy the file and `.env` to another machine**: `.env` holds the
key for stored passwords and is not in the backup. The file holds your login and keys, so keep it private. ModLab never
deletes these backups itself.

**Restore:**

```bash
docker compose stop modlab
docker compose run --rm modlab python -m plugins.data_backup restore /data/own-backups/<file>
docker compose up -d
```

The backup is checked completely before anything changes. What was there moves to `data/before-restore-<time>`; delete
that folder when everything works. A backup without `--full` leaves `uploads` and `jobs` as they are,
and builds made after the backup stay in the lists.

Copying the folder yourself also works: stop ModLab first and always copy or put back **the whole folder**. Never put back
`modlab.db` alone: a newer `modlab.db-wal` next to an older `modlab.db` damages the database.

**"The database is damaged"** in the log: ModLab does not start then and changes nothing. Restore a backup as above. No
backup? ModLab copies the database before an update changes its tables, to `data/database-copies`. With ModLab stopped,
move `modlab.db`, `modlab.db-wal` and `modlab.db-shm` away, copy the newest file from that folder to `data/modlab.db` and
start again.
