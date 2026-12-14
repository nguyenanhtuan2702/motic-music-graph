# Evidence template — Tuấn / GD4

> Chỉ điền bằng số liệu và ảnh chụp từ lần chạy thật. Không điền số dự kiến như thể đã đo được.

## 1. Môi trường

- OS:
- Docker Desktop version:
- PostgreSQL image/version:
- Neo4j image/version:
- Python version:
- Ngày/giờ chạy:

## 2. Dữ liệu đầu vào PostgreSQL

- Tổng số recordings:
- Số recording có `jamendo_id`:
- Số recording có `feature_vector`:
- Kích thước vector:
- Tag genre/mood/instrument đã có:
- File `data_validation.json`:

## 3. Kết quả đồng bộ Neo4j

- Số recording đã đồng bộ:
- Track nodes:
- Artist nodes:
- Album nodes:
- Genre nodes:
- Mood nodes:
- Instrument nodes:
- Relationship counts:
- Ảnh Neo4j Browser:

## 4. Kết quả Jamendo API

- Số recording đã kiểm tra:
- Số ID được API tìm thấy:
- Số stream URL truy cập được:
- Tỷ lệ stream truy cập được:
- Số lỗi API / lỗi stream:
- CSV kết quả:
- JSON summary:

Công thức tỷ lệ stream truy cập được:

`playable_rate = stream_accessible / total_recordings_checked * 100%`

## 5. Nhận xét

- Nguyên nhân các ID không tìm thấy:
- Nguyên nhân stream không truy cập được:
- Hạn chế của phép probe:
- Việc cần cải thiện ở giai đoạn tiếp theo:
