# Backups

Every company backs itself up once a day: its database, and its folder's settings, license, keys and knowledge.
Nothing needs switching on.

```bash
./bin/agentco backup                   # one now
./bin/agentco backup list              # the backups there are
./bin/agentco backup check             # prove the newest restores (into a scratch database, deleted afterwards)
./bin/agentco backup restore FILE      # put one back (asks first; --yes in scripts)
```

`./bin/agentco status` shows the last backup. `./bin/agentco doctor` warns when there is none, when the last one
failed, or when it is more than 36 hours old. The owner gets a Telegram message the day a backup fails.

## What a backup is

One file, `backups/<id>-<YYYYmmdd-HHMMSS>.tar.gz`, readable only by the company's user, because it holds the
company's keys:

| Inside | What |
|---|---|
| `backup.json` | the company, when, the platform version, rows per table |
| `database.dump` | the whole database (`pg_dump`), taken in the same snapshot as the row counts |
| `company/` | `company.yaml`, `license.json`, `.env`, `knowledge/`, `packages/`, `prompts/` |

Logs, builds and run files are left out: they are made again. The backups folder carries its own `.gitignore`, and
the template check refuses backups, so a backup never ends up in a repository.

## Settings

```yaml
backup:
  time: "03:30"            # every day from this time, in the company's timezone (after a restart it catches up)
  keep: 14                 # how many are kept; the oldest goes once a new one is made
  folder: ""               # default: <company folder>/backups
  copy_command: "rclone copy {file} remote:agentco-backups"   # optional: off the server after each one
  enabled: true
```

A backup on the same disk does not survive the disk. Give real clients a `copy_command` that sends each backup to
another place: `rclone copy {file} remote:…`, `scp {file} backup@other-server:…`, or a copy to a mounted drive.
`{file}` is the new backup's path. The command runs without a shell, as the company's user. If it fails, the backup
itself is still kept, and the owner is told.

## Restoring

**On the same server** (a mistake, a bad import): `./bin/agentco backup restore FILE`. The company is stopped first.
Its database and folder go back to the backup; this server's own database login is kept. Then start it again.

**On a new server** (the old one is gone):

```bash
./install.sh --yes --no-setup
./bin/agentco backup restore /path/to/<id>-….tar.gz --company ~/agentco/client-<id>
./bin/agentco start --company ~/agentco/client-<id>
```

The restore creates the folder, the company's database and a new database login, then puts everything back:
settings, license, keys, knowledge and data. The license stays valid, because it belongs to the company, not to the
server.

Check a restore once on every new client: `./bin/agentco backup check` restores into a scratch database and
compares the rows with the backup's own count. Without PostgreSQL administrator rights (a Linux server where
`sudo -u postgres` needs a password), it only reads the archive's contents and says so.

## Needs

`pg_dump`, `pg_restore` and `psql`, which come with PostgreSQL. The newest installed version is used, wherever it is
(Homebrew's `postgresql@17` is not on the PATH).

A restore in place runs in one transaction — all of it, or nothing: the dump becomes a script that `psql
--single-transaction` runs after dropping `messages` itself (databases from before migration 0005 kept it in monthly
partitions, which `pg_restore --clean` cannot replace).
