#!/usr/bin/env python3
"""Validate Vân's PostgreSQL handoff against the shared GD4 data contract."""
from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import datetime
from pathlib import Path

from infrastructure.common import get_postgres_connection, safe_table_name, split_table_name

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(levelname)s | %(message)s")
LOGGER = logging.getLogger("validate_recordings")

REQUIRED_COLUMNS = {
    "recording_id", "jamendo_id", "title", "artist_id", "artist_name",
    "album_id", "album_name", "genres", "moods", "instruments",
    "feature_vector", "source_path",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm tra dữ liệu Vân đã nạp vào PostgreSQL")
    parser.add_argument("--report", default="output/data_validation.json", help="Đường dẫn JSON báo cáo")
    parser.add_argument("--fail-on-missing-jamendo-id", action="store_true",
                        help="Trả exit code 1 nếu còn recording chưa có jamendo_id")
    args = parser.parse_args()

    raw_table = os.getenv("POSTGRES_RECORDINGS_TABLE", "public.recordings")
    table = safe_table_name(raw_table)
    schema, table_name = split_table_name(raw_table)

    try:
        with get_postgres_connection() as conn:
            columns = conn.execute(
                """SELECT column_name FROM information_schema.columns
                   WHERE table_schema = %s AND table_name = %s""",
                (schema, table_name),
            ).fetchall()
            existing_columns = {row[0] for row in columns}
            missing_columns = sorted(REQUIRED_COLUMNS - existing_columns)
            if missing_columns:
                report = {
                    "table": raw_table,
                    "checked_at": datetime.now().astimezone().isoformat(),
                    "status": "SCHEMA_MISMATCH",
                    "missing_columns": missing_columns,
                }
                write_report(args.report, report)
                LOGGER.error("Thiếu cột: %s", ", ".join(missing_columns))
                return 2

            stats = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS total_recordings,
                    COUNT(*) FILTER (WHERE jamendo_id IS NULL) AS missing_jamendo_id,
                    COUNT(*) FILTER (WHERE title IS NULL OR btrim(title) = '') AS missing_title,
                    COUNT(*) FILTER (WHERE artist_id IS NULL AND (artist_name IS NULL OR btrim(artist_name) = '')) AS missing_artist,
                    COUNT(*) FILTER (WHERE album_id IS NULL AND (album_name IS NULL OR btrim(album_name) = '')) AS missing_album,
                    COUNT(*) FILTER (WHERE feature_vector IS NULL OR cardinality(feature_vector) = 0) AS missing_feature_vector,
                    COUNT(*) FILTER (WHERE cardinality(COALESCE(genres, ARRAY[]::TEXT[])) = 0) AS no_genre_tags,
                    COUNT(*) FILTER (WHERE cardinality(COALESCE(moods, ARRAY[]::TEXT[])) = 0) AS no_mood_tags,
                    COUNT(*) FILTER (WHERE cardinality(COALESCE(instruments, ARRAY[]::TEXT[])) = 0) AS no_instrument_tags,
                    COUNT(DISTINCT jamendo_id) FILTER (WHERE jamendo_id IS NOT NULL) AS distinct_jamendo_ids
                FROM {table}
                """
            ).fetchone()

            values = [int(value) for value in stats]
            keys = [
                "total_recordings", "missing_jamendo_id", "missing_title", "missing_artist",
                "missing_album", "missing_feature_vector", "no_genre_tags", "no_mood_tags",
                "no_instrument_tags", "distinct_jamendo_ids",
            ]
            metrics = dict(zip(keys, values))
            total = metrics["total_recordings"]
            metrics["jamendo_id_coverage_pct"] = round(
                100 * (total - metrics["missing_jamendo_id"]) / total, 2
            ) if total else 0.0
            metrics["feature_vector_coverage_pct"] = round(
                100 * (total - metrics["missing_feature_vector"]) / total, 2
            ) if total else 0.0

            dimension_rows = conn.execute(
                f"""SELECT cardinality(feature_vector) AS dimensions, COUNT(*)
                    FROM {table}
                    WHERE feature_vector IS NOT NULL
                    GROUP BY cardinality(feature_vector)
                    ORDER BY dimensions"""
            ).fetchall()
            metrics["feature_vector_dimensions"] = {
                str(row[0]): int(row[1]) for row in dimension_rows
            }

        report = {
            "table": raw_table,
            "checked_at": datetime.now().astimezone().isoformat(),
            "status": "PASS" if total > 0 else "EMPTY_TABLE",
            **metrics,
            "notes": [
                "Feature vector có thể chưa được nạp ở giai đoạn kiểm tra metadata; xác nhận với Vân.",
                "Các trường tag rỗng là cảnh báo dữ liệu, không tự động làm hỏng đồng bộ Neo4j.",
            ],
        }
        write_report(args.report, report)
        LOGGER.info("Bảng: %s", raw_table)
        LOGGER.info("Tổng recordings: %s", total)
        LOGGER.info("Thiếu jamendo_id: %s", metrics["missing_jamendo_id"])
        LOGGER.info("Thiếu feature_vector: %s", metrics["missing_feature_vector"])
        LOGGER.info("Kích thước vector: %s", metrics["feature_vector_dimensions"])
        LOGGER.info("Report: %s", Path(args.report).resolve())
        if total == 0:
            return 1
        if args.fail_on_missing_jamendo_id and metrics["missing_jamendo_id"]:
            return 1
        return 0
    except Exception as exc:
        LOGGER.exception("Không thể validate dữ liệu: %s", exc)
        return 1


def write_report(path: str, report: dict) -> None:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
