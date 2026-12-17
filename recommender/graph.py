#!/usr/bin/env python3
"""Điểm Graph cho gợi ý nhạc (GD4): đi trên đồ thị Neo4j từ user tới các bài ứng viên.

Tín hiệu (mỗi tín hiệu là một đường đi trong đồ thị):
  artist     (User)-[:LIKED]->(Track)-[:PERFORMED_BY]->(Artist)<-[:PERFORMED_BY]-(ứng viên)
  genre      (User)-[:LIKED]->(Track)-[:HAS_GENRE]->(Genre)<-[:HAS_GENRE]-(ứng viên)
  mood       như trên với :HAS_MOOD
  instrument như trên với :FEATURES_INSTRUMENT
  PREFERS    (User)-[:PREFERS]->(Genre|Mood|Instrument)<-[...]-(ứng viên)

Cypher chỉ làm việc duyệt đồ thị và trả về "bằng chứng"; Python cộng điểm theo trọng số,
chuẩn hóa về 0-1 và dựng câu lý do. Nhờ vậy đổi trọng số không phải sửa truy vấn.

Giao diện cho Hybrid (Quy):
    scores = graph_scores(session, "user_001")
    scores[recording_id] -> {"score": 0..1, "raw": float, "reasons": [str, ...],
                             "title": str, "artist_name": str | None, "artist_key": str | None}
`scores` gồm MỌI ứng viên (phát được, chưa LIKE), kể cả bài điểm 0.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from typing import Any, Mapping

DEFAULT_WEIGHTS: dict[str, float] = {
    "artist": 3.0,
    "genre": 2.0,
    "mood": 1.5,
    "instrument": 1.0,
}
DEFAULT_PREFER_BONUS = 1.0
DEFAULT_MAX_REASONS = 2

REL_TO_SIGNAL = {
    "HAS_GENRE": "genre",
    "HAS_MOOD": "mood",
    "FEATURES_INSTRUMENT": "instrument",
}
SIGNAL_LABEL_VI = {
    "genre": "thể loại",
    "mood": "tâm trạng",
    "instrument": "nhạc cụ",
}

CANDIDATES_QUERY = """
MATCH (c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT EXISTS { MATCH (:User {user_id: $user_id})-[:LIKED]->(c) }
OPTIONAL MATCH (c)-[:PERFORMED_BY]->(a:Artist)
RETURN c.recording_id AS candidate_id, c.title AS title,
       a.name AS artist_name, a.artist_key AS artist_key
"""

LIKES_QUERY = """
MATCH (:User {user_id: $user_id})-[lk:LIKED]->(l:Track)
RETURN l.recording_id AS recording_id, l.title AS title,
       coalesce(lk.weight, 1.0) AS weight
"""

ARTIST_EVIDENCE_QUERY = """
MATCH (u:User {user_id: $user_id})-[lk:LIKED]->(l:Track)
      -[:PERFORMED_BY]->(a:Artist)<-[:PERFORMED_BY]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, a.name AS value,
       l.recording_id AS via_id, l.title AS via_title,
       coalesce(lk.weight, 1.0) AS weight
"""

TAG_VIA_LIKES_QUERY = """
MATCH (u:User {user_id: $user_id})-[lk:LIKED]->(l:Track)
      -[r:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]->(tag)
      <-[:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, type(r) AS rel, tag.name AS value,
       l.recording_id AS via_id, l.title AS via_title,
       coalesce(lk.weight, 1.0) AS weight
"""

TAG_VIA_PREFERS_QUERY = """
MATCH (u:User {user_id: $user_id})-[:PREFERS]->(tag)
      <-[r:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, type(r) AS rel, tag.name AS value
"""


def _run(session: Any, query: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(record) for record in session.run(query, **params)]


def _normalize(raw_by_id: Mapping[str, float]) -> dict[str, float]:
    """Chia cho điểm cao nhất của user này; không có điểm dương nào thì tất cả bằng 0."""
    highest = max(raw_by_id.values(), default=0.0)
    if highest <= 0:
        return {key: 0.0 for key in raw_by_id}
    return {key: value / highest for key, value in raw_by_id.items()}


def _reason(signal: str, value: str, via_title: str | None) -> str:
    if signal == "artist":
        return f"Cùng nghệ sĩ «{value}» với bài «{via_title}»"
    label = SIGNAL_LABEL_VI[signal]
    if via_title:
        return f"Cùng {label} «{value}» với bài «{via_title}»"
    return f"Hợp {label} «{value}» bạn yêu thích"


def graph_scores(
    session: Any,
    user_id: str,
    *,
    weights: Mapping[str, float] | None = None,
    prefer_bonus: float = DEFAULT_PREFER_BONUS,
    require_playable: bool = True,
    max_reasons: int = DEFAULT_MAX_REASONS,
) -> dict[str, dict[str, Any]]:
    """Tính điểm Graph cho mọi bài ứng viên của một user (xem docstring module)."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    params = {"user_id": user_id, "require_playable": require_playable}

    candidates = _run(session, CANDIDATES_QUERY, **params)
    likes = _run(session, LIKES_QUERY, user_id=user_id)
    total_weight = sum(float(row["weight"]) for row in likes)

    # evidence[candidate_id] -> danh sách (signal, value, via_title, contribution)
    evidence: dict[str, list[tuple[str, str, str | None, float]]] = defaultdict(list)
    signal_points: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))

    if total_weight > 0:
        # artist: tỷ lệ trọng số LIKE thuộc cùng nghệ sĩ với ứng viên
        by_artist: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
        for row in _run(session, ARTIST_EVIDENCE_QUERY, **params):
            by_artist[(row["candidate_id"], row["value"])].append(row)
        for (candidate_id, artist), rows in by_artist.items():
            share = min(1.0, sum(float(r["weight"]) for r in rows) / total_weight)
            via = max(rows, key=lambda r: (float(r["weight"]), r["via_title"] or ""))
            signal_points[candidate_id]["artist"] += share
            evidence[candidate_id].append(("artist", artist, via["via_title"], w["artist"] * share))

    # tag: affinity = tỷ lệ trọng số LIKE có tag đó (+ bonus nếu user PREFERS tag)
    tag_affinity: dict[tuple[str, str, str], float] = defaultdict(float)
    tag_via: dict[tuple[str, str, str], str | None] = {}
    if total_weight > 0:
        grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
        for row in _run(session, TAG_VIA_LIKES_QUERY, **params):
            grouped[(row["candidate_id"], row["rel"], row["value"])].append(row)
        for key, rows in grouped.items():
            tag_affinity[key] += sum(float(r["weight"]) for r in rows) / total_weight
            via = max(rows, key=lambda r: (float(r["weight"]), r["via_title"] or ""))
            tag_via[key] = via["via_title"]
    for row in _run(session, TAG_VIA_PREFERS_QUERY, **params):
        key = (row["candidate_id"], row["rel"], row["value"])
        tag_affinity[key] += prefer_bonus
        tag_via.setdefault(key, None)

    for (candidate_id, rel, value), affinity in tag_affinity.items():
        signal = REL_TO_SIGNAL[rel]
        signal_points[candidate_id][signal] += affinity
        evidence[candidate_id].append((signal, value, tag_via[(candidate_id, rel, value)], w[signal] * affinity))

    raw = {
        row["candidate_id"]: sum(w[signal] * points for signal, points in signal_points[row["candidate_id"]].items())
        for row in candidates
    }
    normalized = _normalize(raw)

    result: dict[str, dict[str, Any]] = {}
    for row in candidates:
        candidate_id = row["candidate_id"]
        ranked = sorted(evidence.get(candidate_id, []), key=lambda e: (-e[3], e[0], e[1]))
        reasons = [_reason(signal, value, via) for signal, value, via, _ in ranked[:max_reasons]]
        result[candidate_id] = {
            "score": normalized[candidate_id],
            "raw": raw[candidate_id],
            "reasons": reasons,
            "title": row["title"],
            "artist_name": row["artist_name"],
            "artist_key": row["artist_key"],
        }
    return result


def top_k(
    scores: Mapping[str, Mapping[str, Any]],
    k: int = 10,
    max_per_artist: int | None = 2,
) -> list[tuple[str, Mapping[str, Any]]]:
    """Top-k theo điểm Graph, tối đa `max_per_artist` bài mỗi nghệ sĩ (None = không giới hạn)."""
    ordered = sorted(scores.items(), key=lambda item: (-item[1]["score"], item[0]))
    chosen: list[tuple[str, Mapping[str, Any]]] = []
    per_artist: dict[str | None, int] = defaultdict(int)
    for recording_id, info in ordered:
        artist = info.get("artist_key")
        if max_per_artist is not None and artist is not None and per_artist[artist] >= max_per_artist:
            continue
        per_artist[artist] += 1
        chosen.append((recording_id, info))
        if len(chosen) == k:
            break
    return chosen


def main(argv: list[str] | None = None) -> int:
    from infrastructure.common import get_neo4j_driver

    parser = argparse.ArgumentParser(description="In Top-k theo điểm Graph cho user mẫu")
    parser.add_argument("--user", action="append", help="user_id; lặp lại để chọn nhiều user (mặc định: cả 5)")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--no-playable-gate", action="store_true", help="Không lọc is_playable")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")

    with get_neo4j_driver() as driver:
        driver.verify_connectivity()
        with driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
            user_ids = args.user or [r["user_id"] for r in _run(session, "MATCH (u:User) RETURN u.user_id AS user_id ORDER BY user_id")]
            if not user_ids:
                print("Neo4j chưa có User. Chạy: python -m evaluation.seed_users_to_neo4j --apply", file=sys.stderr)
                return 1
            for user_id in user_ids:
                scores = graph_scores(session, user_id, require_playable=not args.no_playable_gate)
                if not scores:
                    print(f"{user_id}: không có ứng viên (đã chạy infrastructure.load_playability_csv chưa?)", file=sys.stderr)
                    return 1
                print(f"\n=== {user_id} (graph-only, tối đa 2 bài/nghệ sĩ) ===")
                for rank, (recording_id, info) in enumerate(top_k(scores, args.k), start=1):
                    reasons = "; ".join(info["reasons"]) or "(không có đường đi)"
                    print(f"{rank:>2}. {info['score']:.3f}  {recording_id}  {info['title']} — {info['artist_name']}")
                    print(f"      {reasons}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
