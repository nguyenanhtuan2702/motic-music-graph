# Trạng thái phần Tuấn — GD4

Cập nhật: 16/12/2026 · Hạn nộp: 17/12/2026 · Hướng dẫn chạy: [HUONG_DAN_CHAY.md](HUONG_DAN_CHAY.md)

## Hạng mục theo phân công

| Hạng mục | File | Trạng thái |
|---|---|---|
| Dựng Docker PostgreSQL + Neo4j | `docker-compose.yml`, `database/001_schema.sql` | **Xong** — 2 service healthy (`evidences/1000_bai/dockerstatus.png`) |
| Đồng bộ PostgreSQL → Neo4j | `infrastructure/sync_to_neo4j.py` | **Xong — 1.000 bài** (16/12) |
| Jamendo API: kiểm tra phát được + link stream | `infrastructure/check_playable.py` | **Xong — 1.000/1.000 tìm thấy, 1.000/1.000 phát được** |
| Phát thử 1 bài | `infrastructure/play_one.py` | **Xong** — `mtg:1090467` "VENDETTA (BLOCKBUSTER)" — Iliakulakow, HTTP 206, nghe được |
| Ảnh đồ thị Neo4j | `cypher/show_graph.cypher` | **Xong** — ảnh trong `evidences/1000_bai/` |
| Kiểm tra dữ liệu Vân | `infrastructure/validate_recordings.py` | **Xong** — PASS 1.000 bài |
| Tổng hợp số liệu | `infrastructure/summarize_playability.py` | **Xong** — `playability_summary.json` |

## Kết quả chính thức — 1.000 bài (16/12, `data/gd4_recordings_1000/recordings_1000.sql`)

> Số liệu dùng cho báo cáo. Bằng chứng: `evidences/1000_bai/`.

| Chỉ số | Kết quả |
|---|---|
| Bài nạp vào PostgreSQL | 1.000 — đủ `jamendo_id`, tag 3 nhóm, vector 26 chiều; validator PASS (`data_validation.json`) |
| `jamendo_id` | 4–7 chữ số (ID Jamendo tăng theo thời gian đăng); 1.000/1.000 khớp `recording_id` và `source_path` |
| Node Neo4j | Track 1.000 · Album 730 · Artist 370 · Mood 204 · Genre 169 · Instrument 122 |
| Quan hệ Neo4j | PERFORMED_BY 1.000 · IN_ALBUM 1.000 · HAS_GENRE 2.689 · HAS_MOOD 1.974 · FEATURES_INSTRUMENT 2.693 |
| Jamendo API tìm thấy | **1.000/1.000 (100%)** |
| Stream phát được | **1.000/1.000 (100%)** — kiểm tra 21:18–22:09 ngày 16/12, ~3 giây/bài |
| Phát thử | `mtg:1090467`, HTTP 206, mở và nghe được (`play_test.json`, `phát thử 1 bài.png`) |

Tag đã được nhóm dữ liệu chuẩn hóa trong bộ 1.000 bài (`hope→hopeful`, `relaxing→relaxed`…). `users.json` của Khoa còn dùng mood `relaxing` → cần đổi thành `relaxed` trước khi seed User.

`is_playable` nghĩa là tại thời điểm kiểm tra API trả link stream và link trả HTTP 200/206 có dữ liệu audio; không bảo đảm bài còn mãi trên Jamendo.

## Chạy thử 50 bài mẫu — 15/12 (chỉ để kiểm tra quy trình, không đưa vào báo cáo)

| Chỉ số | Kết quả |
|---|---|
| Bài nạp vào PostgreSQL | 50 (đủ `jamendo_id`, tag, vector 26 chiều — `output/data_validation.json`) |
| Node Neo4j | Track 50 · Artist 44 · Album 50 · Genre 50 · Mood 65 · Instrument 44 |
| Quan hệ Neo4j | PERFORMED_BY 50 · IN_ALBUM 50 · HAS_GENRE 139 · HAS_MOOD 104 · FEATURES_INSTRUMENT 128 |
| Jamendo API tìm thấy | 50/50 (100%) |
| Stream phát được | 50/50 (100%) — `output/playability_summary.json` |
| Phát thử | `mtg:1018801`, HTTP 206, mở và nghe được — `output/play_test.json` |

Ghi chú cho Quỳnh/Vân: tag gốc MTG-Jamendo có nhiều từ gần nghĩa bị tách thành node riêng (`energetic`/`energic`, `synth`/`synths`/`synthesizer`/`synthetizer`, `drum`/`drums`, `film`/`filmmusic`/`filmscore`/`movie`, `relaxed`/`relaxing`, `hope`/`hopeful`, `violin`/`violons`…). Điểm Graph theo cùng tâm trạng/nhạc cụ sẽ bỏ sót các cặp này nếu không gộp. CSV kết quả không chứa client_id.

## Đã kiểm tra ngày 14/12 (trên Docker thật, máy Tuấn)

- Unit test: **22 passed** (thêm 3 test cho `play_one`).
- `docker compose up -d`: PostgreSQL 16 + Neo4j 5.26 đều `healthy`. Cổng PostgreSQL đổi sang **5433** vì máy đã có PostgreSQL riêng chiếm 5432.
- `smoke_test`: PASS cả hai DB; schema tự tạo đúng 2 bảng.
- Nạp 3 dòng thử (`tmptest:*`) → `validate_recordings` → `sync_to_neo4j --dry-run` → `sync_to_neo4j` (chạy 2 lần): ra đúng Track=3, Artist=2, Album=2, Genre=2, Mood=2, Instrument=2; lần 2 không nhân đôi node/quan hệ.
- `check_playable` (client_id giả, các dòng thử không có `jamendo_id` nên không gọi API): ghi đúng bảng `playability_checks`, CSV và thuộc tính Neo4j; thiếu client_id thật thì dừng với thông báo rõ ràng.
- `summarize_playability`, `play_one` (nhánh "chưa có bài phát được"), lệnh `pg_dump`/khôi phục và chạy lại schema trong hướng dẫn: chạy đúng.
- Jamendo `client_id` đã đăng ký và điền vào `.env`. Gọi API thật với track `1376256`: tìm thấy ("Suffused" — MikhailovMusic), stream probe HTTP 206 → phát được.
- **Dữ liệu thử đã xóa sạch** khỏi PostgreSQL và Neo4j (0 bản ghi) để Vân nạp dữ liệu thật.

## Còn phải làm (cần đầu vào từ người khác)

1. ~~Đăng ký Jamendo `client_id`~~ — xong 14/12.
2. ~~Chạy thử 50 bài~~ — xong 15/12.
3. ~~Chạy 1.000 bài~~ — xong 16/12 (validate → sync → ảnh Neo4j → check_playable → play_one).
4. Gửi thư mục `evidences/1000_bai/` cho Khoa/Thịnh trước 17/12.
5. Báo Khoa đổi mood `relaxing` → `relaxed` trong `users.json`.
6. Giữ Docker chạy để Quy/Quỳnh dùng Neo4j + link stream (18–19/12).

Không dùng unit test hay dữ liệu thử làm bằng chứng tích hợp trong báo cáo.
