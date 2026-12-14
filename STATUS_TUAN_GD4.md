# Trạng thái phần Tuấn — GD4

Cập nhật: 14/12/2026 · Hạn nộp: 17/12/2026 · Hướng dẫn chạy: [HUONG_DAN_CHAY.md](HUONG_DAN_CHAY.md)

## Hạng mục theo phân công

| Hạng mục | File | Trạng thái |
|---|---|---|
| Dựng Docker PostgreSQL + Neo4j | `docker-compose.yml`, `database/001_schema.sql` | **Đã chạy thật** trên máy Tuấn: 2 service healthy |
| Đồng bộ PostgreSQL → Neo4j | `infrastructure/sync_to_neo4j.py` | **Đã chạy thật** với dữ liệu thử; chờ dữ liệu Vân |
| Jamendo API: kiểm tra phát được + link stream | `infrastructure/check_playable.py` | Đã chạy luồng DB/CSV/Neo4j; **chưa gọi API thật** (chưa có client_id + dữ liệu) |
| Phát thử 1 bài | `infrastructure/play_one.py` | Mới thêm; chờ có bài `is_playable` |
| Ảnh đồ thị Neo4j | `cypher/show_graph.cypher` | Chưa có — cần dữ liệu thật của Vân |
| Kiểm tra dữ liệu Vân | `infrastructure/validate_recordings.py` | Đã chạy thật |
| Tổng hợp số liệu | `infrastructure/summarize_playability.py` | Đã chạy thật trên CSV thử |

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
2. Nhận dữ liệu ~1.000 bài từ Vân (bảng `recordings` theo `docs/DATA_CONTRACT.md`).
3. Chạy bước 5–9 trong `HUONG_DAN_CHAY.md`: validate → sync → ảnh Neo4j → check_playable → play_one.
4. Gửi bằng chứng cho Khoa/Thịnh (danh sách ở mục 10 của hướng dẫn).

Không dùng unit test hay dữ liệu thử làm bằng chứng tích hợp trong báo cáo.
