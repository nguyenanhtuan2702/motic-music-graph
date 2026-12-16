# GD4 data handoff

## Phạm vi

Bộ dữ liệu này phục vụ giai đoạn GD4:

- lấy và làm sạch metadata MTG-Jamendo;
- chọn 1.000 bài;
- tạo vector đặc trưng;
- nạp dữ liệu vào PostgreSQL;
- kiểm tra thử 50 bài với Audius và ghi số liệu.

Đồng bộ PostgreSQL sang Neo4j thuộc bước hạ tầng riêng và không nằm trong
gói dữ liệu này.

## Sản phẩm chính

- `recordings.parquet`: 1.000 bản ghi metadata/tag theo contract.
- `features.npy`: ma trận `float64` kích thước `(1000, 26)`.
- `data_summary.json`: số dòng, kích thước vector và độ phủ tag.

File hỗ trợ tích hợp:

- `recordings_1000_ready.csv`: file loader PostgreSQL, đúng 12 cột.
- `recordings_1000.sql`: dump dữ liệu `public.recordings` sau khi nạp.

`features.npy` có cùng thứ tự hàng với `recordings.parquet`; dùng
`recording_id` để giữ mapping.

## Kiểm tra đã chạy

- CSV/Parquet: 1.000 dòng.
- `jamendo_id`: số nguyên dương, không trùng.
- `genres`, `moods`, `instruments`: đủ 1.000/1.000.
- Vector: đủ 1.000/1.000, 26 chiều, không có NaN/Infinity.
- PostgreSQL `public.recordings`: 1.000 dòng, đối chiếu khớp CSV.
- Validator: PASS.
- Unit tests: `28 passed`.

## Chuẩn hóa tag

```text
energic -> energetic
synth/synths/synthesizers/synthetizer -> synthesizer
drums -> drum
filmmusic/filmscore/movie -> film
relaxing -> relaxed
hope -> hopeful
violon/violons/violins -> violin
```

Các giá trị trùng trong cùng một mảng tag đã được gộp. Có 228 ô tag được
chuẩn hóa; báo cáo chi tiết nằm ở
`van/output/tag_normalization_1000_summary.json`.

## Quy tắc Git và Drive

### Link Drive chứa 4 file dữ liệu

[GD4 recordings 1000 - Drive](https://drive.google.com/drive/folders/1UsMnvrAdVPvvn97jAyIZeZiuGyNDqnUF?usp=sharing)

Trong thư mục Drive có:

- `recordings.parquet`
- `features.npy`
- `recordings_1000_ready.csv`
- `recordings_1000.sql`

Có thể giữ/push lên Git:

- file này;
- `README.md`;
- `data_summary.json`;

Upload lên Drive, không commit Git:

- `recordings.parquet`;
- `features.npy`;
- `recordings_1000_ready.csv`;
- `recordings_1000.sql`;
- các file summary/status trong `van/output/`.

Không commit `.env`, client ID, mật khẩu hoặc file audio.

## Hướng dẫn sử dụng

### Đọc Parquet và NumPy

Đặt `recordings.parquet` và `features.npy` cùng thư mục. Hàng thứ `i` trong
NumPy tương ứng với hàng thứ `i` trong Parquet; dùng `recording_id` để kiểm tra
mapping, không tự sắp xếp riêng một file.

```powershell
python -c "import pandas as pd, numpy as np; r=pd.read_parquet('recordings.parquet'); x=np.load('features.npy'); print(r.shape, x.shape); print(r[['recording_id','jamendo_id']].head())"
```

Kết quả mong đợi: Parquet có `1000` dòng và NumPy có kích thước `(1000, 26)`.

### Nạp bằng file dump PostgreSQL

Cách này cần PostgreSQL đã có schema `public.recordings`. Từ thư mục gốc
repo, đặt file SQL tại `data/gd4_recordings_1000/recordings_1000.sql`, sau đó:

```powershell
docker compose up -d postgres
docker compose exec -T postgres psql `
  -U music_user -d music_graph `
  -c "SELECT COUNT(*) AS total FROM public.recordings;"

docker compose cp `
  .\data\gd4_recordings_1000\recordings_1000.sql `
  postgres:/tmp/recordings_1000.sql

docker compose exec -T postgres psql `
  -U music_user -d music_graph `
  -v ON_ERROR_STOP=1 `
  -f /tmp/recordings_1000.sql
```

Chỉ nạp dump khi bảng đích đang trống hoặc người phụ trách database đã xử lý
catalog cũ; không nạp chồng vì sẽ trùng `recording_id`.

Kiểm tra sau khi nạp:

```powershell
docker compose exec -T postgres psql `
  -U music_user -d music_graph `
  -c "SELECT COUNT(*) AS total, COUNT(jamendo_id) AS has_id, COUNT(feature_vector) AS has_vector FROM public.recordings;"
```

Kết quả mong đợi là `1000 | 1000 | 1000`. Có thể chạy thêm:

```powershell
python -m infrastructure.validate_recordings --fail-on-missing-jamendo-id
```

### Nạp bằng CSV

Nếu không dùng dump SQL, dùng `recordings_1000_ready.csv` thay thế. Không nạp
cả CSV và SQL cùng lúc:

```powershell
docker compose cp `
  .\data\gd4_recordings_1000\recordings_1000_ready.csv `
  postgres:/tmp/recordings_1000_ready.csv

docker compose exec -T postgres psql `
  -U music_user -d music_graph -v ON_ERROR_STOP=1 `
  -c "\copy public.recordings(recording_id,jamendo_id,title,artist_id,artist_name,album_id,album_name,genres,moods,instruments,feature_vector,source_path) FROM '/tmp/recordings_1000_ready.csv' WITH (FORMAT csv, HEADER true)"
```

Việc nạp PostgreSQL không tự động đồng bộ sang Neo4j; bước đó do phần hạ tầng
thực hiện riêng.
