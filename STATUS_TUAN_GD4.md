# Trạng thái phần Tuấn — GD4

Cập nhật: 15/12/2026 · Hạn nộp: 17/12/2026 · Hướng dẫn chạy: [HUONG_DAN_CHAY.md](HUONG_DAN_CHAY.md)

## Hạng mục theo phân công

| Hạng mục | File | Trạng thái |
|---|---|---|
| Dựng Docker PostgreSQL + Neo4j | `docker-compose.yml`, `database/001_schema.sql` | **Đã chạy thật** trên máy Tuấn: 2 service healthy |
| Đồng bộ PostgreSQL → Neo4j | `infrastructure/sync_to_neo4j.py` | **Đã chạy với 50 bài thật** (15/12); chờ đủ 1.000 bài |
| Jamendo API: kiểm tra phát được + link stream | `infrastructure/check_playable.py` | **Đã gọi API thật** cho 50 bài: 50/50 tìm thấy, 50/50 phát được |
| Phát thử 1 bài | `infrastructure/play_one.py` | **Phát thành công** `mtg:1018801` "Hope on the Horizon" — J. M. Quintana Cámara (nghe được, rõ) |
| Ảnh đồ thị Neo4j | `cypher/show_graph.cypher` | Bản nháp từ 50 bài; bản chính thức chụp lại khi đủ 1.000 bài |
| Kiểm tra dữ liệu Vân | `infrastructure/validate_recordings.py` | Đã chạy thật |
| Tổng hợp số liệu | `infrastructure/summarize_playability.py` | Đã chạy thật trên CSV 50 bài |

## Kết quả chạy 50 bài mẫu — 15/12 (dữ liệu Quỳnh bàn giao, `recordings_50.sql`)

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
3. Nhận đủ ~1.000 bài, chạy lại bước 5–9 trong `HUONG_DAN_CHAY.md`: validate → sync → ảnh Neo4j → check_playable → play_one.
4. Gửi bằng chứng cho Khoa/Thịnh (danh sách ở mục 10 của hướng dẫn).

Không dùng unit test hay dữ liệu thử làm bằng chứng tích hợp trong báo cáo.
