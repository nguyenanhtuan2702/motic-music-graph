# GD4 – Bàn giao phần Khoa

Trạng thái: 16/12/2026. Phần User và validator dùng catalog chính thức 1.000 bài. Chưa xác nhận seed User vào Neo4j thật; không triển khai thay Cosine/Hybrid của Quy.

## 1. Mục đích và phạm vi

Khoa phụ trách 5 user mẫu, dữ liệu kiểm thử, validator, module nạp User vào Neo4j và unit test. Đây là đầu vào dùng chung cho Cosine, Graph và Hybrid, không bao gồm triển khai scoring của Quy hoặc Vân.

## 2. File và dữ liệu đầu vào

| File | Vai trò |
|---|---|
| `data/gd4_recordings_1000/users.json` | Bộ chính thức 5 user, 23 LIKE; dùng cho validator và seed. Không giữ bản thứ hai trong thư mục 50 bài. |
| `data/gd4_recordings_1000/recordings_1000_ready.csv` | Catalog 1.000 bài và feature vectors, do Quỳnh bàn giao. |
| `evidences/1000_bai/playability_results_20261216_211837.csv` | Snapshot playability của 1.000 bài, kiểm tra ngày 2026-12-16. |
| `evaluation/validate_users.py` | Kiểm tra dataset, số lượng, ID, catalog, vector, typed preferences và playability. |
| `evaluation/seed_users_to_neo4j.py` | Preflight và seed User; mặc định đọc bộ User 1.000 bài. |
| `tests/test_seed_users.py` | Unit test mock, không cần kết nối Neo4j. |
| `docs/USER_TEST_CONTRACT.md` | Contract dữ liệu và yêu cầu ghép Cosine/Hybrid. |
| `evaluation/manual_relevance_template.csv` | Khung chờ Top-10; chưa có điểm, nhãn hoặc kết quả thực nghiệm. |
| `evaluation/seed_tracks_review.csv` | File rà soát seed đang untracked; không chỉnh sửa trong phần bàn giao này. |
| `docs/GD4_KHOA_HANDOFF.md` | Tài liệu bàn giao này. |

`README_KHOA.md` đang untracked và không thuộc thay đổi. Các file CSV/evidence đầu vào được đọc để xác nhận, không chỉnh sửa.

## 3. Bộ User chính thức

JSON có metadata bộ 1.000 bài, đường dẫn CSV/evidence chính thức, ngày kiểm tra 2026-12-16 và `feature_vector_dimensions = [26]`. Có đúng 5 user và 23 LIKE, với phân bố:

| User | `profile_type` | LIKE | Preference |
|---|---|---:|---|
| `user_001` | `genre_focused` | 4 | 3 genre |
| `user_002` | `genre_focused` | 5 | 3 genre |
| `user_003` | `audio_feature_focused` | 4 | 3 mood, 2 instrument |
| `user_004` | `audio_feature_focused` | 5 | 3 mood, 3 instrument |
| `user_005` | `mixed_preference` | 5 | 5 genre |

`user_id`, `profile_type`, `evaluation_focus`, 23 `event_id`, `recording_id` và weight được giữ nguyên từ bộ trước; thay đổi tag duy nhất là `user_003.preferences.moods`: `relaxing` thành `relaxed`. Cả 23 seed `recording_id` đều duy nhất, có trong catalog và playable theo snapshot. Vector không được sao chép vào JSON.

## 4. Tích hợp cho Quy

### Input Cosine/Hybrid

- Dùng `users.json` để lấy 5 user, 23 seed LIKE, weight và preference metadata.
- Lấy `feature_vector` từ CSV bàn giao hoặc `public.recordings`, tra theo đúng `recording_id`; không ghép bằng title hay thứ tự dòng. Tạo user vector từ vector các bài LIKE.
- Chạy Cosine và Hybrid trên cùng user, cùng catalog/snapshot và cùng tập candidate sau Playability Gate; loại bài đã LIKE/HIDE.
- `recommender/graph.py` trả Graph scores theo `recording_id`, gồm `score`, `raw`, `reasons`, `title`, `artist_name`, `artist_key`. Ghép score Graph với Cosine theo `recording_id`.
- Hybrid dùng contract `0.6 * CosineNorm + 0.4 * GraphNorm`. Xuất Top-10 mỗi phương pháp với `user_id`, `rank`, `recording_id`, title, artist, điểm phù hợp và `reason` cho Hybrid; tối đa 2 bài mỗi nghệ sĩ.

`evaluation/manual_relevance_template.csv` chỉ là bảng khung với các hàng user/method/rank chờ điền. Chưa có Top-10 hay kết quả thực nghiệm; chỉ gán `RELEVANT`/`NOT_RELEVANT` sau khi nhận output của Quy.

### Seed vào Neo4j

Graph hiện dùng `:Track {recording_id}`, `:Genre {name}`, `:Mood {name}` và `:Instrument {name}`; không đổi `:Track` thành `:Recording`. Seed tạo:

- `(:User {user_id})-[:LIKED {event_id, action, weight}]->(:Track {recording_id})`
- `(:User {user_id})-[:PREFERS]->(:Genre|Mood|Instrument {name})`

Script giữ preflight kiểm tra Track ID và tag theo đúng label trước khi ghi; nếu thiếu sẽ báo lỗi và không chạy write transaction. Khi `--apply`, uniqueness constraint và transaction ghi được tách riêng như hiện tại. Chưa chạy `--apply`, không có xác nhận User đã được nạp. `--dry-run` cần Neo4j khả dụng để chạy preflight.

## 5. Validation

CSV catalog và playability evidence đã được kiểm tra trực tiếp: mỗi file có 1.000 ID duy nhất; snapshot ghi nhận 1.000/1.000 playable. Trên 23 seed:

- 23/23 ID có trong catalog và playability snapshot; 23/23 playable.
- 23 seed ID và 23 event ID đều duy nhất.
- Tất cả vector có 26 chiều và giá trị hữu hạn.
- Preference tags tồn tại đúng catalog type; `relaxed` có trong Mood catalog và `relaxing` không còn là preference tag.
- `python evaluation/validate_users.py`: **PASS** — Catalog 1000; Users 5; LIKE 23; seed trong catalog 23/23; playable 23/23; vector hữu hạn 26 chiều 23/23.
- `python -m pytest -q`: **37 passed, 1 warning**. Warning là AnyIO dùng alias `CallSpec2` đã deprecated; không làm fail test.
- `python -m compileall -q evaluation tests`: **PASS**.
- `python -m evaluation.seed_users_to_neo4j --help`: **PASS**; chỉ in trợ giúp, không kết nối Neo4j và không ghi dữ liệu.

Playability là snapshot tại thời điểm kiểm tra; trạng thái có thể thay đổi.

## 6. Lệnh dùng từ repository root

```powershell
python evaluation/validate_users.py
python -m pytest -q
python -m compileall -q evaluation tests
python -m evaluation.seed_users_to_neo4j --help
```

Validator mặc định dùng `data/gd4_recordings_1000/users.json`, `data/gd4_recordings_1000/recordings_1000_ready.csv` và `evidences/1000_bai/playability_results_20261216_211837.csv`. Nếu cần chạy preflight Neo4j, chỉ dùng `--dry-run` sau khi xác nhận graph sẵn sàng; không chạy `--apply` nếu chưa được nhóm thống nhất.

## 7. Việc còn lại trước/sau bàn giao

- Khoa bàn giao file User đã chuẩn hóa, báo cáo validator và contract này cho Quy.
- Quy lấy vectors bằng `recording_id`, ghép Cosine/Graph/Hybrid theo contract và xuất Top-10 để điền bảng relevance.
- Trước seed thực tế, xác nhận Neo4j đã có các Track/tag cần thiết rồi chạy preflight `--dry-run`; không apply khi chưa có đồng thuận.
- Sau khi có Top-10, nhóm mới gán nhãn relevance và ghi reviewer/notes vào template.
