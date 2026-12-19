# GD4 – Bàn giao phần Graph

Trạng thái: 19/12/2026. Phần Graph viết xong và chạy được trên Neo4j local với catalog 1.000 bài và 5 user mẫu. Đã quét α từ 0 đến 1 với `hybrid.py` của Quy (xem mục 7). Chưa có đánh giá "hợp / không hợp", nên chưa kết luận α nào tốt hơn; việc đó cần buổi đánh dấu chung của nhóm (20/12).

## 1. Phạm vi

Phần Graph tính **điểm Graph (0–1) và câu lý do** cho từng bài ứng viên của một user, bằng cách đi trên đồ thị Neo4j.

## 2. File

| File | Vai trò |
|---|---|
| `recommender/graph.py` | Hàm `graph_scores`, hàm `top_k`, và lệnh in Top-10 Graph (`python -m recommender.graph`). |
| `cypher/graph_score.cypher` | 5 truy vấn mẫu cho Neo4j Browser, gồm một truy vấn tính **đủ** điểm Graph bằng Cypher thuần (nghệ sĩ, thể loại, tâm trạng, nhạc cụ, PREFERS và Min–Max) và một truy vấn vẽ đường đi để chụp ảnh. |
| `infrastructure/load_playability_csv.py` | Nạp cờ `is_playable` từ CSV của Tuấn vào Neo4j, để khỏi gọi lại Jamendo. |
| `evaluation/alpha_sweep.py` | Thử nhiều giá trị α cho Hybrid của Quy và so sánh Top-10 (chỉ đọc, không ghi vào DB). |
| `tests/test_graph.py` | 25 test dùng dữ liệu giả, không cần Neo4j. |

## 3. Đồ thị được dùng

Đồ thị do Tuấn đồng bộ (`infrastructure/sync_to_neo4j.py`) và Khoa seed user (`evaluation/seed_users_to_neo4j.py`):

- `(Track)-[:PERFORMED_BY]->(Artist)`, `(Track)-[:IN_ALBUM]->(Album)`
- `(Track)-[:HAS_GENRE]->(Genre)`, `(Track)-[:HAS_MOOD]->(Mood)`, `(Track)-[:FEATURES_INSTRUMENT]->(Instrument)`
- `(User)-[:LIKED {weight}]->(Track)`, `(User)-[:PREFERS]->(Genre|Mood|Instrument)`
- `Track.is_playable`, `Track.stream_url` (cổng phát nhạc).

Graph dùng `:Track`, không dùng `:Recording`. Quan hệ `IN_ALBUM` chưa được dùng làm tín hiệu.

## 4. Cách tính điểm

Công thức theo báo cáo GĐ3 (mục VI.3.3):

`GraphScore(u, r) = Σ w(p)` trên mọi đường đi p từ user tới ứng viên r, với `w(p) = Π w(quan hệ) × λ^(độ dài p − 1)`, `λ = 0,5`. Sau đó `GraphNorm` = Min–Max của GraphScore trên tập ứng viên của user.

Với mỗi user, ứng viên là mọi `Track` **phát được** (`is_playable = true`) và **chưa được user LIKE**. Các loại đường đi:

| Đường đi | Cạnh | Trọng số loại liên kết |
|---|---|---|
| Cùng nghệ sĩ: User → LIKED → Track → PERFORMED_BY → Artist ← PERFORMED_BY ← ứng viên | 3 | `artist` = 1,0 |
| Cùng thể loại: như trên qua HAS_GENRE | 3 | `genre` = 0,6 |
| Cùng tâm trạng: như trên qua HAS_MOOD | 3 | `mood` = 0,5 |
| Cùng nhạc cụ: như trên qua FEATURES_INSTRUMENT | 3 | `instrument` = 0,3 |
| Gu khai báo: User → PREFERS → Genre/Mood/Instrument ← ứng viên | 2 | trọng số tag × trọng số PREFERS |
| Nghệ sĩ yêu thích: User → PREFERS → Artist ← PERFORMED_BY ← ứng viên | 2 | `artist` = 1,0 × trọng số PREFERS |

- Mỗi đường qua một bài LIKE cho `w = trọng_số_LIKE × trọng_số_loại × λ²` (λ² = 0,25). Mỗi đường PREFERS cho `w = trọng_số_PREFERS × trọng_số_loại × λ¹` (λ¹ = 0,5).
- **Cách hiểu `Π w(quan hệ)`:** bảng VI.3.3 gán trọng số cho *loại liên kết trên đường đi* ("Cùng thể loại (HAS_CONCEPT – Genre)" = 0,6). "Cùng thể loại" là cả cặp cạnh Track → Genre ← Track, nên trọng số loại được nhân **một lần** mỗi đường đi. Các cạnh còn lại mang trọng số hành vi: LIKED = 1,0 (bảng VI.1), PREFERS = 1,0 (bảng VI.3.3). Vì vậy đường LIKE cho `1,0 × 0,6 × 0,25`, không phải `1,0 × 0,6 × 0,6 × 0,25`. Báo cáo GĐ4 nên ghi rõ cách hiểu này.
- Trọng số LIKE đọc từ `LIKED.weight`, trọng số PREFERS đọc từ `PREFERS.weight`. Nếu cạnh không có thuộc tính này thì lấy 1,0. Dữ liệu hiện tại: mọi LIKED có weight = 1,0; PREFERS chưa có weight.
- Nhiều đường cùng tới một ứng viên thì **cộng lại**; một tag trùng với nhiều bài LIKE cho nhiều đường.
- Điểm thô là tổng `w(p)`, làm tròn 9 chữ số thập phân để các bài có cùng bộ đường đi bằng điểm nhau thật sự (cộng số thực theo thứ tự khác nhau có thể ra `2.4750000000000005` và `2.475`). **Min–Max:** `score = (raw − min) / (max − min)`; nếu mọi điểm bằng nhau thì tất cả bằng 0.
- Với dữ liệu hiện tại, điểm thô thấp nhất của cả 5 user đều bằng 0, nên Min–Max cho kết quả **giống hệt** cách chia cho điểm cao nhất.
- **Lý do (VI.3.6):** mỗi bài lấy tối đa 2 nút chung, xếp theo **một đường đi nặng nhất** qua nút đó (không cộng dồn các đường qua cùng nút). Báo cáo không nói cách chọn khi hòa, nên khi hòa thì ưu tiên loại liên kết có trọng số lớn hơn theo bảng VI.3.3 (nghệ sĩ > thể loại > tâm trạng > nhạc cụ), rồi tổng đóng góp của nút, rồi tên. Cách chọn lý do không ảnh hưởng điểm. Câu lý do nêu các bài LIKE dẫn tới nút chung đó (trọng số LIKE lớn trước, rồi theo tên không phân biệt hoa thường):
  - 1 bài: `Cùng thể loại «rock» với bài «Schrei (Single Edit)»`
  - 2 bài: `Cùng nghệ sĩ «X» với bài «A» và «B»`
  - từ 3 bài: `Cùng thể loại «indie» với 3 bài bạn thích (ví dụ «bread and jam», «Good Morning»)`
  - nhạc cụ, theo mẫu VI.3.3: `Cũng có tiếng «piano» như bài «X»`
  - tag chỉ đến từ `PREFERS`: `Hợp thể loại «jazz» bạn yêu thích`; nghệ sĩ chỉ đến từ `PREFERS`: `Của nghệ sĩ «Y» bạn yêu thích`.
  - nút có **cả** đường `PREFERS` lẫn đường qua bài LIKE: câu nêu cả hai, vế của đường nặng hơn đứng trước (hòa thì `PREFERS` trước vì đường ngắn hơn). Với dữ liệu hiện tại (mọi LIKE nặng 1,0) đường `PREFERS` luôn nặng hơn, ví dụ user_001: `Hợp thể loại «alternative» bạn yêu thích, cùng thể loại với 3 bài bạn thích (ví dụ «bread and jam», «Let Me Down»)`. Nhạc cụ: `Hợp nhạc cụ «piano» bạn yêu thích, cũng có trong bài «X»`. Nếu đường LIKE nặng hơn: `Cùng thể loại «rock» với bài «X», cũng là thể loại bạn yêu thích`.
  - Lý do: VI.3.6 chọn lý do theo **đường đi** nặng nhất. Bản trước chỉ nêu các bài LIKE dù đường quyết định là đường `PREFERS` (0,30 so với 0,15), nên câu chữ không khớp đường đi đã chọn. Sửa ngày 18/12; điểm và thứ hạng không đổi (đã đối chiếu Top-10 Graph, Top-10 Hybrid α = 0,6 và điểm thô của cả 5 user trước/sau).

Cypher chỉ duyệt đồ thị và trả về các đường đi làm bằng chứng; Python cộng điểm, chuẩn hóa và dựng câu lý do. Trọng số trong báo cáo là "giá trị khởi đầu, sẽ được hiệu chỉnh bằng thực nghiệm" (mục VI.3.8); phần Graph **chưa chạy thử các bộ trọng số khác**.

## 5. Giao diện cho Hybrid

```python
from infrastructure.common import get_neo4j_driver
from recommender.graph import graph_scores, top_k

with get_neo4j_driver() as driver:
    with driver.session() as session:
        scores = graph_scores(session, "user_001")
```

`scores[recording_id]` là từ điển gồm `score` (0–1, dùng làm `GraphNorm`), `raw`, `has_graph_path` (có ít nhất một đường đi hay không), `reasons` (danh sách câu), `title`, `artist_name`, `artist_key`.

Tham số: `weights=None` (trọng số loại liên kết), `decay=0.5` (λ), `prefer_weight=1.0`, `require_playable=True`, `max_reasons=2`.

`scores` gồm **mọi** ứng viên, kể cả bài điểm 0. `top_k(scores, k=10, max_per_artist=2)` là hàm tiện ích lấy Top-k theo điểm Graph với giới hạn bài mỗi nghệ sĩ; Hybrid có thể tự làm việc này.

Thống nhất với Quy: Cosine và Graph đều chuẩn hóa Min–Max theo user trên tập ứng viên chung; α là tham số của hàm Hybrid, mặc định 0,6. Hybrid lấy `score` để tính điểm, `has_graph_path` và `reasons` để chọn câu lý do. Mọi bài dùng chung công thức α × CosineNorm + (1 − α) × GraphNorm (PR #13).

## 6. Cách chạy lại

Cần Docker đang chạy, PostgreSQL và Neo4j đã có dữ liệu theo `HUONG_DAN_CHAY.md` và `data/gd4_recordings_1000/GD4_DATA_HANDOFF.md`.

```powershell
python -m infrastructure.sync_to_neo4j
python -m evaluation.seed_users_to_neo4j --apply
python -m infrastructure.load_playability_csv
python -m recommender.graph
python -m recommender.hybrid --alpha 0.6
python -m evaluation.alpha_sweep --alphas 0 0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8 0.9 1
python -m pytest -q
```

`alpha_sweep` có thêm `--user user_001` (một user) và `--csv đường_dẫn` (ghi Top-10 của mọi α ra CSV).

- `load_playability_csv` chỉ ghi vào **Neo4j**, không ghi bảng `playability_checks` của PostgreSQL. Lệnh `infrastructure.play_one` đọc bảng PostgreSQL đó nên cần chạy `infrastructure.check_playable` nếu muốn dùng.
- `python -m recommender.graph --user user_001` chỉ in một user; `--no-playable-gate` bỏ lọc phát được.

## 7. Kết quả đã chạy

Chạy ngày 18/12 trên Neo4j local: 1.000 Track, 5 User, 23 LIKED, `is_playable` = 1.000/1.000 theo snapshot 16/12 của Tuấn.

| User | Ứng viên | Điểm Graph > 0 | Điểm Graph = 1,0 |
|---|---:|---:|---:|
| user_001 | 996 | 714 | 4 |
| user_002 | 995 | 617 | 1 |
| user_003 | 996 | 870 | 2 |
| user_004 | 995 | 790 | 1 |
| user_005 | 995 | 888 | 3 |

- `python -m pytest -q`: 54 passed (toàn dự án, chạy lại 19/12 trên `main` sau PR #13).
- Truy vấn số 4 trong `cypher/graph_score.cypher` (tính điểm bằng Cypher thuần) cho điểm thô và điểm chuẩn hóa khớp `graph.py` ở cả 5 user (995–996 ứng viên mỗi user, 0 chỗ lệch), Top-10 giống hệt.
- Với user chỉ thích theo mood/nhạc cụ (user_003, user_004), điểm Graph vẫn có giá trị vì đi qua mood và nhạc cụ.

### Quét α

Chạy `python -m evaluation.alpha_sweep --alphas 0 0.2 0.4 0.6 0.8 1` ngày 18/12 trên 5 user, đúng các mức α mà báo cáo GĐ3 (mục VI.3.8) đề ra. Bảng dưới là số bài (trên 10) của Top-10 Hybrid trùng với Top-10 Graph-only (α = 0), Cosine-only (α = 1) và Hybrid mặc định (α = 0,6). Thứ tự số trong ô: user_001 / user_002 / user_003 / user_004 / user_005.

| α | Trùng Graph-only | Trùng Cosine-only | Trùng α = 0,6 |
|---:|---|---|---|
| 0 (Graph-only) | 10 / 10 / 10 / 10 / 10 | 0 / 0 / 0 / 0 / 0 | 7 / 7 / 8 / 6 / 6 |
| 0,2 | 9 / 10 / 9 / 9 / 7 | 1 / 0 / 0 / 0 / 0 | 8 / 7 / 9 / 7 / 9 |
| 0,4 | 8 / 9 / 8 / 7 / 6 | 1 / 0 / 0 / 0 / 0 | 9 / 8 / 10 / 9 / 10 |
| **0,6 (mặc định)** | 7 / 7 / 8 / 6 / 6 | 2 / 0 / 0 / 0 / 0 | 10 / 10 / 10 / 10 / 10 |
| 0,8 | 4 / 7 / 8 / 3 / 5 | 3 / 0 / 0 / 0 / 0 | 7 / 10 / 9 / 7 / 8 |
| 1 (Cosine-only) | 0 / 0 / 0 / 0 / 0 | 10 / 10 / 10 / 10 / 10 | 2 / 0 / 0 / 0 / 0 |
| *0,9 (thêm)* | 2 / 5 / 7 / 0 / 2 | 3 / 1 / 0 / 4 / 3 | 5 / 8 / 8 / 3 / 5 |

- Top-10 của Cosine-only và Graph-only **không trùng bài nào** ở cả 5 user.
- Từ α = 0 đến α = 0,8, Top-10 Hybrid trùng Cosine-only nhiều nhất 3/10 (chỉ user_001); 4 user còn lại trùng 0/10. Hai user thích theo âm thanh (user_003, user_004) cũng trùng 0/10, nên với α trong khoảng 0,2–0,8 mà F23 cho phép, Hybrid gần như chỉ xếp theo Graph.
- Cosine chỉ kéo bài mới vào rõ rệt ở α = 0,9 (dòng thêm, ngoài các mức của báo cáo GĐ3). α = 0,7 đổi 0–2 bài so với α = 0,6.
- Lý do Hybrid nghiêng về Graph: điểm Cosine thô của các ứng viên sát nhau (trung vị 0,89–0,96; sau Min–Max trung vị vẫn 0,73–0,94), nên Cosine gần như không phân biệt được bài nào hơn bài nào. Điểm Graph thì trải rộng (trung vị 0,05–0,14, các bài đầu bảng bằng 1,0), nên chênh lệch Graph quyết định thứ hạng.
- **Đã thử và bỏ quy tắc VI.3.4** (bài không có đường đi thì chỉ dùng CosineNorm). Ngày 19/12 nhóm chạy thử: ở α = 0,6, **44/50** bài trong Top-10 Hybrid của 5 user không có đường đi nào trong đồ thị, so với **0/50** khi dùng chung một công thức; từ α = 0,1 đến 0,9 con số này luôn là 40–46/50, nên α gần như mất tác dụng. Nguyên nhân: bài không có đường đi giữ nguyên điểm Cosine, còn bài có đường đi bị kéo xuống mỗi khi GraphNorm thấp hơn CosineNorm. Nhóm quay lại công thức chung cho mọi bài; chi tiết ở `docs/GD4_QUY_HYBRID_HANDOFF.md`.
- Bảng trên dùng công thức chung. Đã đối chiếu ngày 19/12 với file quét α mới của Quy (`gd4_alpha_sweep_uniform.csv`, 550 dòng): mọi số trong bảng khớp.
- Đây là số đo độ ổn định và mức khác biệt, **không phải chất lượng**. Chưa có nhãn nên chưa nói được α nào tốt hơn.

### Chấm "hợp / không hợp" theo α

**Trạng thái: chưa có kết quả, chờ buổi chấm 20/12.** Không điền số vào bảng dưới trước khi có nhãn.

| File chấm (gửi qua chat, không đưa lên repo) | Nội dung | Số lượt user–bài |
|---|---|---:|
| `gd4_cham_20_12_alpha_0_6_uniform.csv` | Top-10 Cosine-only và Hybrid α = 0,6 của 5 user (100 dòng) | 98 |
| `gd4_cham_20_12_them_23_bai.csv` | Bài chỉ xuất hiện ở α = 0; 0,2; 0,4; 0,8 (user_001: 5, user_002: 3, user_003: 2, user_004: 7, user_005: 6) | 23 |

Hai file cộng lại có 121 lượt, phủ đủ Top-10 của cả 6 mức α. Cột `alpha_ranks` trong file 23 bài ghi bài đó đứng hạng mấy ở mức α nào, ví dụ `0.0:5; 0.2:8`. Điền `RELEVANT` hoặc `NOT_RELEVANT` vào cột `relevance_label`.

Số bài "hợp" trên 10 bài của mỗi user:

| α | user_001 | user_002 | user_003 | user_004 | user_005 | Tổng /50 |
|---:|---:|---:|---:|---:|---:|---:|
| 0 (Graph-only) | | | | | | |
| 0,2 | | | | | | |
| 0,4 | | | | | | |
| **0,6 (mặc định)** | | | | | | |
| 0,8 | | | | | | |
| 1 (Cosine-only) | | | | | | |

Chỉ có 5 user mẫu và 10 bài mỗi danh sách, nên kết quả để tham khảo, chưa đủ để khẳng định α nào tốt nhất.

## 8. Đối chiếu với báo cáo GĐ3 (mục V.6 và VI.3)

| Báo cáo GĐ3 | Phần Graph GĐ4 | Trạng thái |
|---|---|---|
| VI.3.3: `w(p) = Π w(rel) × λ^(len−1)`, λ = 0,5, đường đi tối đa 3 bước | Đường LIKE 3 cạnh, đường PREFERS 2 cạnh, λ = 0,5 | Khớp |
| VI.3.3: trọng số nghệ sĩ 1,0 / thể loại 0,6 / tâm trạng 0,5 / nhạc cụ 0,3 | `DEFAULT_WEIGHTS` | Khớp |
| VI.3.3: nghệ sĩ yêu thích (PREFERS) 1,0 | Có trong code và truy vấn số 3, 4 | Khớp; dữ liệu GĐ4 chưa có PREFERS tới Artist (`users.json` chỉ có thể loại, tâm trạng, nhạc cụ) |
| VI.3.3: FOLLOWS 1,0; COLLABORATED_WITH 0,7 | Không có | Đồ thị chưa có hai quan hệ này. Mỗi bài trong bộ 1.000 bài chỉ có 1 nghệ sĩ nên không suy ra được quan hệ hợp tác |
| VI.3.3: GraphNorm = Min–Max trên tập ứng viên | `_normalize` | Khớp |
| VI.3.4: bài không có đường đi chỉ dùng CosineNorm | Dùng chung công thức Hybrid, GraphNorm = 0 | Khác báo cáo, có chủ ý: đã thử và bỏ (xem mục 7, Quét α) |
| VI.3.5: loại bài ẩn, không phát được, đã Like; tối đa 2 bài mỗi nghệ sĩ | Graph loại bài đã Like và bài không phát được; `top_k(max_per_artist=2)`; Hybrid lọc HIDE | Khớp. "Vừa nghe trong 24 giờ" chưa áp dụng vì chưa có dữ liệu nghe |
| V.6: Hide không lưu trong KG | Không có quan hệ HIDE | Khớp |
| VI.3.6: lý do từ đường đi đóng góp lớn nhất, theo mẫu câu VI.3.3 | Tối đa 2 lý do, xếp theo một đường đi nặng nhất; khi hòa ưu tiên loại liên kết nặng hơn; mẫu câu theo bảng | Khớp. Quy tắc khi hòa là nhóm tự thêm vì báo cáo không nói (xem mục 9, "Lý do gợi ý lặp lại") |
| VI.3.6: trả đường đi để F08 tô sáng | Chưa trả đường đi; truy vấn số 5 vẽ được đường đi trong Neo4j Browser | Chưa làm, vì GĐ4 không có giao diện |
| VI.1: LISTENED (+0,6 / +0,3), SKIPPED (−0,3) | Không có | Đồ thị chỉ có LIKED; 5 user mẫu chỉ có sự kiện LIKE |
| VI.3.8: phân tích độ nhạy α ∈ {0; 0,2; …; 1} và vài bộ trọng số quan hệ | Đã quét α 0 → 1 (mục 7); chưa quét bộ trọng số (không có trong file phân công)| Một phần |

**Lược đồ thực tế khác bản 0.1 (V.6).** Bản 0.1 là bản đề xuất "kiểm chứng ở GĐ4". Đồ thị thật do `sync_to_neo4j.py` tạo:

| Bản 0.1 | Đồ thị GĐ4 |
|---|---|
| `:Recording`, thuộc tính `playable` | `:Track`, thuộc tính `is_playable` |
| `(:Artist)-[:PERFORMS]->(:Recording)` | `(:Track)-[:PERFORMED_BY]->(:Artist)` (ngược chiều) |
| `(:Recording)-[:IN_RELEASE]->(:Release)` | `(:Track)-[:IN_ALBUM]->(:Album)` |
| `HAS_CONCEPT` tới `:MusicConcept` (nhãn phụ Genre/Mood/Theme/Instrument) | `HAS_GENRE` / `HAS_MOOD` / `FEATURES_INSTRUMENT` tới `:Genre` / `:Mood` / `:Instrument` |

Báo cáo GĐ4 nên nêu các thay đổi này là kết quả của bước kiểm chứng lược đồ. Truy vấn mẫu trong V.6 không chạy được nguyên văn trên đồ thị hiện tại; truy vấn tương đương nằm trong `cypher/graph_score.cypher`.

**Ngoài phần Graph (báo cho Quy):** VI.3.4 yêu cầu bài không có đường đi dùng lý do "Có đặc điểm âm thanh tương đồng với bài X", với X là bài đã thích gần nhất về vector. `hybrid.py` hiện ghi chung "Đặc trưng âm thanh tương đồng với các bài bạn đã thích", chưa nêu X. Với α = 0,6, cả 50 bài trong Top-10 Hybrid đều có đường đi nên câu này chưa xuất hiện trong kết quả.

## 9. Hạn chế đã biết

- **Nhiều bài cùng điểm.** Các bài có cùng bộ tag có điểm Graph bằng nhau (ví dụ 4 bài cùng 1,000 ở user_001). Điểm Graph không phân biệt được chúng; Hybrid dựa vào Cosine để phân hạng.
- **Tín hiệu nghệ sĩ chỉ có ở một số bài.** Mỗi user chỉ có 4–5 bài LIKE nên ít ứng viên cùng nghệ sĩ; trong Top-10 Graph của user_005, bài cùng nghệ sĩ đứng hạng 6–8, sau các bài nhiều thể loại trùng. Trọng số `artist` có thể thay đổi nếu nhóm thấy cần.
- **Lý do gợi ý lặp lại, ít thông tin.** Câu lý do đúng với đường đi trong đồ thị, nhưng các bài trong cùng một danh sách thường có lý do giống nhau, nên người chấm khó thấy vì sao bài này được gợi ý hơn bài kia. Đo trên Top-10 Hybrid (α = 0,6) ngày 18/12, trước và sau khi đổi cách chọn lý do cho đúng VI.3.6:

  | User | Số câu lý do khác nhau (trước → sau) | Lý do đứng đầu lặp nhiều nhất (sau) | Số bài có lý do "cùng nghệ sĩ" (trước → sau) |
  |---|---:|---|---:|
  | user_001 | 3 → 3 | «alternative»: 8/10 | 0 → 0 |
  | user_002 | **1 → 1** | «classical»: 10/10 (cả 10 bài cùng một câu) | 0 → 0 |
  | user_003 | 4 → 4 | «relaxed»: 6/10 | 2 → **4** |
  | user_004 | 4 → **8** | «energetic»: 5/10 | 0 → **4** |
  | user_005 | 6 → 6 | «experimental»: 5/10 | 3 → 3 |

  *Trước:* code xếp lý do theo tổng đóng góp của cả nút chung (cộng mọi đường qua cùng một tag), nên tag rộng mà nhiều bài LIKE cùng có luôn đứng đầu và che đường cùng nghệ sĩ. *Sau:* xếp theo một đường đi nặng nhất như VI.3.6, khi hòa thì ưu tiên loại liên kết nặng hơn. Điểm Graph và thứ hạng không đổi (đã đối chiếu lại với truy vấn Cypher số 4: 0 chỗ lệch ở cả 5 user).

  Phần còn lặp đến từ chính thiết kế trong báo cáo GĐ3 và từ dữ liệu:
  1. Với λ = 0,5, đường PREFERS 2 cạnh tới thể loại nặng 0,6 × 0,5 = 0,30, hơn đường cùng nghệ sĩ 3 cạnh qua bài LIKE (1,0 × 0,25 = 0,25). Ở user_001, user_002 và user_005 (đều có PREFERS tới thể loại), đường nặng nhất của cả 10 bài trong Top-10 là một đường PREFERS tới thể loại, nên đúng VI.3.6 thì lý do vẫn là thể loại. Các đường PREFERS này còn hòa nhau (vd. «alternative», «indie», «rock» đều 0,30), và khi hòa thì tổng đóng góp quyết định, nên vẫn ra «alternative» / «classical».
  2. Top-10 vốn được chọn vì trùng đúng những tag chủ đạo của user, nên bài nào cũng có chung các tag đó.
  3. Mỗi bài chỉ có tối đa 2 lý do, và không tránh lặp lý do đã dùng cho bài xếp trên trong cùng danh sách.

  Câu lý do nêu đúng loại đường đi: nút có cả đường PREFERS lẫn đường qua bài LIKE thì câu nêu cả hai (xem mục 4). Đổi câu chữ không làm giảm độ lặp: số câu khác nhau và lý do lặp nhiều nhất trong bảng trên giữ nguyên, vì nút được chọn không đổi. Hướng chỉnh cho giai đoạn sau (chưa làm): ưu tiên tag phân biệt hơn (tag ít bài trong catalog có); khi dựng danh sách thì ưu tiên lý do chưa dùng cho các bài xếp trên. Nên ghi quy tắc chọn lý do (gồm quy tắc khi hòa) vào báo cáo GĐ4, vì VI.3.6 của GĐ3 chưa đủ chi tiết.
- **Bài nhiều tag được lợi.** Điểm cộng dồn theo từng đường đi nên bài có nhiều tag trùng điểm cao hơn bài ít tag.
- **Tag chưa gộp hết từ gần nghĩa.** Bộ 1.000 bài mới gộp một số cặp (xem `GD4_DATA_HANDOFF.md`); phần còn lại vẫn là node riêng và Graph không thấy chúng liên quan.
- **Không có HIDE.** Đồ thị chưa có quan hệ HIDE và `hidden_recording_ids` đang rỗng; `graph_scores` chỉ loại bài đã LIKE. Quy lọc HIDE ở phía Hybrid.
- **Playability là ảnh chụp.** `is_playable` đúng tại thời điểm Tuấn kiểm tra (16/12), không bảo đảm đúng lúc demo; cần kiểm tra lại các bài sẽ phát trước 23/12.

## 10. Việc còn lại

- Báo cáo GĐ3 (mục VI.3.8) hứa thử cả vài bộ trọng số quan hệ; hiện mới thử α. `graph_scores(weights=..., decay=...)` đã nhận tham số, có thể chạy sau khi có nhãn.
- File chấm nhãn `gd4_cham_20_12_alpha_0_6_uniform.csv` chỉ có Cosine-only và Hybrid α = 0,6, nên chỉ so sánh được hai cách này. Muốn so sánh đủ 6 mức α thì chấm thêm `gd4_cham_20_12_them_23_bai.csv` (xem mục 7).
- Cả nhóm đánh dấu `RELEVANT` / `NOT_RELEVANT` vào cột `relevance_label` của hai file chấm nhãn trên (20/12), rồi điền số vào bảng ở mục 7. Chưa có kết luận nào về chất lượng của Graph cho tới khi có nhãn.