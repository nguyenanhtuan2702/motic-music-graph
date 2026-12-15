# GD4 – Bàn giao phần Khoa

Trạng thái: 15/12/2026. Tài liệu này ghi nhận file và kết quả đã kiểm tra trong repo hiện tại; chưa xác nhận nạp User vào Neo4j thật.

## 1. Mục đích và phạm vi

Khoa phụ trách 5 user mẫu, dữ liệu kiểm thử, validator, module nạp user vào Neo4j và unit test. Phần này chuẩn bị đầu vào chung cho nhóm; **không** triển khai Cosine, Graph scoring hay Hybrid.

## 2. File và chủ sở hữu

| File hiện có | Vai trò / người dùng |
|---|---|
| `data/gd4_recordings_50/users.json` | Hồ sơ và LIKE mẫu do Khoa chuẩn bị; đầu vào cho Quỳnh và Quy. |
| `docs/USER_TEST_CONTRACT.md` | Contract dữ liệu và đánh giá do Khoa viết; dùng chung trong nhóm. |
| `evaluation/validate_users.py` | Kiểm tra users, catalog, tag, vector và snapshot playability; Khoa/tích hợp. |
| `evaluation/manual_relevance_template.csv` | Bảng trống ghi Top-10 COSINE/HYBRID và nhãn liên quan; nhóm đánh giá. |
| `evaluation/seed_tracks_review.csv` | 23 seed kèm tag để rà soát; cần xác nhận chủ sở hữu trước khi commit. |
| `evaluation/seed_users_to_neo4j.py` | Preflight và seed User vào graph; Khoa/tích hợp, đầu vào cho Quỳnh. |
| `tests/test_seed_users.py` | 5 unit test dùng mock, không cần Neo4j; Khoa/CI. |
| `docs/GD4_KHOA_HANDOFF.md` | Tài liệu bàn giao này. |
| `data/gd4_recordings_50/recordings_50_ready.csv`, `recordings_50.sql` | Catalog/vector và dump PostgreSQL do Quỳnh bàn giao; validator và seed user tham chiếu catalog. Cả hai đang bị ignore, không commit. |
| `data/gd4_recordings_50/README.md` | Hướng dẫn về hai file dữ liệu bàn giao. |
| `docs/DATA_CONTRACT.md`, `database/001_schema.sql` | Contract và schema PostgreSQL dùng chung; hạ tầng Tuấn/Vân. |
| `infrastructure/common.py`, `infrastructure/sync_to_neo4j.py` | Kết nối và đồng bộ graph hiện có của Tuấn. |
| `evidences/playability_results_20261215_200339.csv` | Snapshot playability của Tuấn, validator dùng làm bằng chứng đầu vào; hiện đã được Git theo dõi. |

`README_KHOA.md` hiện có nhưng **không** phải sản phẩm bàn giao theo yêu cầu. Các test hạ tầng còn lại trong `tests/` không thuộc phần Khoa.

## 3. User mẫu và dữ liệu

`users.json` có 5 profile, 23 sự kiện LIKE và tổng cộng 22 preference tag. Phân bố được đếm trực tiếp từ JSON:

| User | `profile_type` | LIKE | Preference |
|---|---|---:|---:|
| `user_001` | `genre_focused` | 4 | 3 genre |
| `user_002` | `genre_focused` | 5 | 3 genre |
| `user_003` | `audio_feature_focused` | 4 | 3 mood, 2 instrument |
| `user_004` | `audio_feature_focused` | 5 | 3 mood, 3 instrument |
| `user_005` | `mixed_preference` | 5 | 5 genre |

Mỗi `recording_id` (`mtg:<jamendo_id>`) tham chiếu catalog. Không lưu vector trong JSON; theo contract, recommender lấy `feature_vector` từ `public.recordings` bằng đúng `recording_id`. Các seed không trùng giữa user; `hidden_recording_ids` hiện rỗng.

## 4. Kiến trúc và tích hợp

Sync hiện tại tạo `:Track {recording_id}`, `:Genre {name}`, `:Mood {name}` và `:Instrument {name}`; dùng `:Track`, không đổi thành `:Recording`. Module seed dùng `get_neo4j_driver()`, preflight ID/tag theo đúng label trước khi ghi, sau đó tạo uniqueness constraint cho `User.user_id` và MERGE dữ liệu:

- `(:User {user_id})-[:LIKED {event_id, action, weight}]->(:Track {recording_id})`
- `(:User {user_id})-[:PREFERS]->(:Genre {name})`, tương tự `:Mood` và `:Instrument`.

Preflight lỗi sẽ liệt kê ID/tag thiếu và không gọi transaction ghi. `--dry-run` chỉ preflight, không ghi; `--apply` mới tạo constraint và node/cạnh. Unit test mock đã chạy, nhưng **chưa xác nhận kết nối Neo4j thật, chưa chạy dry-run và chưa chạy `--apply`**; không có bằng chứng User đã được nạp.

## 5. Kết quả kiểm thử đã xác nhận

- Validator: **PASS** — catalog 50 bài; 5 users; 23 LIKE và 23 `recording_id` duy nhất đều có trong catalog; vector seed 26 chiều; 23/23 playable theo snapshot; preference tag tồn tại.
- Test riêng: **5 passed**.
- Toàn dự án: **27 passed, 1 warning**. Warning AnyIO về alias `CallSpec2` đã đổi tên; không làm fail test.
- `python -m compileall evaluation tests infrastructure`: thành công.

Kết quả validator dựa trên snapshot thời điểm kiểm tra; playability có thể thay đổi.

## 6. Lệnh chạy

Từ thư mục gốc repo, cần có CSV catalog và snapshot playability local:

```powershell
python evaluation/validate_users.py `
  --recordings-csv .\data\gd4_recordings_50\recordings_50_ready.csv `
  --playability-csv .\evidences\playability_results_20261215_200339.csv

python -m pytest -q tests\test_seed_users.py
python -m pytest -q
python -m compileall evaluation tests infrastructure

python -m evaluation.seed_users_to_neo4j --help
python -m evaluation.seed_users_to_neo4j --dry-run
python -m evaluation.seed_users_to_neo4j --apply
```

Seed cần Neo4j truy cập được, `NEO4J_PASSWORD` trong `.env`/environment và catalog `Track` cùng các tag đã đồng bộ. `--dry-run` cũng cần kết nối Neo4j để đọc preflight; chỉ chạy `--apply` sau khi cả nhóm thống nhất.

## 7. Việc tiếp theo và Git

- đồng bộ catalog `Track` và tag vào Neo4j; bàn giao xác nhận trạng thái graph.
- chạy preflight trên Neo4j thật, xử lý ID/tag thiếu và xin thống nhất trước khi apply.
- dùng User/LIKED/PREFERS để triển khai Graph scoring và giải thích đường đi/reason; xuất Top-10.
- truy xuất vector theo `recording_id`, triển khai Cosine/Hybrid trên cùng catalog và candidate hợp lệ.
- điền nhãn phù hợp/không phù hợp và reviewer vào `manual_relevance_template.csv` sau khi có Top-10.

Theo trạng thái Git hiện tại, các file Khoa nên commit là `users.json`, `docs/USER_TEST_CONTRACT.md`, `evaluation/validate_users.py`, `evaluation/manual_relevance_template.csv`, `evaluation/seed_users_to_neo4j.py`, `tests/test_seed_users.py` và tài liệu này. Xác nhận chủ sở hữu `evaluation/seed_tracks_review.csv` trước khi commit. Không commit `README_KHOA.md`, CSV/SQL catalog của Quỳnh, `.env`, cache/log hoặc file ngoài phạm vi. `.gitignore` hiện ignore CSV theo `data/**/*.csv` và SQL theo `data/**/*.sql`; không sửa quy tắc này.
