# NZ Stats Intelligence Dashboard

A self-hosted dashboard that turns Stats NZ releases into explained statistics: what changed, how the
result compares with history, and whether earlier estimates were revised. It checks Stats NZ on a
release-aware schedule (Pacific/Auckland), stores every release's official data files as a dated
vintage, and generates deterministic, evidence-linked findings. Nothing paid runs by itself, and alerts are
local only (a log and `data/ops/alerts.jsonl`, never a network channel).

**Implemented official-statistics categories**: international migration, electronic card transactions (ECT),
consumers price index (CPI), gross domestic product (GDP) and labour market statistics. Pages: Economic overview,
Release analysis, Migration, Inflation, Electronic card transactions, GDP, Labour market, Release calendar, Data
health and Stories. The Official Cash Rate page shows the rate, its dates and
its history once the Reserve Bank's own files are imported (`nzstats ocr-import`); automatic collection is off until the
owner approves the source, and the public site holds no rate ([details](docs/data-sources/ocr.md)).
On a local server with internal analysis on, `/briefing` is an economic briefing written, checked and stored automatically when the dashboard
opens ([details](docs/phase-5a-economic-briefing.md)); `/forecasts` evaluates stored forecasts; `/econometrics` tests
and shows nowcasts of GDP, CPI and unemployment ([details](docs/phase-5b-econometrics.md)), with monthly prices, tested ranges and a track record
of forecasts stored before their results ([details](docs/phase-5c-inflation-intelligence.md)). None is on the public site.
Housing, trade, population, the Data Explorer and the Revision Explorer are not built. The current state is in
[docs/progress.md](docs/progress.md); earlier entries there are dated historical records.

**Institutional commentary and AI (separate, gated, off by default).** RBNZ and Treasury documents can be
imported by hand; nothing is crawled automatically. Hosted AI processing is permitted for Treasury only, and only
through the operator-run, spend-capped `nzstats research run-policy` in a real terminal. Its output is shown only as
an internal, loopback-only "AI Economic Intelligence" section with each claim's checks, never publicly, in a
snapshot or on the Netlify site. See [docs/data-sources/research.md](docs/data-sources/research.md).

Source: Stats NZ (stats.govt.nz), licensed under Creative Commons Attribution 4.0. This project is
independent and is not endorsed by Stats NZ.

## Run it (Docker Compose)

Requires Docker with Compose v2.

```sh
cp .env.example .env          # then set NZSTATS_CONTACT (see below)
mkdir -p data && sudo chown 10001:10001 data   # Linux/Synology: the container user must own ./data
docker compose up -d --build
docker compose exec nzstats nzstats discover   # refresh the release calendar
docker compose exec nzstats nzstats backfill   # ingest historical releases (slow, see below)
```

Open http://localhost:8000. (On Docker Desktop for Mac or Windows the `chown` is not needed.) If the container restarts in a loop, check `docker compose logs nzstats` for a permission error on `/data`.

- `NZSTATS_CONTACT` is appended to the User-Agent so Stats NZ can reach the operator. Use an address you
  are happy to share with them; leave it blank to send no contact detail.
- Stats NZ's `robots.txt` asks for a 10 second crawl delay, which the app enforces
  (`NZSTATS_MIN_INTERVAL_SECONDS` cannot be set below 10). A backfill makes one request per release month
  plus three per release, so expect on the order of 15 to 25 minutes for the 2024-06 onward window.
  The app is usable while it runs; the Data health page shows progress.
- After the first backfill the container (which runs `--refresh scheduler`) keeps itself current: the calendar
  refreshes daily, each release is polled shortly after its scheduled publication time (10:45 Auckland), and a
  catch-up job covers downtime. A local `scripts/run.sh` has no scheduler: it makes one bounded check each time the
  dashboard is opened (see [Local development](#local-development)). Neither mode re-checks a release that already
  has data (see [Known limitations](#known-limitations)).

### Start, stop, update

```sh
docker compose stop            # stop
docker compose up -d           # start
scripts/backup.sh              # BEFORE updating: see the note below
git pull && docker compose up -d --build   # update; the database migrates itself on start
docker compose logs -f nzstats
```

The database migrates itself the moment the new version starts (`serve`, `health`, `alert-check` and most `research`
commands do), so take the backup **before** `git pull` and the restart. `nzstats backup` copies an existing database
exactly as it is, without migrating it; a backup of an older schema is valid and says to run `nzstats migrate` after it is
restored. A backup taken after the new version has started holds the new schema and cannot undo the migration.

### Back up and restore

```sh
scripts/backup.sh              # consistent online copy -> data/backups/nzstats-<date>.db
```

`nzstats backup` checks its own copy. Before restoring, verify the file you will restore (read-only; it also checks
that the append-only research guards are present and, with `--raw-dir`, that every raw file it references exists):

```sh
docker compose exec nzstats nzstats verify-backup /data/backups/nzstats-<date>.db --raw-dir /data/raw --live /data/nzstats.db
```

To restore: `docker compose stop`, replace `data/nzstats.db` with the verified backup (delete any
`data/nzstats.db-wal` and `-shm` files), then `docker compose up -d` and run `verify-backup` on `data/nzstats.db`.
Raw Stats NZ files in `data/raw/` are content-addressed and can be re-fetched, but manually imported research documents
cannot: copy `data/raw/` with every backup.

### Public website (optional)

The dashboard can also be published as a static site on Netlify from validated JSON snapshots, without exposing the
database or the API. Nothing is published unless you enable it: see [docs/netlify-deployment.md](docs/netlify-deployment.md).

### Synology NAS

1. Install **Container Manager**, clone or upload this repository to a shared folder, and use SSH (or a
   Container Manager "Project") to run `docker compose up -d --build` in that folder.
2. The container runs as UID/GID 10001 by default and must be able to write `./data`. Either
   `chown 10001:10001 data` or set `NZSTATS_UID` and `NZSTATS_GID` in `.env` to the owner of the folder
   (`id <user>` over SSH).
3. Put it behind the DSM reverse proxy (Control Panel, Login Portal, Advanced, Reverse Proxy) with an
   HTTPS certificate rather than exposing port 8000.
4. Keep the instance private (LAN or VPN). Stats NZ's terms-and-conditions page could not be machine-read,
   so review it before making the dashboard public.
5. Leave `NZSTATS_PUBLIC_RESEARCH` unset here. The research routes have no login, so with it set `nzstats serve`
   refuses to start on any address but loopback, which the container's `0.0.0.0` is not. A private research preview
   runs on the owner's machine (`nzstats serve --host 127.0.0.1`); see `docs/data-sources/research.md`.

## Local development

Quick start without Docker: `scripts/run.sh` (or double-click `Start Dashboard.command`). The first run installs
dependencies and builds the UI, then serves on http://localhost:8000. Each time you open the dashboard it checks Stats NZ
once for missing releases and updates the charts; `scripts/run.sh --offline` never contacts Stats NZ. See
[docs/phase-4g-on-open-refresh.md](docs/phase-4g-on-open-refresh.md).

```sh
python3 -m venv backend/.venv && . backend/.venv/bin/activate
pip install -e 'backend[dev]'
cd backend && pytest && ruff check . && ruff format --check .

cd ../frontend && npm ci
npm run dev                    # Vite on :5173, proxies /api to :8000
nzstats serve --offline        # in another shell: API on stored data, never contacts Stats NZ
```

Test and build commands:

| What | Command |
|---|---|
| Backend tests, lint, format | `cd backend && pytest && ruff check . && ruff format --check .` |
| Frontend unit tests | `cd frontend && npm test` |
| Frontend types and build | `cd frontend && npm run typecheck && npm run build` |
| Regenerate API types | `cd frontend && npm run gen:api` (needs the backend venv active) |
| Regenerate frontend fixtures | `cd backend && python ../scripts/dump_frontend_fixtures.py` |
| End-to-end (desktop and mobile) | `cd frontend && npm run build && npx playwright install chromium && npx playwright test` |

The end-to-end suite seeds a database from real Stats NZ fixture files (`scripts/seed_e2e_db.py`) and
serves the built app; it never contacts stats.govt.nz.

## Known limitations

- Migration, ECT, CPI, GDP and labour market statistics are implemented. A category with no stored release
  appears on the Overview as "not yet active", as do housing, trade and population, which have no source wired in.
- Reprocessing: every ingest parses and validates the source, then compares canonical statistical data.
  Editorial titles and file formatting do not create corrections. Parser fixes that change the parsed
  statistics create a new vintage while preserving existing history; identical statistics are unchanged.
  **Nothing re-checks a release once it has data**: the on-open check, the scheduler and `ingest --due` all skip a
  release that has a stored vintage, and nothing warns when Stats NZ corrects or re-posts one. A correction under
  the same release page is only picked up by a manual `nzstats ingest --release-key <key>` (one release), or by
  `nzstats backfill` over a period range (which re-downloads every stored release in range, about three requests each); either
  re-downloads, and stores a new
  vintage and the `corrected` status only if the statistics differ). Revisions published in a *later* release arrive
  normally, as new vintages. See [docs/repository-health-review-2026-11-09.md](docs/repository-health-review-2026-11-09.md).
- Revision history only covers releases captured since the oldest backfilled vintage. Stats NZ's older
  migration files (before 2024-06) are missing or use a different layout for many months; see
  [docs/data-sources/migration-vintage-depth.md](docs/data-sources/migration-vintage-depth.md). The UI
  states this wherever revisions are shown.
- Release discovery uses an ICS export (official) and the month listing endpoint behind the Stats NZ
  site's own calendar. The latter is undocumented and may change without notice.
- Country rankings are derived (sums of the published monthly estimates); regions and "Not Stated" are
  never ranked as countries.
- The Stats NZ API Portal (ADE) needs registration and a key and has no vintage history; it is not used.

## Documentation

ECT source verification, rounding reconciliation and bounded backfill commands:
[Electronic Card Transactions](docs/data-sources/ect.md). The dashboard is at
`/electronic-card-transactions`. To capture the latest full history and a genuine previous vintage:

```sh
nzstats backfill --series-slug electronic-card-transactions --since 2026-08 --until 2026-09
```

Future ECT releases are picked up by the container's scheduler or by the on-open check of a local run, not by a
separate job. Database migration 003 preserves measurement definitions per vintage; back up the database
**before** updating an existing installation (see [Start, stop, update](#start-stop-update)).

[Architecture](docs/architecture.md) · [Data-source registry](docs/data-sources.md) ·
[Data dictionary](docs/data-dictionary.md) · [Troubleshooting](docs/troubleshooting.md) ·
[Progress and verification record](docs/progress.md) · [Design spec](docs/superpowers/specs/2026-10-11-nz-stats-dashboard-design.md) ·
[Phase 1 plan](docs/superpowers/plans/2026-10-11-nz-stats-dashboard-phase-1.md)
