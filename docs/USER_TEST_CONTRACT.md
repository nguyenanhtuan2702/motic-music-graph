# Khoa – User test contract (Giai đoạn 4)

## 1. Mục đích
`data/gd4_recordings_50/users.json` là bộ 5 hồ sơ người dùng giả lập dùng chung cho Cosine, Graph và Hybrid. Đây là dữ liệu test tổng hợp, không đại diện cho người dùng thật.

## 2. Nguồn dữ liệu và tính hợp lệ
- Dựa trên đúng `recordings_50_ready.csv` và `recordings_50.sql` nhóm bàn giao ngày 15/12/2026.
- 50 `recording_id` đều theo chuẩn `mtg:<jamendo_id>`; 50 vector có 26 chiều.
- 23 bài Like seed được chọn đều tồn tại trong catalog và đều có `is_playable=true` trong snapshot kiểm tra 50 bài lúc 20:03 ngày 15/12/2026. Trạng thái phát có thể đổi, do đó vẫn phải dùng Playability Gate khi tạo candidate.
- Seed tracks không bị dùng lặp giữa 5 user, giúp mỗi hồ sơ có bộ lịch sử riêng khi so sánh.

## 3. Cấu trúc dữ liệu
Mỗi user gồm:
- `user_id`: mã duy nhất, dùng làm khóa cho node User.
- `profile_type`: `genre_focused`, `audio_feature_focused` hoặc `mixed_preference`.
- `preferences.genres/moods/instruments`: tag chính xác tồn tại trong catalog; dùng để tạo cạnh `PREFERS`. Không tự chuẩn hóa/gộp từ đồng nghĩa ở bước nạp.
- `interactions`: các sự kiện `LIKE`; `recording_id` phải tồn tại trong `public.recordings`; `weight=1.0` theo Báo cáo GĐ3.
- `hidden_recording_ids`: hiện để mảng rỗng; khi thêm bài Hide, coi đây là luật loại trừ chứ không phải tín hiệu LIKE âm.
- `evaluation_focus`: mô tả mục tiêu kiểm thử để Khoa và nhóm diễn giải kết quả.

Không sao chép vector vào JSON. Module recommender lấy `feature_vector` từ PostgreSQL bằng `recording_id`, giữ đúng ánh xạ bản ghi–vector. User vector được tính từ các bài LIKE và trọng số tương tác.

## 4. Hướng ánh xạ vào Neo4j
Repo hiện có của Tuấn tạo node `:Track` (khóa `recording_id`), `:Artist`, `:Album`, `:Genre`, `:Mood`, `:Instrument`; script đồng bộ hiện tại chưa tạo node User. Khi tích hợp user:
- `(:User {user_id})-[:LIKED]->(:Track {recording_id})` cho từng interaction LIKE.
- `(:User {user_id})-[:PREFERS]->(:Genre {name})` cho từng `preferences.genres`.
- Tương tự với `:Mood` và `:Instrument`.
- Tạo uniqueness constraint cho `User.user_id`; dùng MERGE để chạy lại không nhân đôi node/cạnh.

**Quan trọng:** dùng `:Track`, không dùng `:Recording` trong giai đoạn tích hợp với schema hiện có của repo. Không xóa các node/cạnh do module Tuấn tạo.

## 5. Quy tắc so sánh
- Chạy Cosine và Hybrid trên cùng một snapshot catalog, cùng user, cùng tập ứng viên đã qua Playability Gate.
- Loại bài user đã LIKE và bài user đã HIDE trước khi xếp hạng.
- Lấy Top-10 mỗi phương pháp; lưu `recording_id`, title, artist, score; Hybrid phải có `reason` và đường đi Graph nếu có.
- Giới hạn tối đa 2 bài cùng nghệ sĩ trong Top-10 theo quy tắc GĐ3.
- Khoa và cả nhóm gán `RELEVANT`/`NOT_RELEVANT`; không sửa nhãn dựa trên việc muốn Hybrid thắng.

## 6. Năm profile
| User | Kiểu | Sở thích chính | Số bài Like |
|---|---|---|---:|
| user_001 | genre_focused | Indie / Alternative / Rock | 4 |
| user_002 | genre_focused | Classical / Orchestral / Soundtrack | 5 |
| user_003 | audio_feature_focused | Mellow / Relaxing / Soft | 4 |
| user_004 | audio_feature_focused | Energetic / Party / Bouncy | 5 |
| user_005 | mixed_preference | Hip-hop / Classical / Jazz / Funk / Experimental | 5 |

## 7. Chạy kiểm tra
Từ thư mục gốc repository:

```powershell
python evaluation/validate_users.py `
  --recordings-csv .\data\gd4_recordings_50\recordings_50_ready.csv `
  --playability-csv .\evidences\playability_results_20261215_200339.csv
```

Kết quả mong đợi: 5 users, 23 LIKE seeds, 23/23 recording_id tồn tại, đủ 26 chiều vector, các tag preference tồn tại và tất cả seed bài có trạng thái playable trong snapshot.
