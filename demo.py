"""Recommend music for one GD4 user and open a playable recommendation."""

from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path

from evaluation.seed_users_to_neo4j import DEFAULT_USERS_PATH
from infrastructure.check_playable import JamendoClient
from infrastructure.common import env_float, get_neo4j_driver, get_postgres_connection
from recommender.hybrid import DEFAULT_ALPHA, print_rankings, read_profiles, recommend

STREAM_QUERY = """
MATCH (t:Track)
WHERE t.recording_id IN $recording_ids AND t.is_playable = true AND t.stream_url IS NOT NULL
RETURN t.recording_id AS recording_id, t.stream_url AS url
"""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gợi ý nhạc và phát một bài trong Top-10 Hybrid")
    parser.add_argument("--user", default="user_001")
    parser.add_argument("--users", type=Path, default=DEFAULT_USERS_PATH)
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    parser.add_argument("--no-open", action="store_true", help="Kiểm tra stream mà không mở trình phát")
    args = parser.parse_args(argv)
    if not 0 <= args.alpha <= 1:
        parser.error("--alpha phải nằm trong [0, 1]")

    profile, = read_profiles(args.users, [args.user])
    with get_postgres_connection() as connection, get_neo4j_driver() as driver:
        with driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
            rankings = recommend(session, connection, profile, alpha=args.alpha)
            tracks = rankings["HYBRID"]
            stream_urls = {
                row["recording_id"]: row["url"]
                for row in session.run(STREAM_QUERY, recording_ids=[rid for rid, _ in tracks])
            }
    print_rankings(args.user, rankings)

    client = JamendoClient(
        client_id="",
        timeout=env_float("JAMENDO_TIMEOUT_SECONDS", 20, minimum=1),
        audio_format=os.getenv("JAMENDO_AUDIO_FORMAT", "mp32"),
        retries=int(os.getenv("JAMENDO_RETRIES", "3")),
    )
    try:
        for recording_id, info in tracks:
            stream_url = stream_urls.get(recording_id)
            if not stream_url:
                continue
            playable, status, _ = client.probe_stream(stream_url)
            if not playable:
                print(f"{recording_id}: kiểm tra stream thất bại (HTTP {status})", file=sys.stderr)
                continue
            print(f"Stream OK (HTTP {status}) — {recording_id} — {info['title']}", flush=True)
            if args.no_open or webbrowser.open(stream_url):
                return 0
            print("Không mở được trình phát mặc định", file=sys.stderr)
            return 1
    finally:
        client.close()
    print("Không có stream trong Top-10 Hybrid vượt qua kiểm tra phát", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
