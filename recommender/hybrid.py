"""Compare Cosine and Hybrid rankings on the same playable GD4 candidates."""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path

from evaluation.seed_users_to_neo4j import DEFAULT_USERS_PATH
from infrastructure.common import get_neo4j_driver, get_postgres_connection
from recommender.cosine import cosine_scores, load_feature_vectors, min_max_normalize
from recommender.graph import LIKES_QUERY, graph_scores, top_k

DEFAULT_ALPHA = 0.6
EVALUATION_FIELDS = (
    "user_id", "method", "rank", "recording_id", "title", "artist_name",
    "cosine_score", "graph_score", "hybrid_score", "reason",
    "relevance_label", "reviewer", "notes",
)


def read_profiles(path: Path, user_ids: Sequence[str] = ()) -> list[dict]:
    profiles = {
        profile["user_id"]: profile
        for profile in json.loads(path.read_text(encoding="utf-8-sig"))["users"]
    }
    missing = sorted(set(user_ids) - profiles.keys())
    if missing:
        raise ValueError(f"User không có trong {path.name}: {', '.join(missing)}")
    return [profiles[user_id] for user_id in (dict.fromkeys(user_ids) or profiles)]


def rank_recommendations(
    graph: Mapping[str, dict],
    vectors: Mapping[str, Sequence[float]],
    likes: Mapping[str, float],
    hidden: set[str],
    *,
    alpha: float = DEFAULT_ALPHA,
) -> dict[str, list[tuple[str, Mapping]]]:
    """Rank on the shared candidates and use Cosine for pathless tracks at intermediate alphas."""
    if not 0 <= alpha <= 1:
        raise ValueError("alpha phải nằm trong [0, 1]")

    candidate_ids = graph.keys() - likes.keys() - hidden
    cosine = min_max_normalize(cosine_scores(vectors, likes, candidate_ids))
    cosine_rows = {}
    hybrid_rows = {}
    for recording_id, cosine_score in cosine.items():
        info = graph[recording_id]
        graph_score = info["score"]
        graph_reasons = info["reasons"]
        has_graph_path = info.get("has_graph_path")
        if has_graph_path is None:
            # Earlier Graph outputs carry raw scores and reasons instead of a path flag.
            has_graph_path = info.get("raw", graph_score) > 0 or bool(graph_reasons)
        cosine_weight = 1.0 if 0 < alpha < 1 and not has_graph_path else alpha
        cosine_contribution = cosine_weight * cosine_score
        hybrid_score = cosine_contribution + (1 - cosine_weight) * graph_score
        reasons = graph_reasons if alpha < 1 and has_graph_path else []
        if not reasons:
            reasons = [
                "Đặc trưng âm thanh tương đồng với các bài bạn đã thích"
                if cosine_contribution > 0
                else "Bài phát được, chưa có tín hiệu gợi ý nổi bật"
            ]
        row = {
            "title": info["title"],
            "artist_name": info["artist_name"],
            "artist_key": info["artist_key"],
            "cosine_score": cosine_score,
            "graph_score": graph_score,
            "hybrid_score": hybrid_score,
        }
        cosine_rows[recording_id] = dict(row, score=cosine_score, reason="")
        hybrid_rows[recording_id] = dict(row, score=hybrid_score, reason="; ".join(reasons))

    return {"COSINE": top_k(cosine_rows), "HYBRID": top_k(hybrid_rows)}


def recommend(session, connection, profile: dict, *, alpha: float = DEFAULT_ALPHA) -> dict:
    """Read the catalog and verify that Neo4j has the same LIKE profile as the seed file."""
    user_id = profile["user_id"]
    likes = {
        event["recording_id"]: float(event["weight"])
        for event in profile["interactions"]
        if event["action"] == "LIKE"
    }
    graph_likes = {
        row["recording_id"]: float(row["weight"])
        for row in session.run(LIKES_QUERY, user_id=user_id)
    }
    if graph_likes != likes:
        raise ValueError(f"{user_id}: LIKE trong Neo4j lệch users.json, kiểm tra lại bản seed")

    graph = graph_scores(session, user_id)
    hidden = set(profile.get("hidden_recording_ids", []))
    candidate_ids = graph.keys() - likes.keys() - hidden
    if not candidate_ids:
        raise ValueError(f"{user_id}: không có ứng viên phát được sau khi loại LIKE/HIDE")
    vectors = load_feature_vectors(connection, candidate_ids | likes.keys())
    return rank_recommendations(graph, vectors, likes, hidden, alpha=alpha)


def print_rankings(user_id: str, rankings: dict) -> None:
    for method, tracks in rankings.items():
        print(f"\n=== {user_id} | {method} | {len(tracks)} bài ===")
        for rank, (recording_id, info) in enumerate(tracks, start=1):
            artist = info["artist_name"] or "?"
            reason = f" | {info['reason']}" if info["reason"] else ""
            print(f"{rank:>2}. {info['score']:.4f}  {recording_id}  {info['title']} — {artist}{reason}")


def export_evaluation(path: Path, results: Mapping[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EVALUATION_FIELDS)
        writer.writeheader()
        for user_id, rankings in results.items():
            for method, tracks in rankings.items():
                for rank, (recording_id, info) in enumerate(tracks, start=1):
                    writer.writerow({
                        "user_id": user_id,
                        "method": method,
                        "rank": rank,
                        "recording_id": recording_id,
                        "title": info["title"],
                        "artist_name": info["artist_name"],
                        "cosine_score": info["cosine_score"],
                        "graph_score": info["graph_score"],
                        "hybrid_score": info["hybrid_score"],
                        "reason": info["reason"],
                    })


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="So sánh Top-10 Cosine và Hybrid")
    parser.add_argument("--users", type=Path, default=DEFAULT_USERS_PATH)
    parser.add_argument("--user", action="append", help="Lặp lại để chọn nhiều user; mặc định chạy tất cả")
    parser.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    parser.add_argument("--output", type=Path, help="Xuất CSV theo mẫu đánh giá của Khoa")
    args = parser.parse_args(argv)
    if not 0 <= args.alpha <= 1:
        parser.error("--alpha phải nằm trong [0, 1]")

    profiles = read_profiles(args.users, args.user or ())
    results = {}
    with get_postgres_connection() as connection, get_neo4j_driver() as driver:
        with driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
            for profile in profiles:
                user_id = profile["user_id"]
                results[user_id] = recommend(session, connection, profile, alpha=args.alpha)
                print_rankings(user_id, results[user_id])
    if args.output:
        export_evaluation(args.output, results)
        print(f"Đã xuất CSV đánh giá: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
