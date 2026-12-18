"""Thử nhiều giá trị α cho Hybrid và so sánh Top-10 (chỉ đọc, không ghi vào DB).

Chạy:  python -m evaluation.alpha_sweep [--alphas 0.4 0.5 0.6 0.7 0.8] [--user user_001]
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from pathlib import Path

from evaluation.seed_users_to_neo4j import DEFAULT_USERS_PATH
from infrastructure.common import get_neo4j_driver, get_postgres_connection
from recommender.cosine import load_feature_vectors
from recommender.graph import LIKES_QUERY, graph_scores
from recommender.hybrid import rank_recommendations, read_profiles

DEFAULT_ALPHAS = (0.4, 0.5, 0.6, 0.7, 0.8)


def ids(tracks) -> list[str]:
    return [recording_id for recording_id, _ in tracks]


def overlap(a: list[str], b: list[str]) -> int:
    return len(set(a) & set(b))


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="So sánh Top-10 Hybrid theo nhiều α")
    parser.add_argument("--users", type=Path, default=DEFAULT_USERS_PATH)
    parser.add_argument("--user", action="append")
    parser.add_argument("--alphas", type=float, nargs="+", default=list(DEFAULT_ALPHAS))
    parser.add_argument("--csv", type=Path, help="Ghi toàn bộ Top-10 của mọi α ra CSV")
    args = parser.parse_args(argv)

    alphas = sorted(set(args.alphas))
    profiles = read_profiles(args.users, args.user or ())
    rows = []
    with get_postgres_connection() as connection, get_neo4j_driver() as driver:
        with driver.session(database=os.getenv("NEO4J_DATABASE", "neo4j")) as session:
            for profile in profiles:
                user_id = profile["user_id"]
                likes = {
                    e["recording_id"]: float(e["weight"])
                    for e in profile["interactions"] if e["action"] == "LIKE"
                }
                # cùng kiểm tra như hybrid.recommend: điểm Graph đọc LIKE từ Neo4j, Cosine đọc từ users.json
                graph_likes = {
                    row["recording_id"]: float(row["weight"])
                    for row in session.run(LIKES_QUERY, user_id=user_id)
                }
                if graph_likes != likes:
                    raise ValueError(f"{user_id}: LIKE trong Neo4j lệch users.json, kiểm tra lại bản seed")
                hidden = set(profile.get("hidden_recording_ids", []))
                graph = graph_scores(session, user_id)
                vectors = load_feature_vectors(connection, (graph.keys() - hidden) | likes.keys())

                def run(alpha):
                    return rank_recommendations(graph, vectors, likes, hidden, alpha=alpha)

                # α=1 -> chỉ Cosine; α=0 -> chỉ Graph (hai đầu mút để so sánh)
                cosine_top = ids(run(1.0)["COSINE"])
                graph_top = ids(run(0.0)["HYBRID"])
                base = ids(run(0.6)["HYBRID"])
                titles = {r: i["title"] for r, i in graph.items()}

                print(f"\n##### {user_id} ({profile.get('profile_type', '')}) #####")
                print(f"{'α':>5} | giống Cosine | giống Graph | giống α=0.6 | bài mới so với α=0.6")
                results = {}
                for alpha in alphas:
                    top = run(alpha)["HYBRID"]
                    results[alpha] = top
                    t = ids(top)
                    new = [titles[r] for r in t if r not in base]
                    print(f"{alpha:>5.1f} | {overlap(t, cosine_top):>9}/10 | {overlap(t, graph_top):>8}/10 "
                          f"| {overlap(t, base):>8}/10 | {len(new)}")
                    for rank, (rid, info) in enumerate(top, start=1):
                        rows.append({
                            "user_id": user_id, "alpha": alpha, "rank": rank, "recording_id": rid,
                            "title": info["title"], "artist_name": info["artist_name"],
                            "cosine_score": round(info["cosine_score"], 4),
                            "graph_score": round(info["graph_score"], 4),
                            "hybrid_score": round(info["hybrid_score"], 4),
                            "reason": info["reason"],
                        })
                print(f"  (tham chiếu) Cosine-only vs Graph-only giống nhau: {overlap(cosine_top, graph_top)}/10")

                # bài nào xuất hiện ở α nào
                seen = {}
                for alpha, top in results.items():
                    for rank, (rid, _) in enumerate(top, start=1):
                        seen.setdefault(rid, {})[alpha] = rank
                print("  Bài xuất hiện trong Top-10 (số = thứ hạng, '-' = không có):")
                head = "    " + " ".join(f"{a:>4.1f}" for a in alphas)
                print(head)
                for rid, pos in sorted(seen.items(), key=lambda kv: (-len(kv[1]), min(kv[1].values()))):
                    cells = " ".join(f"{pos.get(a, '-'):>4}" for a in alphas)
                    print(f"    {cells}  {rid}  {titles[rid][:40]}")

    if args.csv and not rows:
        print(f"\nKhông có dòng nào để ghi vào {args.csv}", file=sys.stderr)
        return 1
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        print(f"\nĐã ghi {len(rows)} dòng vào {args.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
