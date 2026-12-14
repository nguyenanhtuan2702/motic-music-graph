#!/usr/bin/env python3
"""Summarize one check_playable CSV for the GD4 report."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


def truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Tổng hợp CSV kiểm tra khả năng phát nhạc")
    parser.add_argument("csv_file", help="CSV tạo bởi check_playable.py")
    parser.add_argument("--json-out", default="output/playability_summary.json")
    args = parser.parse_args()
    path = Path(args.csv_file)
    if not path.is_file():
        parser.error(f"Không tìm thấy file: {path}")

    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))

    total = len(rows)
    api_found = sum(truthy(row.get("api_found")) for row in rows)
    playable = sum(truthy(row.get("is_playable")) for row in rows)
    summary = {
        "source_csv": str(path),
        "total_recordings_checked": total,
        "found_on_jamendo_api": api_found,
        "stream_accessible": playable,
        "not_found_or_api_error": total - api_found,
        "not_playable_or_probe_failed": total - playable,
        "api_found_pct": round(api_found * 100 / total, 2) if total else 0.0,
        "playable_pct": round(playable * 100 / total, 2) if total else 0.0,
    }
    output = Path(args.json_out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print("KẾT QUẢ KIỂM TRA JAMENDO")
    print(f"Tổng bài kiểm tra: {total}")
    print(f"API tìm thấy: {api_found}/{total} ({summary['api_found_pct']}%)")
    print(f"Stream truy cập được: {playable}/{total} ({summary['playable_pct']}%)")
    print(f"JSON summary: {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
