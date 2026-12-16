# Hướng dẫn chạy — phần Tuấn (GD4)

Phần việc của Tuấn theo kế hoạch GD4 (hạn **17/12**):

| Việc | File | Lệnh chính |
|---|---|---|
| Dựng Docker PostgreSQL + Neo4j | `docker-compose.yml`, `database/001_schema.sql` | `docker compose up -d` |
| Đồng bộ PostgreSQL → Neo4j | `infrastructure/sync_to_neo4j.py` | `python -m infrastructure.sync_to_neo4j` |
| Kiểm tra bài phát được + lấy link stream Jamendo | `infrastructure/check_playable.py` | `python -m infrastructure.check_playable` |
| Phát thử 1 bài | `infrastructure/play_one.py` | `python -m infrastructure.play_one` |
| Ảnh đồ thị Neo4j | `cypher/show_graph.cypher` | Chạy trong Neo4j Browser |

Script phụ trợ: `smoke_test.py` (kiểm tra kết nối), `validate_recordings.py` (kiểm tra dữ liệu Vân nạp), `summarize_playability.py` (ra số liệu báo cáo).

Mọi lệnh bên dưới chạy trong **PowerShell**, tại thư mục gốc của repo (`D:\motic-music-graph`).

---

## 0. Cần cài trước

- Docker Desktop (đang chạy).
- Python 3.11+ (`py -3 --version`).
- Jamendo `client_id` miễn phí: đăng ký tại https://devportal.jamendo.com → tạo app → copy **Client ID**.

## 1. Tạo file `.env` (làm 1 lần)

```powershell
Copy-Item .env.example .env
notepad .env
```

Sửa trong `.env`:

- `POSTGRES_PASSWORD`, `NEO4J_PASSWORD`: mật khẩu local bất kỳ (Neo4j yêu cầu **≥ 8 ký tự**).
- `JAMENDO_CLIENT_ID`: client_id vừa đăng ký.
- `POSTGRES_PORT=5433` **nếu máy đã cài sẵn PostgreSQL** (cổng 5432 bị chiếm → Docker báo lỗi `ports are not available ... 5432`). Kiểm tra bằng:

```powershell
Get-NetTCPConnection -LocalPort 5432 -State Listen -ErrorAction SilentlyContinue
```

Có kết quả → đặt `POSTGRES_PORT=5433`.

> Không commit `.env` (đã có trong `.gitignore`).

## 2. Bật Docker

```powershell
docker compose up -d
docker compose ps
```

Đợi khoảng 30 giây đến khi cả `postgres` và `neo4j` hiện `(healthy)`. Chụp màn hình kết quả `docker compose ps` làm bằng chứng.

- Neo4j Browser: http://localhost:7474 (đăng nhập `neo4j` / mật khẩu trong `.env`).
- PostgreSQL: `127.0.0.1`, cổng theo `POSTGRES_PORT`, DB `music_graph`, user `music_user`.

Bảng `recordings` và `playability_checks` được tạo tự động ở lần chạy đầu (từ `database/001_schema.sql`).

## 3. Cài môi trường Python (làm 1 lần)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Nếu PowerShell chặn `Activate.ps1`:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Những lần sau chỉ cần `.\.venv\Scripts\Activate.ps1`.

## 4. Kiểm tra kết nối

```powershell
python -m infrastructure.smoke_test
```

Kết quả đúng: `SMOKE TEST PASS: cả PostgreSQL và Neo4j đều truy cập được`.

## 5. Chờ / nhận dữ liệu từ Vân

Vân nạp ~1.000 bài vào bảng `public.recordings` theo đúng cột trong [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md):

- `recording_id = 'mtg:' + track_id`, `jamendo_id = track_id` (số nguyên, **không** tra theo tên bài).
- Tag tách thành 3 mảng `genres`, `moods`, `instruments` (bỏ tiền tố `genre---`, `mood/theme---`, `instrument---`).

Vì Docker chỉ mở cổng trên máy local, nếu Vân nạp trên máy Vân thì chuyển dữ liệu sang máy Tuấn bằng file dump:

```powershell
# Máy Vân: xuất dữ liệu
docker compose exec -T postgres pg_dump -U music_user -d music_graph --data-only -t public.recordings -f /tmp/recordings.sql
docker compose cp postgres:/tmp/recordings.sql .\recordings.sql
```

```powershell
# Máy Tuấn: nạp dữ liệu (bảng phải đang trống)
docker compose cp .\recordings.sql postgres:/tmp/recordings.sql
docker compose exec -T postgres psql -U music_user -d music_graph -v ON_ERROR_STOP=1 -f /tmp/recordings.sql
```

(Hoặc Vân đẩy script loader lên Git và Tuấn chạy trên máy mình.)

Kiểm tra dữ liệu vừa nạp:

```powershell
python -m infrastructure.validate_recordings
```

Xem `output/data_validation.json`: tổng số bài (~1.000), số bài thiếu `jamendo_id`, độ phủ `feature_vector`, số chiều vector. Thiếu gì thì báo Vân, **không tự điền**.

## 6. Đồng bộ PostgreSQL → Neo4j

```powershell
python -m infrastructure.sync_to_neo4j --limit 50 --dry-run   # chỉ kiểm tra, không ghi
python -m infrastructure.sync_to_neo4j --limit 50             # thử 50 bài
python -m infrastructure.sync_to_neo4j                        # toàn bộ
```

Cuối log có dòng `Tổng node Neo4j: Track=..., Artist=..., Album=..., Genre=..., Mood=..., Instrument=...` → ghi lại số này cho báo cáo. Chạy lại nhiều lần vẫn an toàn (dùng `MERGE`, không nhân đôi node).

Đồ thị tạo ra:

```
(Track)-[:PERFORMED_BY]->(Artist)
(Track)-[:IN_ALBUM]->(Album)
(Track)-[:HAS_GENRE]->(Genre)
(Track)-[:HAS_MOOD]->(Mood)
(Track)-[:FEATURES_INSTRUMENT]->(Instrument)
```

Quỳnh viết truy vấn Graph dựa trên các nhãn/quan hệ này.

## 7. Chụp ảnh đồ thị Neo4j

1. Mở http://localhost:7474, đăng nhập.
2. Dán nội dung `cypher/show_graph.cypher` vào ô lệnh → Ctrl+Enter.
3. Chọn chế độ Graph, kéo các node cho dễ nhìn, chụp màn hình.
4. Chạy từng truy vấn trong `cypher/summary.cypher` để lấy số node / quan hệ, chụp lại.

## 8. Kiểm tra bài phát được trên Jamendo

```powershell
python -m infrastructure.check_playable --limit 50        # thử 50 bài trước
python -m infrastructure.check_playable --only-unchecked  # phần còn lại
```

- Script gọi `GET /v3.0/tracks/?id=<jamendo_id>`, lấy trường `audio` làm link stream, rồi tải thử 1 byte để xác nhận stream còn hoạt động.
- Kết quả lưu vào bảng `playability_checks`, file `output/playability_results_<thời gian>.csv`, và thuộc tính `is_playable`, `stream_url` trên node `Track` trong Neo4j.
- 1.000 bài × 0,5 giây nghỉ ≈ 10–15 phút.

Tổng hợp số liệu báo cáo (thay tên file bằng file CSV vừa sinh ra):

```powershell
Get-ChildItem output\playability_results_*.csv
python -m infrastructure.summarize_playability output\playability_results_YYYYMMDD_HHMMSS.csv
```

→ in ra "API tìm thấy X/N" và "Stream truy cập được Y/N", lưu `output/playability_summary.json`. Nếu tạo CSV nhiều lần (50 bài rồi phần còn lại), lấy số tổng trực tiếp từ DB:

```powershell
docker compose exec -T postgres psql -U music_user -d music_graph -c "SELECT count(*) AS tong, count(*) FILTER (WHERE api_found) AS api_thay, count(*) FILTER (WHERE is_playable) AS phat_duoc FROM playability_checks"
```

## 9. Phát thử 1 bài

```powershell
python -m infrastructure.play_one            # bài playable đầu tiên
python -m infrastructure.play_one --random   # chọn ngẫu nhiên
python -m infrastructure.play_one --recording-id mtg:1376256
```

Script kiểm tra lại stream rồi mở bài trong trình duyệt để nghe. Chụp màn hình trình duyệt đang phát + log terminal. Kết quả ghi vào `output/play_test.json`.

## 10. Gửi bằng chứng cho Khoa / Thịnh (trước 17/12)

- [ ] Ảnh `docker compose ps` (2 service healthy)
- [ ] `output/data_validation.json`
- [ ] Log chạy `sync_to_neo4j` toàn bộ (dòng tổng số node)
- [ ] Ảnh đồ thị Neo4j + ảnh số liệu `summary.cypher`
- [ ] `playability_results_*.csv` + `playability_summary.json` (số bài phát được / tổng)
- [ ] Ảnh / log phát thử 1 bài (`play_test.json`)

Kiểm tra lại trước khi gửi: không có mật khẩu / client_id trong ảnh và file.

---

## 11. Chạy lại với bộ 1.000 bài (thay bộ 50 bài mẫu)

File bàn giao nằm trong `data/gd4_recordings_1000/` (xem `GD4_DATA_HANDOFF.md` của Vân/Quỳnh). Bộ 1.000 bài **chứa lại cả 50 bài cũ** và **đã chuẩn hóa tag** (`energic→energetic`, `hope→hopeful`, `relaxing→relaxed`…), nên phải xóa dữ liệu cũ ở **cả PostgreSQL và Neo4j** trước khi nạp: nạp chồng sẽ lỗi trùng `recording_id`, còn Neo4j sẽ sót các node tag cũ.

**a. Bật Docker, lưu bằng chứng bản 50 bài**

```powershell
docker compose up -d
.\.venv\Scripts\Activate.ps1
python -m infrastructure.smoke_test
New-Item -ItemType Directory -Force evidences\50_bai, evidences\1000_bai
Copy-Item output\*.json, output\playability_results_*.csv evidences\50_bai\
```

**b. Xóa dữ liệu 50 bài cũ** (bản 50 bài vẫn khôi phục được từ `recordings_50.sql`)

```powershell
docker compose exec -T postgres psql -U music_user -d music_graph -c "TRUNCATE public.recordings CASCADE;"
python -c "from infrastructure.common import get_neo4j_driver as g; d=g(); d.execute_query('MATCH (n) DETACH DELETE n'); d.close(); print('Da xoa do thi Neo4j')"
```

`CASCADE` xóa luôn bảng `playability_checks`. Lệnh Neo4j xóa toàn bộ node (kể cả `User` nếu Khoa đã seed — Khoa chạy lại seed sau bước e).

**c. Nạp 1.000 bài**

```powershell
docker compose cp .\data\gd4_recordings_1000\recordings_1000.sql postgres:/tmp/recordings_1000.sql
docker compose exec -T postgres psql -U music_user -d music_graph -v ON_ERROR_STOP=1 -f /tmp/recordings_1000.sql
docker compose exec -T postgres psql -U music_user -d music_graph -c "SELECT COUNT(*) AS total, COUNT(jamendo_id) AS has_id, COUNT(feature_vector) AS has_vector FROM public.recordings;"
python -m infrastructure.validate_recordings --fail-on-missing-jamendo-id
```

Mong đợi `1000 | 1000 | 1000` và validator PASS.

**d. Đồng bộ sang Neo4j**

```powershell
python -m infrastructure.sync_to_neo4j --dry-run
python -m infrastructure.sync_to_neo4j
```

Mong đợi `Track=1000`. Chụp dòng tổng kết cuối log.

**e. Ảnh Neo4j** — giống mục 7. Với 1.000 bài, truy vấn "các bài chung thể loại/tâm trạng" phải thêm `LIMIT` để ảnh còn đọc được:

```cypher
MATCH (t1:Track {recording_id:'mtg:1018801'})-[r1:HAS_GENRE|HAS_MOOD]->(x)<-[r2:HAS_GENRE|HAS_MOOD]-(t2:Track)
RETURN t1, r1, x, r2, t2 LIMIT 30;
```

**f. Kiểm tra Jamendo cho 1.000 bài** (~15–25 phút, để máy chạy, không tắt terminal)

```powershell
python -m infrastructure.check_playable
python -m infrastructure.summarize_playability (Get-ChildItem output\playability_results_*.csv | Sort-Object LastWriteTime | Select-Object -Last 1).FullName
```

Nếu bị ngắt giữa chừng, chạy tiếp phần còn lại bằng `python -m infrastructure.check_playable --only-unchecked`, rồi lấy số tổng bằng lệnh SQL ở mục 8.

**g. Phát thử + gom bằng chứng**

```powershell
python -m infrastructure.play_one --random
Copy-Item output\*.json, output\playability_results_*.csv evidences\1000_bai\
```

Ảnh chụp mới lưu vào `evidences\1000_bai\`. Sau đó chạy `cypher/summary.cypher` (cả 3 truy vấn) và chụp lại số liệu.

---

## Lệnh hay dùng

```powershell
docker compose stop          # tắt (giữ dữ liệu)
docker compose start         # bật lại
docker compose logs neo4j    # xem log
pytest -q                    # chạy unit test
```

> **Không** chạy `docker compose down -v` khi đã có dữ liệu nhóm: lệnh này xóa luôn volume dữ liệu.

## Lỗi thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| `ports are not available ... 5432` | Máy có PostgreSQL riêng → đặt `POSTGRES_PORT=5433` trong `.env`, chạy lại `docker compose up -d` |
| `password authentication failed for user "music_user"` | Script đang nối nhầm vào PostgreSQL cài sẵn trên máy (cổng 5432) → xem dòng trên |
| `Set POSTGRES_PASSWORD in .env` | Chưa tạo `.env` hoặc thiếu mật khẩu |
| Neo4j báo sai mật khẩu sau khi sửa `.env` | Neo4j giữ mật khẩu cũ trong volume; đổi lại mật khẩu cũ, hoặc (khi chưa có dữ liệu) `docker compose down -v` rồi `up -d` |
| `Thiếu JAMENDO_CLIENT_ID` | Điền client_id vào `.env` |
| Jamendo 401/403 | client_id sai hoặc app chưa được kích hoạt |
| `track_not_found` | `jamendo_id` không phải ID gốc của MTG-Jamendo, hoặc bài đã bị gỡ khỏi Jamendo (đây cũng là kết quả hợp lệ để báo cáo) |
| `missing_jamendo_id` | Vân chưa điền cột `jamendo_id` |
| Đồ thị không có Genre/Mood | Vân chưa tách tag vào 3 mảng `genres/moods/instruments` |
| `relation "recordings" does not exist` | Volume tạo trước khi có schema → chạy `docker compose exec -T postgres psql -U music_user -d music_graph -f /docker-entrypoint-initdb.d/001_schema.sql` |

Chi tiết hơn (tiếng Anh): [docs/TUAN_HANDOFF.md](docs/TUAN_HANDOFF.md).
