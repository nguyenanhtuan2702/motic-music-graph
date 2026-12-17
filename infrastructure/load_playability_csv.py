#!/usr/bin/env python3
"""Nạp kết quả playability có sẵn (CSV của check_playable) vào node Track trong Neo4j.

Dùng khi máy khác đã có 1.000 Track nhưng chưa có cờ `is_playable`, để khỏi phải gọi
lại Jamendo (~50 phút). Ghi đúng các thuộc tính mà `check_playable.py` ghi:
is_playable, stream_url, playability_error. Chỉ cập nhật Track đã tồn tại.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Any

from infrastructure.common import get_neo4j_driver

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = PROJECT_ROOT / "evidences" / "1000_bai" / "playability_results_20261216_211837.csv"

UPDATE_PLAYABILITY = """
UNWIND $rows AS row
MATCH (t:Track {recording_id: row.recording_id})
SET t.is_playable = row.is_playable,
    t.stream_url = row.stream_url,
    t.playability_error = row.error_message,
    t.playability_source = 'csv'
RETURN count(t) AS updated
"""


def parse_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y"}


def read_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for line in csv.DictReader(handle):
            recording_id = (line.get("recording_id") or "").strip()
            if not recording_id:
                raise ValueError("CSV có dòng thiếu recording_id")
            rows.append(
                {
                    "recording_id": recording_id,
                    "is_playable": parse_bool(line.get("is_playable")),
                    "stream_url": (line.get("stream_url") or "").strip() or None,
                    "error_message": (line.get("error_message") or "").strip() or None,
                }
            )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Nạp playability CSV vào Neo4j")
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--dry-run", action="store_true", help="Chỉ đọc CSV, không ghi Neo4j")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")

    try:
        rows = read_rows(args.csv)
    except (OSError, ValueError) as exc:
        print(f"Không đọc được CSV: {exc}", file=sys.stderr)
        return 1

    playable = sum(1 for row in rows if row["is_playable"])
    print(f"Đọc {len(rows)} dòng, phát được {playable}.")
    if args.dry_run:
        print("DRY RUN: không ghi Neo4j.")
        return 0

    with get_neo4j_driver() as driver:
        driver.verify_connectivity()
        records, _, _ = driver.execute_query(UPDATE_PLAYABILITY, rows=rows)
    updated = records[0]["updated"] if records else 0
    print(f"Đã cập nhật {updated} Track trong Neo4j.")
    if updated != len(rows):
        print(f"Cảnh báo: {len(rows) - updated} dòng CSV không có Track tương ứng.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
