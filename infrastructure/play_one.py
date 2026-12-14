#!/usr/bin/env python3
"""Play one Jamendo track that check_playable.py marked as playable.

Evidence for GD4 step 2 ("phát thử thành công 1 bài"): picks a playable
recording from PostgreSQL, re-probes the stream URL, opens it in the default
browser/player and writes a small JSON record to output/play_test.json.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any

from infrastructure.check_playable import JamendoClient
from infrastructure.common import env_float, get_postgres_connection, safe_table_name

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
LOGGER = logging.getLogger("play_one")


def build_query(recording_id: str | None, random_pick: bool) -> tuple[str, tuple[Any, ...]]:
    recordings_table = safe_table_name(os.getenv("POSTGRES_RECORDINGS_TABLE", "public.recordings"))
    result_table = safe_table_name(os.getenv("POSTGRES_PLAYABILITY_TABLE", "public.playability_checks"))
    sql = f"""
        SELECT r.recording_id, r.jamendo_id, r.title, r.artist_name, r.album_name,
               p.stream_url, p.checked_at
        FROM {recordings_table} AS r
        JOIN {result_table} AS p ON p.recording_id = r.recording_id
        WHERE p.is_playable AND p.stream_url IS NOT NULL
    """
    params: tuple[Any, ...] = ()
    if recording_id:
        sql += " AND r.recording_id = %s"
        params = (recording_id,)
    sql += " ORDER BY random()" if random_pick else " ORDER BY r.recording_id"
    sql += " LIMIT 1"
    return sql, params


def main() -> int:
    parser = argparse.ArgumentParser(description="Phát thử 1 bài đã được đánh dấu is_playable")
    parser.add_argument("--recording-id", help="Chọn bài cụ thể, ví dụ mtg:1376256")
    parser.add_argument("--random", action="store_true", help="Chọn ngẫu nhiên 1 bài phát được")
    parser.add_argument("--no-open", action="store_true",
                        help="Chỉ kiểm tra lại stream, không mở trình duyệt/trình phát")
    parser.add_argument("--report", default="output/play_test.json")
    args = parser.parse_args()

    sql, params = build_query(args.recording_id, args.random)
    try:
        from psycopg.rows import dict_row

        with get_postgres_connection() as conn:
            with conn.cursor(row_factory=dict_row) as cursor:
                cursor.execute(sql, params)
                track = cursor.fetchone()
    except Exception as exc:
        LOGGER.error("Không đọc được PostgreSQL: %s", exc)
        return 1

    if track is None:
        LOGGER.error(
            "Không có bài nào is_playable=true%s. Chạy `python -m infrastructure.check_playable` trước.",
            f" với recording_id={args.recording_id}" if args.recording_id else "",
        )
        return 2

    # The stream URL already carries the client_id, so no API call is needed here.
    client = JamendoClient(
        client_id="",
        timeout=env_float("JAMENDO_TIMEOUT_SECONDS", 20, minimum=1),
        audio_format=os.getenv("JAMENDO_AUDIO_FORMAT", "mp32"),
        retries=int(os.getenv("JAMENDO_RETRIES", "3")),
    )
    try:
        playable, status, error = client.probe_stream(track["stream_url"])
    finally:
        client.close()

    LOGGER.info("Bài: %s — %s (album: %s)", track["title"], track["artist_name"] or "?",
                track["album_name"] or "-")
    LOGGER.info("recording_id=%s | jamendo_id=%s | HTTP %s", track["recording_id"],
                track["jamendo_id"], status)

    report = {
        "played_at": datetime.now().astimezone().isoformat(),
        "recording_id": track["recording_id"],
        "jamendo_id": track["jamendo_id"],
        "title": track["title"],
        "artist_name": track["artist_name"],
        "probe_ok": playable,
        "probe_status": status,
        "probe_error": error,
        "opened_in_player": False,
    }

    if not playable:
        LOGGER.error("Stream không còn phát được: %s", error)
    elif args.no_open:
        LOGGER.info("Stream OK (không mở trình phát vì có --no-open).")
    else:
        report["opened_in_player"] = bool(webbrowser.open(track["stream_url"]))
        LOGGER.info("Đã mở stream trong trình duyệt/trình phát mặc định. Nghe thử và chụp màn hình làm bằng chứng.")

    output = Path(args.report)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    LOGGER.info("Report: %s", output.resolve())
    return 0 if playable else 1


if __name__ == "__main__":
    raise SystemExit(main())
