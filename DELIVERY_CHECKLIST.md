# Delivery checklist — Tuấn / GD4

## Trước khi chạy

- [ ] Tạo `.env` từ `.env.example`.
- [ ] Đổi mật khẩu PostgreSQL và Neo4j cho môi trường local.
- [ ] Điền Jamendo `client_id`.
- [ ] Vân xác nhận mapping cột theo `docs/DATA_CONTRACT.md`.
- [ ] Vân đã nạp dữ liệu vào `public.recordings`.

## Chạy và kiểm thử

- [ ] `docker compose up -d` và hai service ở trạng thái healthy.
- [ ] `python -m infrastructure.smoke_test` thành công.
- [ ] `python -m infrastructure.validate_recordings` tạo JSON report.
- [ ] Dry-run 50 dòng thành công.
- [ ] Sync thử 50 dòng sang Neo4j thành công.
- [ ] Sync toàn bộ dữ liệu thành công.
- [ ] Kiểm tra Jamendo thử 50 dòng.
- [ ] Kiểm tra phần còn lại bằng `--only-unchecked` nếu đủ thời gian.
- [ ] Sinh playability summary từ CSV thực tế.
- [ ] Chạy Cypher và chụp ảnh Neo4j Browser thật.

## Trước khi push GitHub

- [ ] `.env` không được commit.
- [ ] Không commit dataset/audio/CSV lớn hoặc credential.
- [ ] Unit tests pass.
- [ ] Đã ghi rõ các kiểm thử tích hợp nào thực sự chạy.
