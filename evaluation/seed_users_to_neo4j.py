#!/usr/bin/env python3
"""Seed the shared synthetic evaluation users into the existing Neo4j graph."""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any

from infrastructure.common import get_neo4j_driver

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_USERS_PATH = PROJECT_ROOT / "data" / "gd4_recordings_1000" / "users.json"

CREATE_USER_CONSTRAINT = (
    "CREATE CONSTRAINT user_user_id IF NOT EXISTS "
    "FOR (u:User) REQUIRE u.user_id IS UNIQUE"
)

PREFLIGHT_TRACKS = """
UNWIND $recording_ids AS value
OPTIONAL MATCH (t:Track {recording_id: value})
WITH value, t WHERE t IS NULL
RETURN value AS missing
ORDER BY missing
"""

PREFLIGHT_GENRES = """
UNWIND $names AS value
OPTIONAL MATCH (n:Genre {name: value})
WITH value, n WHERE n IS NULL
RETURN value AS missing
ORDER BY missing
"""

PREFLIGHT_MOODS = """
UNWIND $names AS value
OPTIONAL MATCH (n:Mood {name: value})
WITH value, n WHERE n IS NULL
RETURN value AS missing
ORDER BY missing
"""

PREFLIGHT_INSTRUMENTS = """
UNWIND $names AS value
OPTIONAL MATCH (n:Instrument {name: value})
WITH value, n WHERE n IS NULL
RETURN value AS missing
ORDER BY missing
"""

UPSERT_USERS = """
UNWIND $rows AS row
MERGE (u:User {user_id: row.user_id})
SET u.display_name = row.display_name,
    u.profile_type = row.profile_type,
    u.profile_description = row.profile_description
"""

UPSERT_LIKES = """
UNWIND $rows AS row
MATCH (u:User {user_id: row.user_id})
MATCH (t:Track {recording_id: row.recording_id})
MERGE (u)-[r:LIKED {event_id: row.event_id}]->(t)
SET r.action = row.action,
    r.weight = row.weight
"""

UPSERT_GENRE_PREFERENCES = """
UNWIND $rows AS row
MATCH (u:User {user_id: row.user_id})
MATCH (g:Genre {name: row.name})
MERGE (u)-[:PREFERS]->(g)
"""

UPSERT_MOOD_PREFERENCES = """
UNWIND $rows AS row
MATCH (u:User {user_id: row.user_id})
MATCH (m:Mood {name: row.name})
MERGE (u)-[:PREFERS]->(m)
"""

UPSERT_INSTRUMENT_PREFERENCES = """
UNWIND $rows AS row
MATCH (u:User {user_id: row.user_id})
MATCH (i:Instrument {name: row.name})
MERGE (u)-[:PREFERS]->(i)
"""

PREFERENCE_FIELDS = {
    "genres": (PREFLIGHT_GENRES, UPSERT_GENRE_PREFERENCES),
    "moods": (PREFLIGHT_MOODS, UPSERT_MOOD_PREFERENCES),
    "instruments": (PREFLIGHT_INSTRUMENTS, UPSERT_INSTRUMENT_PREFERENCES),
}


class MissingGraphEntitiesError(ValueError):
    """Raised when graph prerequisites are absent, before any write is attempted."""

    def __init__(self, missing: dict[str, list[str]]) -> None:
        self.missing = missing
        details = "; ".join(
            f"{kind}: {', '.join(values)}"
            for kind, values in missing.items()
            if values
        )
        super().__init__(f"Neo4j preflight failed; missing {details}")


def graph_rows_from_payload(payload: Any) -> dict[str, list[dict[str, Any]]]:
    """Validate the current users.json structure and prepare parameter rows."""
    if not isinstance(payload, dict) or not isinstance(payload.get("users"), list):
        raise ValueError("users.json must contain a 'users' array")

    rows: dict[str, list[dict[str, Any]]] = {
        "users": [],
        "likes": [],
        "genres": [],
        "moods": [],
        "instruments": [],
    }
    user_ids: set[str] = set()
    event_ids: set[str] = set()
    preference_keys: set[tuple[str, str, str]] = set()

    for index, user in enumerate(payload["users"]):
        label = f"users[{index}]"
        if not isinstance(user, dict):
            raise ValueError(f"{label} must be a JSON object")

        required_user_fields = (
            "user_id",
            "display_name",
            "profile_type",
            "profile_description",
        )
        for field in required_user_fields:
            if not isinstance(user.get(field), str) or not user[field].strip():
                raise ValueError(f"{label}.{field} must be a non-empty string")

        user_id = user["user_id"]
        if user_id in user_ids:
            raise ValueError(f"duplicate user_id: {user_id}")
        user_ids.add(user_id)
        rows["users"].append(
            {
                "user_id": user_id,
                "display_name": user["display_name"],
                "profile_type": user["profile_type"],
                "profile_description": user["profile_description"],
            }
        )

        interactions = user.get("interactions")
        if not isinstance(interactions, list):
            raise ValueError(f"{label}.interactions must be an array")
        for interaction_index, interaction in enumerate(interactions):
            interaction_label = f"{label}.interactions[{interaction_index}]"
            if not isinstance(interaction, dict):
                raise ValueError(f"{interaction_label} must be an object")
            event_id = interaction.get("event_id")
            recording_id = interaction.get("recording_id")
            action = interaction.get("action")
            weight = interaction.get("weight")
            if not isinstance(event_id, str) or not event_id.strip():
                raise ValueError(f"{interaction_label}.event_id must be a non-empty string")
            if not isinstance(recording_id, str) or not recording_id.strip():
                raise ValueError(f"{interaction_label}.recording_id must be a non-empty string")
            if action != "LIKE":
                raise ValueError(f"unsupported action at {interaction_label}: {action!r}")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                raise ValueError(f"{interaction_label}.weight must be finite")
            if not math.isfinite(float(weight)):
                raise ValueError(f"{interaction_label}.weight must be finite")
            if event_id in event_ids:
                raise ValueError(f"duplicate event_id: {event_id}")
            event_ids.add(event_id)
            rows["likes"].append(
                {
                    "user_id": user_id,
                    "event_id": event_id,
                    "recording_id": recording_id,
                    "action": action,
                    "weight": float(weight),
                }
            )

        preferences = user.get("preferences")
        if not isinstance(preferences, dict):
            raise ValueError(f"{label}.preferences must be an object")
        for field in PREFERENCE_FIELDS:
            tags = preferences.get(field)
            if not isinstance(tags, list):
                raise ValueError(f"{label}.preferences.{field} must be an array")
            for tag in tags:
                if not isinstance(tag, str) or not tag.strip():
                    raise ValueError(f"{label}.preferences.{field} has an invalid tag")
                key = (user_id, field, tag)
                if key not in preference_keys:
                    preference_keys.add(key)
                    rows[field].append({"user_id": user_id, "name": tag})

    return rows


def load_graph_rows(path: Path) -> dict[str, list[dict[str, Any]]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return graph_rows_from_payload(payload)


def _missing_values(tx: Any, query: str, parameter: str, values: list[str]) -> list[str]:
    if not values:
        return []
    records = tx.run(query, **{parameter: values})
    return sorted({record["missing"] for record in records})


def preflight_graph(tx: Any, rows: dict[str, list[dict[str, Any]]]) -> dict[str, list[str]]:
    """Return all missing Track IDs and typed preference tags without writing."""
    recording_ids = list(dict.fromkeys(row["recording_id"] for row in rows["likes"]))
    missing = {
        "recording_ids": _missing_values(
            tx, PREFLIGHT_TRACKS, "recording_ids", recording_ids
        )
    }
    for field, (query, _) in PREFERENCE_FIELDS.items():
        names = list(dict.fromkeys(row["name"] for row in rows[field]))
        missing[field] = _missing_values(tx, query, "names", names)
    return missing


def write_graph(tx: Any, rows: dict[str, list[dict[str, Any]]]) -> None:
    """Merge all user graph data atomically."""
    tx.run(UPSERT_USERS, rows=rows["users"]).consume()
    tx.run(UPSERT_LIKES, rows=rows["likes"]).consume()
    for field, (_, query) in PREFERENCE_FIELDS.items():
        tx.run(query, rows=rows[field]).consume()


def run_seed(
    session: Any,
    rows: dict[str, list[dict[str, Any]]],
    apply: bool,
) -> dict[str, int]:
    missing = session.execute_read(preflight_graph, rows)
    if any(missing.values()):
        raise MissingGraphEntitiesError(missing)
    if apply:
        session.run(CREATE_USER_CONSTRAINT).consume()
        session.execute_write(write_graph, rows)
    return {
        "users": len(rows["users"]),
        "liked": len(rows["likes"]),
        "prefers": sum(len(rows[field]) for field in PREFERENCE_FIELDS),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Seed users.json into Neo4j; defaults to preflight only."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Run preflight without writing")
    mode.add_argument("--apply", action="store_true", help="Run preflight and write data")
    parser.add_argument("--users", type=Path, default=DEFAULT_USERS_PATH)
    args = parser.parse_args(argv)

    try:
        rows = load_graph_rows(args.users)
    except (OSError, ValueError) as exc:
        print(f"Could not load users: {exc}", file=sys.stderr)
        return 1

    database = os.getenv("NEO4J_DATABASE", "neo4j")
    with get_neo4j_driver() as driver:
        driver.verify_connectivity()
        with driver.session(database=database) as session:
            try:
                counts = run_seed(session, rows, apply=args.apply)
            except MissingGraphEntitiesError as exc:
                print(str(exc), file=sys.stderr)
                return 1

    if args.apply:
        print(
            "Completed. "
            f"User={counts['users']}, LIKED={counts['liked']}, PREFERS={counts['prefers']}"
        )
    else:
        print(
            "DRY RUN passed; no data was written. "
            f"User={counts['users']}, LIKED={counts['liked']}, PREFERS={counts['prefers']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
