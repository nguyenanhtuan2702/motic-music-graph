#!/usr/bin/env python3
"""Check Jamendo stream availability and store a timestamped CSV report.

The API's `audio` field is the stream URL. `audiodownload` is a different
URL and is deliberately not used as the playback URL.
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from infrastructure.common import (
    env_bool,
    env_float,
    get_neo4j_driver,
    get_postgres_connection,
    safe_table_name,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
LOGGER = logging.getLogger("check_playable")


class JamendoClient:
    def __init__(self, client_id: str, timeout: float, audio_format: str, retries: int = 3):
        self.client_id = client_id
        self.timeout = timeout
        self.audio_format = audio_format
        self.base_url = os.getenv("JAMENDO_API_BASE", "https://api.jamendo.com/v3.0").rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Motic-Music-Graph-AI-GD4/1.1"})
        retry_policy = Retry(
            total=max(0, retries),
            connect=max(0, retries),
            read=max(0, retries),
            status=max(0, retries),
            backoff_factor=0.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset({"GET"}),
            respect_retry_after_header=True,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry_policy)
        self.session.mount("https://", adapter)

    def fetch_track(self, jamendo_id: int) -> dict[str, Any] | None:
        response = self.session.get(
            f"{self.base_url}/tracks/",
            params={
                "client_id": self.client_id,
                "format": "json",
                "id": str(jamendo_id),
                "limit": 1,
                "audioformat": self.audio_format,
            },
            timeout=self.timeout,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise RuntimeError("Jamendo API trả về JSON không đúng cấu trúc")

        headers = payload.get("headers") or {}
        if headers.get("status") == "error" or headers.get("code", 0) not in (0, "0", None):
            message = headers.get("error_message") or "Jamendo API trả về lỗi"
            raise RuntimeError(str(message))

        results = payload.get("results") or []
        for item in results:
            if not isinstance(item, dict):
                continue
            try:
                if int(item.get("id")) == jamendo_id:
                    return item
            except (TypeError, ValueError):
                continue
        return None

    def probe_stream(self, stream_url: str) -> tuple[bool, int | None, str | None]:
        """Probe a single byte; never intentionally download the complete track."""
        parsed = urlparse(stream_url)
        if parsed.scheme != "https" or not parsed.netloc:
            return False, None, "invalid_stream_url: chỉ chấp nhận URL HTTPS hợp lệ"

        response = None
        try:
            response = self.session.get(
                stream_url,
                headers={"Range": "bytes=0-0", "Accept": "audio/*,*/*;q=0.8"},
                stream=True,
                timeout=self.timeout,
                allow_redirects=True,
            )
            status = response.status_code
            final_url = urlparse(response.url)
            content_type = response.headers.get("Content-Type", "").lower()
            if final_url.scheme != "https":
                return False, status, "insecure_redirect: stream redirect không dùng HTTPS"
            first_chunk = next(response.iter_content(chunk_size=1), b"")
            is_html = "text/html" in content_type
            ok = status in (200, 206) and bool(first_chunk) and not is_html
            if ok:
                return True, status, None
            return False, status, (
                f"stream_probe_failed: HTTP {status}, "
                f"Content-Type={content_type or 'unknown'}"
            )
        except requests.RequestException as exc:
            return False, None, f"stream_request_error: {exc.__class__.__name__}: {exc}"
        finally:
            if response is not None:
                response.close()

    def close(self) -> None:
        self.session.close()


def ensure_results_table(pg_conn) -> None:
    """Create the result table if it is missing, using the configured names."""
    recordings_table = safe_table_name(os.getenv("POSTGRES_RECORDINGS_TABLE", "public.recordings"))
    result_table = safe_table_name(os.getenv("POSTGRES_PLAYABILITY_TABLE", "public.playability_checks"))
    pg_conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {result_table} (
            recording_id TEXT PRIMARY KEY REFERENCES {recordings_table}(recording_id) ON DELETE CASCADE,
            jamendo_id BIGINT,
            api_found BOOLEAN NOT NULL DEFAULT FALSE,
            is_playable BOOLEAN NOT NULL DEFAULT FALSE,
            stream_url TEXT,
            probe_status INTEGER,
            error_message TEXT,
            checked_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    pg_conn.commit()


def read_recordings(pg_conn, only_unchecked: bool, limit: int | None) -> list[dict[str, Any]]:
    recordings_table = safe_table_name(os.getenv("POSTGRES_RECORDINGS_TABLE", "public.recordings"))
    result_table = safe_table_name(os.getenv("POSTGRES_PLAYABILITY_TABLE", "public.playability_checks"))
    where = f"WHERE p.recording_id IS NULL" if only_unchecked else ""
    limit_clause = "LIMIT %s" if limit is not None else ""
    sql = f"""
        SELECT r.recording_id, r.jamendo_id, r.title
        FROM {recordings_table} AS r
        LEFT JOIN {result_table} AS p ON p.recording_id = r.recording_id
        {where}
        ORDER BY r.recording_id
        {limit_clause}
    """
    from psycopg.rows import dict_row

    with pg_conn.cursor(row_factory=dict_row) as cursor:
        if limit is None:
            cursor.execute(sql)
        else:
            cursor.execute(sql, (limit,))
        return list(cursor.fetchall())


def make_result(record: dict[str, Any], client: JamendoClient) -> dict[str, Any]:
    recording_id = str(record["recording_id"])
    result: dict[str, Any] = {
        "recording_id": recording_id,
        "jamendo_id": None,
        "title": record.get("title"),
        "api_found": False,
        "is_playable": False,
        "stream_url": None,
        "probe_status": None,
        "error_message": None,
        "audiodownload_allowed": None,
    }

    raw_id = record.get("jamendo_id")
    if raw_id is None:
        result["error_message"] = "missing_jamendo_id: cần map ID track của MTG-Jamendo"
        return result

    try:
        jamendo_id = int(raw_id)
        if jamendo_id <= 0:
            raise ValueError("jamendo_id phải là số nguyên dương")
        result["jamendo_id"] = jamendo_id

        track = client.fetch_track(jamendo_id)
        if track is None:
            result["error_message"] = "track_not_found: Jamendo API không trả về ID này"
            return result

        result["api_found"] = True
        result["audiodownload_allowed"] = track.get("audiodownload_allowed")
        stream_url = track.get("audio")
        if not stream_url:
            result["error_message"] = "empty_audio_url: API không trả về trường audio"
            return result

        result["stream_url"] = str(stream_url)
        playable, status, error = client.probe_stream(result["stream_url"])
        result["is_playable"] = playable
        result["probe_status"] = status
        result["error_message"] = error
        return result
    except (requests.RequestException, ValueError, RuntimeError) as exc:
        result["error_message"] = f"api_error: {exc.__class__.__name__}: {exc}"
        return result


def upsert_result(pg_conn, item: dict[str, Any]) -> None:
    result_table = safe_table_name(os.getenv("POSTGRES_PLAYABILITY_TABLE", "public.playability_checks"))
    pg_conn.execute(
        f"""
        INSERT INTO {result_table}
            (recording_id, jamendo_id, api_found, is_playable, stream_url,
             probe_status, error_message, checked_at)
        VALUES (%s, %s, %s, %s, %s, %s, %s, NOW())
        ON CONFLICT (recording_id) DO UPDATE SET
            jamendo_id = EXCLUDED.jamendo_id,
            api_found = EXCLUDED.api_found,
            is_playable = EXCLUDED.is_playable,
            stream_url = EXCLUDED.stream_url,
            probe_status = EXCLUDED.probe_status,
            error_message = EXCLUDED.error_message,
            checked_at = NOW()
        """,
        (
            item["recording_id"], item["jamendo_id"], item["api_found"],
            item["is_playable"], item["stream_url"], item["probe_status"],
            item["error_message"],
        ),
    )
    pg_conn.commit()


def write_to_neo4j(results: list[dict[str, Any]]) -> None:
    if not results:
        return
    query = """
    UNWIND $rows AS row
    MATCH (t:Track {recording_id: row.recording_id})
    SET t.is_playable = row.is_playable,
        t.stream_url = row.stream_url,
        t.playability_checked_at = datetime(),
        t.playability_error = row.error_message
    """
    with get_neo4j_driver() as driver:
        driver.verify_connectivity()
        driver.execute_query(
            query,
            rows=[{
                "recording_id": item["recording_id"],
                "is_playable": item["is_playable"],
                "stream_url": item["stream_url"],
                "error_message": item["error_message"],
            } for item in results],
            database_=os.getenv("NEO4J_DATABASE", "neo4j"),
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm tra link stream Jamendo của recordings")
    parser.add_argument("--limit", type=int, default=int(os.getenv("PLAYABLE_CHECK_LIMIT", "0")),
                        help="Chỉ kiểm tra N bài; 0 = tất cả")
    parser.add_argument("--only-unchecked", action="store_true",
                        default=env_bool("PLAYABLE_ONLY_UNCHECKED", False),
                        help="Bỏ qua bài đã có kết quả trong bảng playability_checks")
    parser.add_argument("--no-neo4j-update", action="store_true",
                        help="Không cập nhật trạng thái playable vào Neo4j")
    parser.add_argument("--delay", type=float, default=None,
                        help="Giây nghỉ giữa các bài; mặc định lấy JAMENDO_REQUEST_DELAY_SECONDS")
    args = parser.parse_args()

    if args.limit < 0:
        parser.error("--limit không được âm")
    if args.delay is not None and args.delay < 0:
        parser.error("--delay không được âm")

    client_id = os.getenv("JAMENDO_CLIENT_ID", "").strip()
    if not client_id or client_id == "PUT_YOUR_CLIENT_ID_HERE":
        LOGGER.error("Thiếu JAMENDO_CLIENT_ID. Điền client_id vào file .env trước khi chạy.")
        return 2

    delay = args.delay if args.delay is not None else env_float("JAMENDO_REQUEST_DELAY_SECONDS", 0.5)
    timeout = env_float("JAMENDO_TIMEOUT_SECONDS", 20, minimum=1)
    retries = int(os.getenv("JAMENDO_RETRIES", "3"))
    if retries < 0:
        parser.error("JAMENDO_RETRIES không được âm")

    client = JamendoClient(client_id, timeout, os.getenv("JAMENDO_AUDIO_FORMAT", "mp32"), retries)
    limit = args.limit or None
    output_dir = Path("output")
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = output_dir / f"playability_results_{timestamp}.csv"
    results: list[dict[str, Any]] = []

    try:
        with get_postgres_connection() as pg_conn:
            ensure_results_table(pg_conn)
            recordings = read_recordings(pg_conn, args.only_unchecked, limit)
            total = len(recordings)
            LOGGER.info("Bắt đầu kiểm tra %s recordings", total)

            for index, record in enumerate(recordings, start=1):
                item = make_result(record, client)
                upsert_result(pg_conn, item)
                results.append(item)
                status = "PLAYABLE" if item["is_playable"] else "NOT PLAYABLE"
                LOGGER.info(
                    "[%s/%s] recording_id=%s | jamendo_id=%s | %s | %s",
                    index, total, item["recording_id"], item["jamendo_id"], status,
                    item["error_message"] or "OK",
                )
                if delay and item["jamendo_id"] is not None:
                    time.sleep(delay)

        fieldnames = [
            "recording_id", "jamendo_id", "title", "api_found", "is_playable",
            "stream_url", "probe_status", "error_message", "audiodownload_allowed",
        ]
        with csv_path.open("w", newline="", encoding="utf-8-sig") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(results)

        found = sum(1 for item in results if item["api_found"])
        playable = sum(1 for item in results if item["is_playable"])
        LOGGER.info("TỔNG KẾT: API tìm thấy %s/%s; stream truy cập được %s/%s", found, len(results), playable, len(results))
        LOGGER.info("CSV: %s", csv_path.resolve())

        if not args.no_neo4j_update and env_bool("SYNC_PLAYABILITY_TO_NEO4J", True):
            try:
                write_to_neo4j(results)
                LOGGER.info("Đã cập nhật is_playable và stream_url vào Neo4j.")
            except Exception as exc:
                LOGGER.warning("Không cập nhật được Neo4j; dữ liệu PostgreSQL/CSV vẫn đã lưu: %s", exc)
    except Exception as exc:
        LOGGER.exception("Kiểm tra khả năng phát thất bại: %s", exc)
        return 1
    finally:
        client.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
