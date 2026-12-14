#!/usr/bin/env python3
"""Synchronize the shared PostgreSQL recordings table into Neo4j.

Managed graph relationship types are replaced for each synchronized Track;
relationships owned by other GD4 modules are preserved.
"""
from __future__ import annotations

import argparse
import logging
import os
from typing import Any, Iterable

from infrastructure.common import (
    get_neo4j_driver,
    get_postgres_connection,
    normalized_tags,
    safe_table_name,
    stable_entity_key,
    vector_to_float_list,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
LOGGER = logging.getLogger("sync_to_neo4j")

MANAGED_RELATIONSHIPS = [
    "PERFORMED_BY",
    "IN_ALBUM",
    "HAS_GENRE",
    "HAS_MOOD",
    "FEATURES_INSTRUMENT",
]

CONSTRAINTS = [
    "CREATE CONSTRAINT track_recording_id IF NOT EXISTS FOR (n:Track) REQUIRE n.recording_id IS UNIQUE",
    "CREATE CONSTRAINT artist_key IF NOT EXISTS FOR (n:Artist) REQUIRE n.artist_key IS UNIQUE",
    "CREATE CONSTRAINT album_key IF NOT EXISTS FOR (n:Album) REQUIRE n.album_key IS UNIQUE",
    "CREATE CONSTRAINT genre_name IF NOT EXISTS FOR (n:Genre) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT mood_name IF NOT EXISTS FOR (n:Mood) REQUIRE n.name IS UNIQUE",
    "CREATE CONSTRAINT instrument_name IF NOT EXISTS FOR (n:Instrument) REQUIRE n.name IS UNIQUE",
]

UPSERT_TRACKS = """
UNWIND $rows AS row
MERGE (t:Track {recording_id: row.recording_id})
SET t.jamendo_id = row.jamendo_id,
    t.title = row.title,
    t.album_name = row.album_name,
    t.feature_vector = row.feature_vector,
    t.source_path = row.source_path,
    t.updated_at = datetime()
"""

CLEAR_MANAGED_RELATIONSHIPS = """
UNWIND $rows AS row
MATCH (t:Track {recording_id: row.recording_id})
OPTIONAL MATCH (t)-[rel]->()
WHERE type(rel) IN $managed_relationships
WITH collect(rel) AS old_relationships
FOREACH (old_rel IN old_relationships | DELETE old_rel)
"""

UPSERT_ARTISTS = """
UNWIND $rows AS row
WITH row WHERE row.artist_key IS NOT NULL
MATCH (t:Track {recording_id: row.recording_id})
MERGE (a:Artist {artist_key: row.artist_key})
SET a.name = coalesce(row.artist_name, a.name)
MERGE (t)-[:PERFORMED_BY]->(a)
"""

UPSERT_ALBUMS = """
UNWIND $rows AS row
WITH row WHERE row.album_key IS NOT NULL
MATCH (t:Track {recording_id: row.recording_id})
MERGE (a:Album {album_key: row.album_key})
SET a.name = coalesce(row.album_name, a.name)
MERGE (t)-[:IN_ALBUM]->(a)
"""

UPSERT_GENRES = """
UNWIND $rows AS row
MATCH (t:Track {recording_id: row.recording_id})
UNWIND row.genres AS tag_name
MERGE (g:Genre {name: tag_name})
MERGE (t)-[:HAS_GENRE]->(g)
"""

UPSERT_MOODS = """
UNWIND $rows AS row
MATCH (t:Track {recording_id: row.recording_id})
UNWIND row.moods AS tag_name
MERGE (m:Mood {name: tag_name})
MERGE (t)-[:HAS_MOOD]->(m)
"""

UPSERT_INSTRUMENTS = """
UNWIND $rows AS row
MATCH (t:Track {recording_id: row.recording_id})
UNWIND row.instruments AS tag_name
MERGE (i:Instrument {name: tag_name})
MERGE (t)-[:FEATURES_INSTRUMENT]->(i)
"""

COUNTS_QUERY = """
CALL { MATCH (n:Track) RETURN count(n) AS tracks }
CALL { MATCH (n:Artist) RETURN count(n) AS artists }
CALL { MATCH (n:Album) RETURN count(n) AS albums }
CALL { MATCH (n:Genre) RETURN count(n) AS genres }
CALL { MATCH (n:Mood) RETURN count(n) AS moods }
CALL { MATCH (n:Instrument) RETURN count(n) AS instruments }
RETURN tracks, artists, albums, genres, moods, instruments
"""


def to_graph_row(record: dict[str, Any]) -> dict[str, Any]:
    recording_id = str(record.get("recording_id") or "").strip()
    if not recording_id:
        raise ValueError("recording_id đang rỗng")

    title = str(record.get("title") or "").strip()
    if not title:
        raise ValueError(f"Bản ghi {recording_id} thiếu title")

    jamendo_id = record.get("jamendo_id")
    if jamendo_id is not None:
        jamendo_id = int(jamendo_id)
        if jamendo_id <= 0:
            raise ValueError(f"Bản ghi {recording_id}: jamendo_id phải là số nguyên dương")

    artist_name = str(record["artist_name"]).strip() if record.get("artist_name") else None
    album_name = str(record["album_name"]).strip() if record.get("album_name") else None

    return {
        "recording_id": recording_id,
        "jamendo_id": jamendo_id,
        "title": title,
        "artist_key": stable_entity_key(record.get("artist_id"), artist_name),
        "artist_name": artist_name,
        "album_key": stable_entity_key(record.get("album_id"), album_name),
        "album_name": album_name,
        "genres": normalized_tags(record.get("genres")),
        "moods": normalized_tags(record.get("moods")),
        "instruments": normalized_tags(record.get("instruments")),
        "feature_vector": vector_to_float_list(record.get("feature_vector")),
        "source_path": str(record["source_path"]) if record.get("source_path") else None,
    }


def write_batch(tx, rows: list[dict[str, Any]]) -> int:
    params = {"rows": rows}
    tx.run(UPSERT_TRACKS, **params).consume()
    tx.run(
        CLEAR_MANAGED_RELATIONSHIPS,
        rows=rows,
        managed_relationships=MANAGED_RELATIONSHIPS,
    ).consume()
    for query in (UPSERT_ARTISTS, UPSERT_ALBUMS, UPSERT_GENRES, UPSERT_MOODS, UPSERT_INSTRUMENTS):
        tx.run(query, **params).consume()
    return len(rows)


def iter_batches(cursor, batch_size: int, limit: int | None) -> Iterable[list[dict[str, Any]]]:
    total = 0
    while True:
        request_size = batch_size if limit is None else min(batch_size, limit - total)
        if request_size <= 0:
            break
        batch = cursor.fetchmany(request_size)
        if not batch:
            break
        yield batch
        total += len(batch)


def main() -> int:
    parser = argparse.ArgumentParser(description="Đồng bộ recordings từ PostgreSQL sang Neo4j")
    parser.add_argument("--batch-size", type=int, default=int(os.getenv("SYNC_BATCH_SIZE", "250")))
    parser.add_argument("--limit", type=int, default=0, help="Chỉ đồng bộ N dòng; 0 = tất cả")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Đọc và kiểm tra dữ liệu PostgreSQL, không ghi sang Neo4j",
    )
    args = parser.parse_args()

    if args.batch_size < 1:
        parser.error("--batch-size phải >= 1")
    if args.limit < 0:
        parser.error("--limit không được âm")

    table = safe_table_name(os.getenv("POSTGRES_RECORDINGS_TABLE", "public.recordings"))
    limit = args.limit or None
    sql = f"""
        SELECT recording_id, jamendo_id, title, artist_id, artist_name,
               album_id, album_name, genres, moods, instruments,
               feature_vector, source_path
        FROM {table}
        ORDER BY recording_id
    """
    if limit is not None:
        sql += " LIMIT %s"

    imported = 0
    try:
        from psycopg.rows import dict_row

        with get_postgres_connection() as pg_conn:
            with pg_conn.cursor(row_factory=dict_row) as cursor:
                if limit is None:
                    cursor.execute(sql)
                else:
                    cursor.execute(sql, (limit,))

                if args.dry_run:
                    for raw_batch in iter_batches(cursor, args.batch_size, limit):
                        # Validation only; no graph connection is opened.
                        for row in raw_batch:
                            to_graph_row(row)
                        imported += len(raw_batch)
                        LOGGER.info("Đã kiểm tra %s recordings", imported)
                    LOGGER.info("DRY RUN đạt. Số recording hợp lệ: %s", imported)
                    return 0

                with get_neo4j_driver() as driver:
                    driver.verify_connectivity()
                    database = os.getenv("NEO4J_DATABASE", "neo4j")
                    with driver.session(database=database) as neo_session:
                        for statement in CONSTRAINTS:
                            neo_session.run(statement).consume()

                        for raw_batch in iter_batches(cursor, args.batch_size, limit):
                            graph_rows = [to_graph_row(row) for row in raw_batch]
                            imported += neo_session.execute_write(write_batch, graph_rows)
                            LOGGER.info("Đã đồng bộ %s recordings", imported)

                        counts = neo_session.run(COUNTS_QUERY).single()
                        LOGGER.info(
                            "Tổng node Neo4j: Track=%s, Artist=%s, Album=%s, Genre=%s, Mood=%s, Instrument=%s",
                            counts["tracks"], counts["artists"], counts["albums"],
                            counts["genres"], counts["moods"], counts["instruments"],
                        )
    except Exception as exc:
        LOGGER.exception("Đồng bộ thất bại: %s", exc)
        return 1

    LOGGER.info("Hoàn tất. Số recording đọc và đồng bộ: %s", imported)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
