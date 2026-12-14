# Trạng thái phần Tuấn — GD4

Cập nhật bộ source: 14/12/2026

## Đã chuẩn bị trong repository

| Hạng mục theo phân công | File / bằng chứng cần tạo | Trạng thái source |
|---|---|---|
| Dựng Docker PostgreSQL + Neo4j | `docker-compose.yml` | Đã chuẩn bị cấu hình |
| Schema/hợp đồng PostgreSQL | `database/001_schema.sql`, `docs/DATA_CONTRACT.md` | Đã chuẩn bị |
| Kiểm tra dữ liệu Vân bàn giao | `infrastructure/validate_recordings.py` | Đã chuẩn bị |
| Kiểm tra kết nối database | `infrastructure/smoke_test.py` | Đã chuẩn bị |
| Đồng bộ PostgreSQL → Neo4j | `infrastructure/sync_to_neo4j.py` | Đã chuẩn bị |
| Jamendo API + stream probe | `infrastructure/check_playable.py` | Đã chuẩn bị |
| Tổng hợp số liệu API | `infrastructure/summarize_playability.py` | Đã chuẩn bị |
| Cypher xem và đếm đồ thị | `cypher/` | Đã chuẩn bị |
| Ảnh đồ thị Neo4j thật | Ảnh chụp từ Neo4j Browser | Chưa có; cần chạy trên máy nhóm |

## Kiểm tra đã thực hiện trong container hiện tại

- Python compilation: PASS.
- Unit tests: **19 passed**.
- CLI help của các script: PASS.
- YAML parsing của `docker-compose.yml`: PASS.

## Chưa xác nhận tích hợp thật

- Chưa xác nhận PostgreSQL/Neo4j container chạy thành công trên máy nhóm.
- Chưa chạy đồng bộ với bộ dữ liệu 1.000 bài do Vân bàn giao.
- Chưa gọi Jamendo API thật vì chưa có `client_id` và DB chứa dữ liệu nhóm.
- Chưa có CSV kết quả API thực nghiệm.
- Chưa có ảnh Neo4j Browser thật.

Các mục trên phải được cập nhật sau khi nhóm chạy thật; không dùng unit test/mock làm bằng chứng API hoặc database tích hợp.
