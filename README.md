# Motic Music Graph AI — GD4 shared repository starter

> **Hướng dẫn chạy phần Tuấn (tiếng Việt): [HUONG_DAN_CHAY.md](HUONG_DAN_CHAY.md)**
>
> **Bàn giao phần Quy, cách tính Hybrid và cách xuất CSV: [GD4_QUY_HYBRID_HANDOFF.md](docs/GD4_QUY_HYBRID_HANDOFF.md)**

This ZIP is organized as a **shared group repository**. Tuấn's infrastructure/API module is implemented; folders and integration documents make the handoff points clear for Vân, Quy, Quỳnh, Khoa and Thịnh. It does not pretend to implement the other members' assigned modules.

## What is included

- Docker Compose: PostgreSQL 16 + Neo4j 5.26.
- PostgreSQL schema and data contract for Vân's loader.
- Tuấn's scripts to validate the database handoff, check connectivity, synchronize PostgreSQL → Neo4j, and check Jamendo stream availability.
- Cypher queries for graph visualization and graph counts.
- Unit tests and setup/runbook documents.
- Suggested shared Git workflow and team integration branches.

## Repository structure

```text
motic-music-graph-ai-gd4/
├── docker-compose.yml
├── .env.example
├── requirements.txt
├── database/
│   └── 001_schema.sql
├── infrastructure/                 # TUẤN
│   ├── common.py
│   ├── validate_recordings.py
│   ├── smoke_test.py
│   ├── sync_to_neo4j.py
│   ├── check_playable.py
│   ├── summarize_playability.py
│   └── play_one.py
├── cypher/
│   ├── show_graph.cypher
│   └── summary.cypher
├── docs/
│   ├── DATA_CONTRACT.md
│   ├── TUAN_HANDOFF.md
│   ├── GIT_WORKFLOW.md
│   └── SCREENSHOT_CHECKLIST.md
├── examples/
│   └── recordings_contract_sample.csv
├── tests/
└── output/
```

## Quick start (Windows PowerShell)

Run in this folder:

```powershell
Copy-Item .env.example .env
notepad .env
```

Set local `POSTGRES_PASSWORD`, `NEO4J_PASSWORD`, and `JAMENDO_CLIENT_ID`. Do not commit `.env`.

```powershell
docker compose up -d
docker compose ps

py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

python -m infrastructure.smoke_test
python -m infrastructure.validate_recordings
python -m infrastructure.sync_to_neo4j --limit 50 --dry-run
python -m infrastructure.sync_to_neo4j --limit 50
python -m infrastructure.check_playable --limit 50
python -m infrastructure.play_one
```

If a local PostgreSQL already uses port 5432, set `POSTGRES_PORT=5433` in `.env`.

Read `docs/TUAN_HANDOFF.md` for full commands, the all-records run, Neo4j screenshot steps, evidence requirements and troubleshooting.

## Current implementation boundary

- The ZIP contains code, SQL, configuration examples, docs and tests. It does **not** contain the group's MTG-Jamendo data, a real Jamendo client ID, a populated database, or a real Neo4j screenshot.
- `recordings_contract_sample.csv` is a header-only template, not experimental data.
- Unit tests use mock API responses. They do not prove that Docker, PostgreSQL, Neo4j or Jamendo have been successfully connected in the group's environment.
- Tuấn's scripts are ready for an integration run after Vân loads rows matching `docs/DATA_CONTRACT.md`.

## Test

```powershell
pytest -q
python -m compileall infrastructure tests
```

## References

- MTG-Jamendo dataset and metadata format: https://github.com/MTG/mtg-jamendo-dataset
- Jamendo `/tracks` API: https://developer.jamendo.com/v3.0/tracks
- Jamendo `/tracks/file` API: https://developer.jamendo.com/v3.0/tracks/file
- Jamendo API terms: https://developer.jamendo.com/v3.0/docs
