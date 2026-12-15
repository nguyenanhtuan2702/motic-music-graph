# GD4 - Bộ dữ liệu 50 bài mẫu

Thư mục này chứa bộ dữ liệu 50 bài MTG-Jamendo đã xử lý để bàn giao cho nhóm.

## Các file

### `recordings_50_ready.csv`

CSV cuối theo contract tại [`docs/DATA_CONTRACT.md`](../../docs/DATA_CONTRACT.md).

File có đúng 12 cột:

```text
recording_id,jamendo_id,title,artist_id,artist_name,album_id,album_name,genres,moods,instruments,feature_vector,source_path
```

Đã kiểm tra:

- 50 dòng dữ liệu.
- `recording_id` duy nhất, dạng `mtg:<ID>`.
- `jamendo_id` là ID gốc dạng số dương, không trùng.
- Tag đã tách thành `genres`, `moods`, `instruments`.
- 50/50 bài có đủ ba nhóm tag.
- 50/50 bài có `feature_vector` 26 chiều.
- Vector không chứa giá trị rỗng, `NaN` hoặc `Infinity`.

### `recordings_50.sql`

Data-only dump được xuất trực tiếp từ bảng PostgreSQL `public.recordings` sau khi
nạp thành công 50 bài. File này dùng để chuyển dữ liệu sang PostgreSQL trên máy
Tuấn; không chứa mật khẩu, file `.env`, audio hoặc dữ liệu Neo4j.

## Cách nạp dump vào PostgreSQL trên máy khác

Các lệnh dưới đây chạy tại thư mục gốc repo, nơi có `docker-compose.yml`.

### 1. Bật PostgreSQL

```powershell
docker compose up -d postgres
docker compose ps
```

Chờ service `postgres` có trạng thái `healthy`.

### 2. Kiểm tra bảng đích

```powershell
docker compose exec -T postgres psql `
  -U music_user `
  -d music_graph `
  -c "SELECT COUNT(*) AS total FROM public.recordings;"
```

Bảng `public.recordings` phải đang trống trước khi nạp dump. Nếu kết quả khác
`0`, không nạp tiếp để tránh lỗi trùng `recording_id`.

### 3. Chép dump vào container

```powershell
docker compose cp `
  .\data\gd4_recordings_50\recordings_50.sql `
  postgres:/tmp/recordings_50.sql
```

### 4. Nạp dữ liệu

```powershell
docker compose exec -T postgres psql `
  -U music_user `
  -d music_graph `
  -v ON_ERROR_STOP=1 `
  -f /tmp/recordings_50.sql
```

### 5. Kiểm tra sau khi nạp

```powershell
docker compose exec -T postgres psql `
  -U music_user `
  -d music_graph `
  -c "SELECT COUNT(*) AS total, COUNT(jamendo_id) AS has_id, COUNT(feature_vector) AS has_vector FROM public.recordings;"
```

Kết quả mong đợi:

```text
total | has_id | has_vector
------+--------+------------
50    | 50     | 50
```

Không cần nạp audio vào PostgreSQL. Không chạy `docker compose down -v` khi đã
có dữ liệu nhóm vì lệnh đó xóa volume PostgreSQL.
