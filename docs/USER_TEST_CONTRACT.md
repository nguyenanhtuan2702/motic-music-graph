# Khoa – User test contract (Giai đoạn 4)

## 1. Mục đích
`data/gd4_recordings_1000/users.json` là bộ chính thức gồm 5 hồ sơ người dùng giả lập và 23 sự kiện LIKE, dùng chung cho Cosine, Graph và Hybrid. Đây là dữ liệu test tổng hợp, không đại diện cho người dùng thật. Không duy trì một bản `users.json` thứ hai trong thư mục bộ 50 bài.

## 2. Nguồn dữ liệu và tính hợp lệ
- Dùng `data/gd4_recordings_1000/recordings_1000_ready.csv` với đúng 1.000 recording; `recording_id` theo chuẩn `mtg:<jamendo_id>`, vector có 26 chiều.
- 23 bài LIKE seed đều tồn tại trong catalog và có `is_playable=true` trong `evidences/1000_bai/playability_results_20261216_211837.csv`, snapshot kiểm tra ngày 2026-12-16. Trạng thái phát có thể đổi, do đó vẫn phải dùng Playability Gate khi tạo candidate.
- 23 `recording_id` không trùng giữa 5 user, giúp mỗi hồ sơ có bộ lịch sử riêng khi so sánh.
- Mood preference của `user_003` dùng `relaxed`, đúng Mood catalog; không dùng `relaxing`.
- `feature_vector_dimensions` trong metadata là `[26]`; JSON không nhúng vector.

## 3. Cấu trúc dữ liệu
Mỗi user gồm:
- `user_id`: mã duy nhất, dùng làm khóa cho node User.
- `profile_type`: `genre_focused`, `audio_feature_focused` hoặc `mixed_preference`.
- `preferences.genres/moods/instruments`: tag chính xác tồn tại trong catalog; dùng để tạo cạnh `PREFERS`. Không tự chuẩn hóa/gộp từ đồng nghĩa ở bước nạp.
- `interactions`: các sự kiện `LIKE`; `recording_id` phải tồn tại trong `public.recordings`; `weight=1.0` theo Báo cáo GĐ3.
- `hidden_recording_ids`: hiện để mảng rỗng; khi thêm bài Hide, coi đây là luật loại trừ chứ không phải tín hiệu LIKE âm.
- `evaluation_focus`: mô tả mục tiêu kiểm thử để Khoa và nhóm diễn giải kết quả.

Không sao chép vector vào JSON. Quy lấy `feature_vector` từ `public.recordings` (hoặc CSV bàn giao) bằng khóa `recording_id`, không dựa vào thứ tự dòng hoặc title. User vector được tính từ các vector của bài LIKE và trọng số tương tác; vector ứng viên phải giữ mapping `recording_id` xuyên suốt.

## 4. Input/output cho Cosine và Hybrid

- **Input chung:** 5 user từ `users.json`; catalog 1.000 bài với `recording_id`, `feature_vector`, title/artist; seed LIKE và weight; cùng một snapshot ứng viên sau Playability Gate; loại bài đã LIKE và HIDE.
- **Cosine:** tạo user vector từ các seed feature vectors, tính điểm cho các ứng viên đủ điều kiện. Trả về điểm theo `recording_id` (kèm title/artist để xuất kết quả).
- **Graph:** `recommender/graph.py` trả mapping `recording_id` → `score`, `raw`, `reasons`, `title`, `artist_name`, `artist_key` cho ứng viên playable chưa LIKE. Dùng `recording_id` để ghép, không ghép theo title.
- **Hybrid:** ghép Cosine và Graph trên cùng user, cùng catalog/snapshot và cùng candidate `recording_id`; chuẩn hóa điểm theo contract rồi dùng `HybridScore = 0.6 * CosineNorm + 0.4 * GraphNorm`.
- **Output mỗi phương pháp:** Top-10 gồm `user_id`, `rank`, `recording_id`, `title`, `artist_name`, điểm Cosine/Graph/Hybrid phù hợp và `reason` cho Hybrid; tối đa 2 bài cùng nghệ sĩ trong Top-10. Ghi vào `evaluation/manual_relevance_template.csv` sau khi Quy có kết quả.

`evaluation/manual_relevance_template.csv` hiện chỉ là khung chờ Top-10; chưa có điểm xếp hạng hay kết quả thực nghiệm. Chỉ gán `RELEVANT`/`NOT_RELEVANT` sau khi đã có kết quả để đánh giá.

## 5. Hướng ánh xạ vào Neo4j
Repo hiện có của Tuấn tạo node `:Track` (khóa `recording_id`), `:Artist`, `:Album`, `:Genre`, `:Mood`, `:Instrument`; script đồng bộ hiện tại chưa tạo node User. Khi tích hợp user:
- `(:User {user_id})-[:LIKED]->(:Track {recording_id})` cho từng interaction LIKE.
- `(:User {user_id})-[:PREFERS]->(:Genre {name})` cho từng `preferences.genres`.
- Tương tự với `:Mood` và `:Instrument`.
- Tạo uniqueness constraint cho `User.user_id`; dùng MERGE để chạy lại không nhân đôi node/cạnh.

**Quan trọng:** dùng `:Track`, không dùng `:Recording` trong giai đoạn tích hợp với schema hiện có của repo. Không xóa các node/cạnh do module Tuấn tạo.

## 6. Quy tắc so sánh
- Chạy Cosine và Hybrid trên cùng một snapshot catalog, cùng user, cùng tập ứng viên đã qua Playability Gate.
- Loại bài user đã LIKE và bài user đã HIDE trước khi xếp hạng.
- Lấy Top-10 mỗi phương pháp; lưu `recording_id`, title, artist, score; Hybrid phải có `reason` và đường đi Graph nếu có.
- Giới hạn tối đa 2 bài cùng nghệ sĩ trong Top-10 theo quy tắc GĐ3.
- Khoa và cả nhóm gán `RELEVANT`/`NOT_RELEVANT`; không sửa nhãn dựa trên việc muốn Hybrid thắng.

## 7. Năm profile
| User | Kiểu | Sở thích chính | Số bài Like |
|---|---|---|---:|
| user_001 | genre_focused | Indie / Alternative / Rock | 4 |
| user_002 | genre_focused | Classical / Orchestral / Soundtrack | 5 |
| user_003 | audio_feature_focused | Mellow / Relaxed / Soft | 4 |
| user_004 | audio_feature_focused | Energetic / Party / Bouncy | 5 |
| user_005 | mixed_preference | Hip-hop / Classical / Jazz / Funk / Experimental | 5 |

## 8. Chạy kiểm tra
Từ thư mục gốc repository:

```powershell
python evaluation/validate_users.py `
  --recordings-csv .\data\gd4_recordings_1000\recordings_1000_ready.csv `
  --playability-csv .\evidences\1000_bai\playability_results_20261216_211837.csv
```

Các mặc định của validator trỏ tới ba file chính thức nêu trên, nên có thể chạy ngắn gọn bằng `python evaluation/validate_users.py`. Kết quả phải xác nhận 1.000 recording, 5 users, 23 LIKE và 23 seed ID duy nhất; 23/23 seed có trong catalog/playable, vector 26 chiều hữu hạn và mọi preference tag tồn tại đúng loại.
