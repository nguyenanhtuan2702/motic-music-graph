# Tuấn — GD4 handoff and runbook

## Scope from the group plan

Tuấn owns the environment and integration segment:

1. Docker Compose for PostgreSQL and Neo4j.
2. PostgreSQL → Neo4j synchronization.
3. Jamendo API lookup for each selected track, retrieving the stream URL and checking whether the stream endpoint is reachable.
4. A real Neo4j graph screenshot for the group report.

Vân owns acquisition/cleaning/vectorization and inserts the data. Tuấn should not invent missing source IDs or silently fill missing metadata.

## Files owned by Tuấn

| File | Purpose |
|---|---|
| `docker-compose.yml` | Starts PostgreSQL 16 and Neo4j 5.26 |
| `database/001_schema.sql` | Shared PostgreSQL data contract |
| `infrastructure/validate_recordings.py` | Checks Vân's DB handoff |
| `infrastructure/smoke_test.py` | Verifies PostgreSQL and Neo4j connections |
| `infrastructure/sync_to_neo4j.py` | Batch, idempotent graph synchronization |
| `infrastructure/check_playable.py` | Jamendo API lookup, stream probe, DB/CSV persistence |
| `infrastructure/summarize_playability.py` | Creates report-ready counts from CSV |
| `infrastructure/play_one.py` | Re-probes one playable track and opens it in the default player ("phát thử 1 bài") |
| `cypher/*.cypher` | Graph inspection and summary queries |

## Local setup (Windows PowerShell)

Run commands from the repository root:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set unique local passwords in `.env`, and set `JAMENDO_CLIENT_ID` after obtaining the team's developer credential. Keep `.env` private and never commit it.

Start services:

```powershell
docker compose up -d
docker compose ps
docker compose logs postgres
docker compose logs neo4j
```

Install Python dependencies:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Check both services and the PostgreSQL tables:

```powershell
python -m infrastructure.smoke_test
```

## Recommended execution order

**A. Validate Vân's data before importing**

```powershell
python -m infrastructure.validate_recordings
```

Review `output/data_validation.json`. Check that there are approximately 1,000 records, expected vector dimensions, and no missing Jamendo IDs for the API sample. A missing vector or tag is a data handoff issue to discuss with Vân, not a value Tuấn should fabricate.

**B. Run a PostgreSQL-only dry run**

```powershell
python -m infrastructure.sync_to_neo4j --limit 50 --dry-run
```

This validates and maps the first 50 rows without opening a Neo4j write session.

**C. Synchronize a small sample**

```powershell
python -m infrastructure.sync_to_neo4j --limit 50
```

Check the Neo4j Browser, then synchronize all rows:

```powershell
python -m infrastructure.sync_to_neo4j
```

The script uses `MERGE` and unique constraints, so rerunning it is safe for the same source data. It refreshes only relationships owned by this module (`PERFORMED_BY`, `IN_ALBUM`, `HAS_GENRE`, `HAS_MOOD`, `FEATURES_INSTRUMENT`); it does not delete other modules' relationships.

**D. Check Jamendo stream URLs**

Start with 50 rows:

```powershell
python -m infrastructure.check_playable --limit 50
```

If the sample looks correct, continue the remaining unchecked rows:

```powershell
python -m infrastructure.check_playable --only-unchecked
```

The checker uses Jamendo's `/tracks/` read method and takes its `audio` field as the stream URL. It probes a single byte through HTTP Range rather than intentionally downloading the complete track. It stores the latest status in PostgreSQL and a timestamped CSV snapshot in `output/`.

**E. Create report counts**

```powershell
python -m infrastructure.summarize_playability output/playability_results_YYYYMMDD_HHMMSS.csv
```

Replace the example filename with the CSV actually produced. The JSON summary is written to `output/playability_summary.json`.

## Neo4j Browser screenshot

1. Open `http://localhost:7474` and sign in with the credentials from `.env`.
2. Open `cypher/show_graph.cypher`, copy the query into the Browser and run it.
3. Use Graph view; make sure labels and relationships are readable.
4. Save a screenshot in the group's report evidence folder.
5. Run `cypher/summary.cypher` and record the actual counts.

The ZIP intentionally does not contain a fabricated graph screenshot. The screenshot must come from the database after the real dataset has been imported.

## Evidence to send Khoa/Thịnh

- `docker compose ps` showing both services healthy.
- `output/data_validation.json`.
- Terminal output from full `sync_to_neo4j.py` run.
- Neo4j Browser screenshot and graph node/relationship counts.
- The timestamped `playability_results_*.csv` and `playability_summary.json`.
- A short note stating which run used 50 sample tracks and which run used the full dataset.

## Troubleshooting

| Symptom | Check |
|---|---|
| Compose refuses to start | `.env` passwords are missing; set `POSTGRES_PASSWORD` and `NEO4J_PASSWORD` |
| PostgreSQL connection refused | `docker compose ps`, logs, and local port 5432 collision |
| `relation recordings does not exist` | Apply `database/001_schema.sql` to the current volume; do not delete the volume blindly |
| `missing jamendo_id` in validation | Confirm Vân kept the numeric source track ID |
| Jamendo API 401/403 | Verify `JAMENDO_CLIENT_ID` and the app setup |
| `track_not_found` | Check that `jamendo_id` is the source Jamendo track ID, not a row number |
| Graph sync shows no tags | Check that Vân separated tag prefixes into the correct arrays |
| Neo4j auth error after password change | Neo4j retains its initialized credentials in the data volume; changing `.env` alone does not reset an existing database password |
| Stream probe fails | Preserve the status/error in CSV; a result is only a technical observation at check time |

## Important interpretation of `is_playable`

`is_playable = true` means that the API supplied a stream URL and the probe received a non-empty HTTPS response with HTTP 200 or 206 at the time of the check. It is not a guarantee of permanent availability or universal playback compatibility.

Jamendo documents `audio` as the stream URL and `audiodownload` as the download URL. `audiodownload_allowed` is about whether an app may offer a download; it must not be used as the playback test.
