#!/usr/bin/env python3
"""Điểm Graph cho gợi ý nhạc (GD4): đi trên đồ thị Neo4j từ user tới các bài ứng viên.

Tín hiệu (mỗi tín hiệu là một đường đi trong đồ thị):
  artist     (User)-[:LIKED]->(Track)-[:PERFORMED_BY]->(Artist)<-[:PERFORMED_BY]-(ứng viên)
  genre      (User)-[:LIKED]->(Track)-[:HAS_GENRE]->(Genre)<-[:HAS_GENRE]-(ứng viên)
  mood       như trên với :HAS_MOOD
  instrument như trên với :FEATURES_INSTRUMENT
  PREFERS    (User)-[:PREFERS]->(Genre|Mood|Instrument|Artist)<-[...]-(ứng viên)

Công thức theo báo cáo GĐ3 (mục VI.3.3):
    GraphScore(u, r) = Σ_p w(p),   w(p) = Π w(quan hệ trên đường đi) × λ^(độ dài p − 1),  λ = 0,5
    GraphNorm = Min–Max của GraphScore trên tập ứng viên của user (về [0, 1]).
Đường đi từ bài đã LIKE có 3 cạnh (User→Track→nút chung←ứng viên), đường PREFERS có 2 cạnh.
Mỗi đường đi qua một bài LIKE cho w = trọng_số_LIKE × trọng_số_loại_liên_kết × λ², còn mỗi
đường PREFERS cho w = trọng_số_PREFERS × trọng_số_loại_liên_kết × λ¹.
"Loại liên kết" theo bảng VI.3.3 là cả cặp cạnh qua nút chung (vd. "Cùng thể loại" = hai cạnh
HAS_GENRE qua cùng một Genre), nên trọng số loại được nhân MỘT lần cho mỗi đường đi.
Trọng số LIKE đọc từ LIKED.weight, trọng số PREFERS đọc từ PREFERS.weight (thiếu thì 1,0, đúng
bảng hành vi VI.1 và bảng VI.3.3: "Nghệ sĩ yêu thích (PREFERS) 1,0").
Lý do (VI.3.6): chọn nút chung có MỘT đường đi nặng nhất, không cộng dồn các đường qua cùng
nút; khi hòa thì ưu tiên loại liên kết có trọng số lớn hơn. Cách chọn lý do không đổi điểm.
Câu lý do nói đúng đường đi đã được chọn: nếu nút chung vừa có đường PREFERS vừa có đường qua
bài LIKE thì câu nêu cả hai, vế của đường nặng hơn đứng trước, ví dụ
"Hợp thể loại «alternative» bạn yêu thích, cùng thể loại với 3 bài bạn thích (ví dụ ...)".

Cypher chỉ làm việc duyệt đồ thị và trả về "bằng chứng"; Python cộng điểm theo trọng số,
chuẩn hóa và dựng câu lý do. Nhờ vậy đổi trọng số không phải sửa truy vấn.

Giao diện cho Hybrid (Quy):
    scores = graph_scores(session, "user_001")
    scores[recording_id] -> {"score": 0..1, "raw": float, "has_graph_path": bool,
                             "reasons": [str, ...],
                             "title": str, "artist_name": str | None, "artist_key": str | None}
`scores` gồm MỌI ứng viên (phát được, chưa LIKE), kể cả bài điểm 0.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from typing import Any, Mapping

# Trọng số theo loại liên kết, lấy từ bảng ở mục VI.3.3 của báo cáo GĐ3.
DEFAULT_WEIGHTS: dict[str, float] = {
    "artist": 1.0,
    "genre": 0.6,
    "mood": 0.5,
    "instrument": 0.3,
}
DEFAULT_DECAY = 0.5          # λ trong báo cáo GĐ3
DEFAULT_PREFER_WEIGHT = 1.0  # hệ số nhân thêm cho mọi cạnh PREFERS (báo cáo: 1,0)
DEFAULT_MAX_REASONS = 2
# Làm tròn điểm thô để các bài cùng bộ đường đi có điểm bằng nhau thật sự: cộng số thực theo
# thứ tự khác nhau cho 2.4750000000000005 và 2.475, làm bài cùng điểm bị xếp theo sai số.
RAW_DECIMALS = 9
LIKE_PATH_EDGES = 3         # User -LIKED-> Track -> nút chung <- ứng viên
PREFER_PATH_EDGES = 2        # User -PREFERS-> nút chung <- ứng viên

REL_TO_SIGNAL = {
    "HAS_GENRE": "genre",
    "HAS_MOOD": "mood",
    "FEATURES_INSTRUMENT": "instrument",
    "PERFORMED_BY": "artist",
}
SIGNAL_LABEL_VI = {
    "artist": "nghệ sĩ",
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
      <-[r2:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]-(c:Track)
WHERE type(r2) = type(r)
  AND (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, type(r) AS rel, tag.name AS value,
       l.recording_id AS via_id, l.title AS via_title,
       coalesce(lk.weight, 1.0) AS weight
"""

# PREFERS tới Genre/Mood/Instrument (bước onboarding) hoặc tới Artist (nghệ sĩ yêu thích, VI.3.3).
TAG_VIA_PREFERS_QUERY = """
MATCH (u:User {user_id: $user_id})-[p:PREFERS]->(tag)
      <-[r:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT|PERFORMED_BY]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, type(r) AS rel, tag.name AS value,
       coalesce(p.weight, 1.0) AS weight
"""


def _run(session: Any, query: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(record) for record in session.run(query, **params)]


def _normalize(raw_by_id: Mapping[str, float]) -> dict[str, float]:
    """Min–Max trên tập ứng viên của user này; mọi điểm bằng nhau thì tất cả bằng 0."""
    if not raw_by_id:
        return {}
    lowest, highest = min(raw_by_id.values()), max(raw_by_id.values())
    if highest == lowest:
        return {key: 0.0 for key in raw_by_id}
    return {key: (value - lowest) / (highest - lowest) for key, value in raw_by_id.items()}


def _liked_phrase(via_titles: list[str]) -> str:
    """Nêu các bài LIKE dẫn tới ứng viên: đủ tên nếu ≤ 2 bài, còn lại nêu số bài và 2 ví dụ."""
    quoted = [f"«{title}»" for title in via_titles]
    if len(quoted) == 1:
        return f"bài {quoted[0]}"
    if len(quoted) == 2:
        return f"bài {quoted[0]} và {quoted[1]}"
    return f"{len(quoted)} bài bạn thích (ví dụ {quoted[0]}, {quoted[1]})"


def _reason(
    signal: str,
    value: str,
    via_titles: list[str],
    like_path: float = 0.0,
    prefer_path: float = 0.0,
) -> str:
    """Mẫu câu theo bảng VI.3.3 của báo cáo GĐ3, nói đúng loại đường đi tới nút chung.

    like_path / prefer_path: w(p) của đường nặng nhất qua bài LIKE / qua PREFERS (0 = không có).
    Có cả hai thì nêu cả hai, vế của đường nặng hơn đứng trước (hòa thì PREFERS trước, vì
    đường PREFERS ngắn hơn).
    """
    label = SIGNAL_LABEL_VI[signal]
    if signal == "artist":
        prefer_full = f"Của nghệ sĩ «{value}» bạn yêu thích"
    else:
        prefer_full = f"Hợp {label} «{value}» bạn yêu thích"
    if not via_titles:
        return prefer_full

    liked = _liked_phrase(via_titles)
    if signal == "instrument":
        like_full = f"Cũng có tiếng «{value}» như {liked}"
        like_tail = f"cũng có trong {liked}"
    else:
        like_full = f"Cùng {label} «{value}» với {liked}"
        like_tail = f"cùng {label} với {liked}"
    if prefer_path <= 0:
        return like_full
    if prefer_path >= like_path:
        return f"{prefer_full}, {like_tail}"
    return f"{like_full}, cũng là {label} bạn yêu thích"


def graph_scores(
    session: Any,
    user_id: str,
    *,
    weights: Mapping[str, float] | None = None,
    decay: float = DEFAULT_DECAY,
    prefer_weight: float = DEFAULT_PREFER_WEIGHT,
    require_playable: bool = True,
    max_reasons: int = DEFAULT_MAX_REASONS,
) -> dict[str, dict[str, Any]]:
    """Tính điểm Graph cho mọi bài ứng viên của một user (xem docstring module)."""
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    like_decay = decay ** (LIKE_PATH_EDGES - 1)
    prefer_decay = decay ** (PREFER_PATH_EDGES - 1)
    params = {"user_id": user_id, "require_playable": require_playable}

    candidates = _run(session, CANDIDATES_QUERY, **params)
    likes = _run(session, LIKES_QUERY, user_id=user_id)

    # contributions[(candidate_id, signal, value)] = tổng w(p) của mọi đường đi tới ứng viên
    # qua nút chung đó; via[...] = mọi bài LIKE trên các đường đó, trọng số LIKE lớn trước rồi
    # theo tên (không phân biệt hoa thường), để câu lý do nêu đủ số bài chứ không chỉ một bài.
    contributions: dict[tuple[str, str, str], float] = defaultdict(float)
    # best_like / best_prefer[...] = w(p) của MỘT đường đi nặng nhất qua nút chung đó, đi qua bài
    # LIKE / qua PREFERS. Dùng để chọn lý do (báo cáo GĐ3 VI.3.6: "chọn đường đi đóng góp điểm
    # lớn nhất") và để câu lý do nói đúng loại đường đi; không dùng để tính điểm.
    best_like: dict[tuple[str, str, str], float] = defaultdict(float)
    best_prefer: dict[tuple[str, str, str], float] = defaultdict(float)
    via: dict[tuple[str, str, str], list[str]] = {}

    def add_like_paths(rows: list[dict[str, Any]], key_of, signal_of) -> None:
        grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
        for row in rows:
            grouped[key_of(row)].append(row)
        for key, group in grouped.items():
            like_weight = sum(float(r["weight"]) for r in group)
            contributions[key] += w[signal_of(key)] * like_weight * like_decay
            heaviest = max(float(r["weight"]) for r in group)
            best_like[key] = max(best_like[key], w[signal_of(key)] * heaviest * like_decay)
            weight_by_title: dict[str, float] = {}
            for r in group:
                title = r["via_title"] or r["via_id"]
                weight_by_title[title] = max(weight_by_title.get(title, 0.0), float(r["weight"]))
            via[key] = sorted(weight_by_title, key=lambda t: (-weight_by_title[t], t.casefold(), t))

    if likes:
        # artist: User -LIKED-> Track -PERFORMED_BY-> Artist <-PERFORMED_BY- ứng viên
        add_like_paths(
            _run(session, ARTIST_EVIDENCE_QUERY, **params),
            key_of=lambda r: (r["candidate_id"], "artist", r["value"]),
            signal_of=lambda key: "artist",
        )
        # genre / mood / instrument: User -LIKED-> Track -HAS_*-> tag <-HAS_*- ứng viên
        add_like_paths(
            _run(session, TAG_VIA_LIKES_QUERY, **params),
            key_of=lambda r: (r["candidate_id"], REL_TO_SIGNAL[r["rel"]], r["value"]),
            signal_of=lambda key: key[1],
        )
    # PREFERS: User -PREFERS-> tag|nghệ sĩ <- ứng viên (đường ngắn hơn nên ít bị suy giảm hơn)
    for row in _run(session, TAG_VIA_PREFERS_QUERY, **params):
        signal = REL_TO_SIGNAL[row["rel"]]
        key = (row["candidate_id"], signal, row["value"])
        edge_weight = float(row.get("weight", 1.0))
        path_weight = w[signal] * prefer_weight * edge_weight * prefer_decay
        contributions[key] += path_weight
        best_prefer[key] = max(best_prefer[key], path_weight)
        via.setdefault(key, [])

    raw: dict[str, float] = {row["candidate_id"]: 0.0 for row in candidates}
    # evidence[candidate_id] -> (signal, value, via_titles, w(p) đường nặng nhất, tổng đóng góp,
    #                            w(p) đường LIKE nặng nhất, w(p) đường PREFERS nặng nhất)
    evidence: dict[str, list[tuple[str, str, list[str], float, float, float, float]]] = defaultdict(list)
    for key, score in contributions.items():
        candidate_id, signal, value = key
        if candidate_id in raw:
            raw[candidate_id] += score
            like_path = round(best_like[key], RAW_DECIMALS)
            prefer_path = round(best_prefer[key], RAW_DECIMALS)
            evidence[candidate_id].append(
                (signal, value, via[key], max(like_path, prefer_path), score, like_path, prefer_path)
            )
    raw = {candidate_id: round(value, RAW_DECIMALS) for candidate_id, value in raw.items()}
    normalized = _normalize(raw)

    result: dict[str, dict[str, Any]] = {}
    for row in candidates:
        candidate_id = row["candidate_id"]
        # Lý do theo VI.3.6: nút chung có ĐƯỜNG ĐI đơn lẻ nặng nhất đứng trước. Báo cáo không nói
        # cách chọn khi hòa, nên khi hòa ưu tiên loại liên kết có trọng số lớn hơn theo bảng
        # VI.3.3 (nghệ sĩ > thể loại > tâm trạng > nhạc cụ), rồi tổng đóng góp, rồi tên.
        ranked = sorted(
            (e for e in evidence.get(candidate_id, []) if e[3] > 0),
            key=lambda e: (-e[3], -w[e[0]], -e[4], e[1]),
        )
        reasons = [
            _reason(signal, value, via_titles, like_path, prefer_path)
            for signal, value, via_titles, _, _, like_path, prefer_path in ranked[:max_reasons]
        ]
        result[candidate_id] = {
            "score": normalized[candidate_id],
            "raw": raw[candidate_id],
            "has_graph_path": bool(evidence.get(candidate_id)),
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
