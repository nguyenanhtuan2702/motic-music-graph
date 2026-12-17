#!/usr/bin/env python3
"""Validate Khoa's synthetic users against the GD4 recording and playability CSVs."""
from __future__ import annotations
import argparse, csv, json, math, re, sys
from pathlib import Path

EXPECTED_RECORDINGS = 1000
EXPECTED_USERS = 5
EXPECTED_LIKES = 23
FEATURE_VECTOR_DIMENSIONS = 26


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
            try:
                vector = parse_vector(row.get("feature_vector", ""))
            except ValueError as exc:
                raise ValueError(f"{rid}: {exc}") from exc
            result[rid] = {
                "genres": parse_pg_array(row.get("genres", "")),
                "moods": parse_pg_array(row.get("moods", "")),
                "instruments": parse_pg_array(row.get("instruments", "")),
                "vector": vector,
                "title": row.get("title", ""),
            }
    return result


def truthy(value: str) -> bool:
    return str(value).strip().lower() in {"true", "1", "yes", "y", "t"}


def load_playability(path: Path) -> dict[str, bool]:
    if not path.exists():
        raise FileNotFoundError(f"Không tìm thấy snapshot playability: {path}")
    result = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"recording_id", "is_playable"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Playability CSV thiếu cột: {sorted(missing)}")
        for row_number, row in enumerate(reader, start=2):
            rid = (row.get("recording_id") or "").strip()
            if not rid:
                raise ValueError(f"Playability CSV dòng {row_number} thiếu recording_id")
            if rid in result:
                raise ValueError(f"recording_id trùng trong playability CSV: {rid}")
            result[rid] = truthy(row.get("is_playable", ""))
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description="Kiểm tra users.json của Khoa với bộ dữ liệu GD4")
    ap.add_argument("--users", default="data/gd4_recordings_1000/users.json")
    ap.add_argument("--recordings-csv", default="data/gd4_recordings_1000/recordings_1000_ready.csv")
    ap.add_argument("--playability-csv", default="evidences/1000_bai/playability_results_20261216_211837.csv")
    args = ap.parse_args()
    users_path, recordings_path, play_path = map(Path, [args.users, args.recordings_csv, args.playability_csv])
    try:
        payload = json.loads(users_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("dataset"), dict):
            raise ValueError("users.json phải chứa dataset metadata")
        if payload["dataset"].get("recordings_count") != EXPECTED_RECORDINGS:
            raise ValueError(
                f"dataset.recordings_count phải là {EXPECTED_RECORDINGS}"
            )
        catalog = load_csv(recordings_path)
        if len(catalog) != EXPECTED_RECORDINGS:
            raise ValueError(
                f"Catalog cần {EXPECTED_RECORDINGS} recording_id duy nhất, hiện có {len(catalog)}"
            )
        play_rows = load_playability(play_path)

        users = payload.get("users")
        if not isinstance(users, list):
            raise ValueError("users phải là một mảng")
        if len(users) != EXPECTED_USERS:
            raise ValueError(f"Cần đúng {EXPECTED_USERS} user, hiện có {len(users)}")
        if any(not isinstance(user, dict) for user in users):
            raise ValueError("Mỗi phần tử users phải là một object")
        user_ids = [user.get("user_id") for user in users]
        if any(not isinstance(user_id, str) or not user_id.strip() for user_id in user_ids):
            raise ValueError("Mỗi user phải có user_id dạng chuỗi không rỗng")
        if len(set(user_ids)) != len(user_ids):
            raise ValueError("user_id bị trùng")

        all_seed_ids = []
        seed_id_owners = {}
        event_ids = set()
        available = {
            "genres": set(t for r in catalog.values() for t in r["genres"]),
            "moods": set(t for r in catalog.values() for t in r["moods"]),
            "instruments": set(t for r in catalog.values() for t in r["instruments"]),
        }
        total_likes = 0
        playable_seed_count = 0
        vector_seed_count = 0
        for user in users:
            uid = user["user_id"]
            interactions = user.get("interactions", [])
            if not isinstance(interactions, list):
                raise ValueError(f"{uid}: interactions phải là một mảng")
            if any(not isinstance(item, dict) for item in interactions):
                raise ValueError(f"{uid}: mỗi interaction phải là một object")
            likes = [x for x in interactions if x.get("action") == "LIKE"]
            if len(likes) < 3:
                raise ValueError(f"{uid}: cần tối thiểu 3 bài LIKE seed")
            if len(likes) != len(interactions):
                raise ValueError(f"{uid}: pack hiện chỉ được chứa LIKE interactions")
            user_seed_ids = set()
            for item in likes:
                event_id = item.get("event_id")
                rid = item.get("recording_id")
                if not isinstance(event_id, str) or not event_id.strip():
                    raise ValueError(f"{uid}/{rid}: event_id phải là chuỗi không rỗng")
                if event_id in event_ids:
                    raise ValueError(f"{uid}/{rid}: event_id bị trùng: {event_id}")
                event_ids.add(event_id)
                if not isinstance(rid, str) or not rid.strip():
                    raise ValueError(f"{uid}: recording_id phải là chuỗi không rỗng")
                if rid in user_seed_ids:
                    raise ValueError(f"{uid}/{rid}: recording_id bị lặp trong interactions")
                if rid in seed_id_owners:
                    raise ValueError(
                        f"{uid}/{rid}: seed ID đã được dùng bởi {seed_id_owners[rid]}"
                    )
                user_seed_ids.add(rid)
                seed_id_owners[rid] = uid
                if rid not in catalog:
                    raise ValueError(f"{uid}/{rid}: recording_id không tồn tại trong catalog CSV")
                if rid not in play_rows:
                    raise ValueError(f"{uid}/{rid}: recording_id không có trong playability snapshot")
                if not play_rows[rid]:
                    raise ValueError(f"{uid}/{rid}: seed không playable trong snapshot")
                try:
                    weight = float(item.get("weight", 0))
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"{uid}/{rid}: LIKE weight phải là 1.0") from exc
                if not math.isfinite(weight) or weight != 1.0:
                    raise ValueError(f"{uid}/{rid}: LIKE weight phải là 1.0")
                if len(catalog[rid]["vector"]) != FEATURE_VECTOR_DIMENSIONS:
                    raise ValueError(
                        f"{uid}/{rid}: vector phải có {FEATURE_VECTOR_DIMENSIONS} chiều"
                    )
                all_seed_ids.append(rid)
                playable_seed_count += 1
                vector_seed_count += 1
            prefs = user.get("preferences", {})
            if not isinstance(prefs, dict):
                raise ValueError(f"{uid}: preferences phải là một object")
            for key in ("genres", "moods", "instruments"):
                tags = prefs.get(key, [])
                if not isinstance(tags, list):
                    raise ValueError(f"{uid}: preferences.{key} phải là một mảng")
                if any(not isinstance(tag, str) for tag in tags):
                    raise ValueError(f"{uid}: preferences.{key} chứa tag không phải chuỗi")
                unknown = set(tags) - available[key]
                if unknown:
                    raise ValueError(
                        f"{uid}: preferences.{key} có tag không tồn tại trong catalog đúng loại: "
                        f"{sorted(unknown)}"
                    )
                if "relaxing" in tags:
                    raise ValueError(f"{uid}: preferences.{key} không được dùng tag relaxing")
            total_likes += len(likes)
        if total_likes != EXPECTED_LIKES:
            raise ValueError(f"Cần đúng {EXPECTED_LIKES} LIKE, hiện có {total_likes}")
        if "relaxed" not in available["moods"]:
            raise ValueError("Mood catalog không chứa tag relaxed")
        print("USER DATA VALIDATION: PASS")
        print(f"Catalog records: {len(catalog)}")
        print(f"Users: {len(users)}")
        print(f"LIKE seed events: {total_likes}")
        print(f"Unique seed recording IDs: {len(seed_id_owners)}/{total_likes}")
        print(f"Seed recordings in catalog: {len(all_seed_ids)}/{len(all_seed_ids)}")
        print(f"Seed playable in provided snapshot: {playable_seed_count}/{len(all_seed_ids)}")
        print(
            f"Feature vectors: {vector_seed_count}/{len(all_seed_ids)} have "
            f"{FEATURE_VECTOR_DIMENSIONS} dimensions and finite values"
        )
        print("Preference tags: all exist in the supplied catalog")
        print("Mood preference: relaxed exists; relaxing is not used as a preference")
        return 0
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as exc:
        print(f"USER DATA VALIDATION: FAIL — {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
