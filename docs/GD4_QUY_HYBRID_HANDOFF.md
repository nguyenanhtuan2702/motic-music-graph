# GD4 – Bàn giao Cosine và Hybrid (Quy)

## Quy tắc tính điểm

`CosineNorm` đo độ tương đồng giữa vector âm thanh của bài ứng viên và vector sở thích tính từ các bài đã LIKE. `GraphNorm` là điểm Graph sau Min–Max. Với mọi ứng viên, công thức là `HybridScore = α × CosineNorm + (1 − α) × GraphNorm`.

`α` là tỷ trọng dành cho Cosine. Với mặc định `α = 0,6`, hệ thống lấy 60% điểm Cosine và 40% điểm Graph. Hai mốc quét tham số là Graph-only ở `α = 0` và Cosine-only ở `α = 1`.

Khi `GraphNorm = 0`, bài nhận `α × CosineNorm` dù có hay không có đường đi. Cờ `has_graph_path` cho phép giữ lý do từ Graph cho bài có đường đi nhưng điểm chuẩn hóa bằng 0. Cosine và Hybrid dùng cùng tập bài phát được sau khi loại LIKE và HIDE, rồi lấy Top-10 với tối đa hai bài mỗi nghệ sĩ.

## Vì sao dùng cùng trọng số cho mọi bài

Nhóm đã thử quy tắc tại mục VI.3.4 của báo cáo GĐ3. Ở `α = 0,6`, cách đó cho bài có đường đi trọng số Cosine là `0,6` và bài không có đường đi trọng số Cosine là `1,0`. Trong lần chạy trên 5 hồ sơ mẫu, có **44/50 lượt gợi ý Hybrid không có đường đi Graph**. Theo đối chiếu của Vân, công thức chung cho **0/50** lượt như vậy trên cùng bộ hồ sơ.

Với điểm làm tròn của `user_001`, *The Masquerade* nhận khoảng `0,6 × 1,00 + 0,4 × 0,79 = 0,916` theo cả hai cách. Theo VI.3.4, *Upbeat Ukulele* dùng 100% điểm Cosine vì không có đường đi Graph, nên đạt khoảng `0,96` và xếp trên *The Masquerade*. Khi áp dụng công thức 60/40 cho cả hai bài, *Upbeat Ukulele* nhận khoảng `0,6 × 0,96 + 0,4 × 0 = 0,576` và xếp sau *The Masquerade*.

Bảng chấm chính dùng công thức chung theo kế hoạch GD4 để điểm của mỗi bài phản ánh cùng tỷ trọng Cosine và Graph. Số lượt không có đường đi cho thấy Graph hiện diện thế nào trong Top-10. Buổi chấm theo hồ sơ mẫu dùng để đánh giá độ hợp gu.

## Chạy và bàn giao

Chạy từ thư mục gốc của repo khi PostgreSQL đã có bộ 1.000 bài và Neo4j đã có 5 user mẫu cùng cờ phát được.

```powershell
.\.venv\Scripts\python.exe -m recommender.hybrid --alpha 0.6 --output output/gd4_cham_20_12_alpha_0_6_uniform.csv
.\.venv\Scripts\python.exe -m evaluation.alpha_sweep --alphas 0 0.1 0.2 0.3 0.4 0.5 0.6 0.7 0.8 0.9 1 --csv output/gd4_alpha_sweep_uniform.csv
```

- `gd4_cham_20_12_alpha_0_6_uniform.csv` có 100 dòng Top-10 Cosine và Hybrid của 5 user, kèm lý do ở Hybrid. Đây là file gửi Khoa để chấm.
- `gd4_alpha_sweep_uniform.csv` có 550 dòng Top-10 Hybrid của 5 user tại 11 mức α. Đây là file gửi Vân để phân tích ảnh hưởng của α.
- Hai file kết quả thử VI.3.4 đã bàn giao trước đó là `gd4_cham_20_12_alpha_0_6.csv` và `gd4_alpha_sweep_fallback.csv`.

`rank_recommendations` giữ nguyên tham số và kiểu kết quả, nên `evaluation.alpha_sweep` gọi như cũ. Git bỏ qua thư mục `output/`, vì vậy gửi CSV riêng.
