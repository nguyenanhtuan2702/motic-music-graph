#!/usr/bin/env python3
"""Validate Khoa's synthetic users against the GD4 recording and playability CSVs."""
from __future__ import annotations
import argparse, csv, json, math, re, sys
from pathlib import Path


def parse_pg_array(value: str) -> list[str]:
    value = (value or "").strip()
    if not (value.startswith("{") and value.endswith("}")):
        return []
    inner = value[1:-1]
    if not inner:
        return []
    return next(csv.reader([inner], delimiter=",", quotechar='"', escapechar="\\"))


def parse_vector(value: str) -> list[float]:
    value = (value or "").strip()
    if not (value.startswith("{") and value.endswith("}")):
        return []
    try:
        result = [float(x) for x in value[1:-1].split(",") if x.strip()]
    except ValueError as exc:
        raise ValueError(f"feature_vector không phải dãy số hợp lệ: {value[:60]}") from exc
    if not all(math.isfinite(x) for x in result):
        raise ValueError("feature_vector chứa NaN/Infinity")
    return result


def load_csv(path: Path) -> dict[str, dict]:
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy file: {path}")
    result = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"recording_id", "title", "genres", "moods", "instruments", "feature_vector"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"CSV thiếu cột: {sorted(missing)}")
        for row in reader:
            rid = (row.get("recording_id") or "").strip()
            if not rid:
                raise ValueError("CSV có dòng thiếu recording_id")
            if rid in result:
                raise ValueError(f"recording_id trùng trong CSV: {rid}")
            result[rid] = {
                "genres": parse_pg_array(row.get("genres", "")),
                "moods": parse_pg_array(row.get("moods", "")),
                "instruments": parse_pg_array(row.get("instruments", "")),
                "vector": parse_vector(row.get("feature_vector", "")),
                "title": row.get("title", ""),
            }
    return result


def truthy(value: str) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes", "y", "t"}


def main() -> int:
    ap = argparse.ArgumentParser(description="Kiểm tra users.json của Khoa với bộ dữ liệu GD4")
    ap.add_argument("--users", default="data/gd4_recordings_50/users.json")
    ap.add_argument("--recordings-csv", default="data/gd4_recordings_50/recordings_50_ready.csv")
    ap.add_argument("--playability-csv", default="evidences/playability_results_20261215_200339.csv")
    args = ap.parse_args()
    users_path, recordings_path, play_path = map(Path, [args.users, args.recordings_csv, args.playability_csv])
    try:
        payload = json.loads(users_path.read_text(encoding="utf-8"))
        catalog = load_csv(recordings_path)
        if not play_path.exists():
            raise FileNotFoundError(f"Không tìm thấy snapshot playability: {play_path}")
        with play_path.open("r", encoding="utf-8-sig", newline="") as f:
            play_rows = {r["recording_id"].strip(): truthy(r.get("is_playable", "")) for r in csv.DictReader(f)}

        users = payload.get("users")
        assert isinstance(users, list), "users phải là một mảng"
        assert len(users) == 5, f"Cần đúng 5 user, hiện có {len(users)}"
        user_ids = [u.get("user_id") for u in users]
        assert len(set(user_ids)) == len(user_ids), "user_id bị trùng"

        all_seed_ids = []
        available = {
            "genres": set(t for r in catalog.values() for t in r["genres"]),
            "moods": set(t for r in catalog.values() for t in r["moods"]),
            "instruments": set(t for r in catalog.values() for t in r["instruments"]),
        }
        total_likes = 0
        for user in users:
            uid = user["user_id"]
            interactions = user.get("interactions", [])
            likes = [x for x in interactions if x.get("action") == "LIKE"]
            assert len(likes) >= 3, f"{uid}: cần tối thiểu 3 bài LIKE seed"
            assert len(likes) == len(interactions), f"{uid}: pack hiện chỉ được chứa LIKE interactions"
            ids = [x.get("recording_id") for x in likes]
            assert len(set(ids)) == len(ids), f"{uid}: recording_id bị lặp trong interactions"
            for item in likes:
                rid = item.get("recording_id")
                assert rid in catalog, f"{uid}: recording_id không tồn tại trong CSV: {rid}"
                assert play_rows.get(rid, False), f"{uid}: seed chưa playable trong snapshot: {rid}"
                assert float(item.get("weight", 0)) == 1.0, f"{uid}/{rid}: LIKE weight phải là 1.0"
                assert len(catalog[rid]["vector"]) == 26, f"{rid}: vector không đủ 26 chiều"
                all_seed_ids.append(rid)
            prefs = user.get("preferences", {})
            for key in ("genres", "moods", "instruments"):
                unknown = set(prefs.get(key, [])) - available[key]
                assert not unknown, f"{uid}: {key} không có trong catalog: {sorted(unknown)}"
            total_likes += len(likes)
        assert len(all_seed_ids) == len(set(all_seed_ids)), "Seed recording_id bị dùng lặp giữa các user"
        print("USER DATA VALIDATION: PASS")
        print(f"Catalog records: {len(catalog)}")
        print(f"Users: {len(users)}")
        print(f"LIKE seed events: {total_likes}")
        print(f"Unique seed recordings: {len(set(all_seed_ids))}")
        print("Seed playable in provided snapshot: all")
        print("Feature vectors: all liked seeds have 26 dimensions")
        print("Preference tags: all exist in the supplied catalog")
        return 0
    except Exception as exc:
        print(f"USER DATA VALIDATION: FAIL — {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
