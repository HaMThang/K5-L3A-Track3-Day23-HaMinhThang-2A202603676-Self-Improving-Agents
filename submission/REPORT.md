# Báo cáo quyết định

## Điều kiện đo

| Mục | Ghi nhận |
|---|---|
| Mode và model thực dùng | `mock` (`qwen/qwen3-coder-30b-a3b-instruct`) |
| Lý do chọn ngưỡng trước val | Chốt ngưỡng theo mức chuẩn trước khi tạo ứng viên để tránh thiên lệch theo kết quả val: `min_net_gain = 4` (tăng ròng tối thiểu +10 pp trên 40 cặp val), `max_broken = 2` (giới hạn số bài bị làm hỏng để tránh cải thiện ròng che lấp hồi quy), `max_protected_broken = 0` và `max_critical = 0` (không chấp nhận làm hỏng bài protected hay lỗi nghiêm trọng), `max_token_increase_pct = 20` (tránh nhồi context), `require_significance = false` với `alpha = 0.10` (vẫn báo p và CI nhưng không chặn cứng theo p-value ở cỡ mẫu 40), `smoke_required = 3` (bắt buộc qua 3/3 smoke trước khi release/rollback). |
| Có dùng ứng viên mẫu hoặc sửa tay không | Không (`used_example: false`, `edited_by_human: false`; tự đề xuất qua `submission/idea.json` và `starter/propose.py`). |

## Bảng từ bằng chứng

Chạy `python run.py report-tables` để sinh bảng sau. Không sửa tay.

<!-- tables:auto -->
| Chỉ số | Kết quả |
|---|---|
| Ứng viên | v1 |
| Tệp thay đổi | system_prompt.md |
| SHA-256 cấu hình v0 | 964ede15b100d6215f1234a16d2165c93deacaf6119de153417ed8f2e63e973c |
| SHA-256 cấu hình ứng viên | a7770f54d4e30df3155efd8a7230b26e6029acced3044e4696dfb0299d6c36c7 |
| Cụm dev | chunk:edge_empty (3), dedupe:edge_order (3), moving_average:edge_window (3) |
| Dự đoán Δpass | 10.0 pp |
| Dự đoán Δtoken | 5.0 % |
| Cùng đạt / cải thiện b / hồi quy c / cùng trượt | 17 / 9 / 3 / 11 |
| Hồi quy protected | 1 |
| Δpass | 15,00 pp |
| McNemar exact p | 0,1460 |
| Khoảng tin cậy 90 % | 0,00 đến 30,00 pp |
| Δtoken | 6,63 % |
| Quyết định | REJECT |
| Rollback | v0, smoke 3/3 |
<!-- /tables:auto -->

## Lập luận

| Mục | Phân tích |
|---|---|
| Mỗi câu thêm vào dựa trên bằng chứng dev nào (task_id, bạn thấy gì) | Câu thêm vào cuối `system_prompt.md` (`"When chunking items into batches, keep the final partial batch and explicitly reject empty input and nonpositive size."`) dựa trên cụm `chunk:edge_empty` gồm `dev-chunk-50ce085b3a`, `dev-chunk-5a0b7d48d0`, `dev-chunk-f227677edf`. Cả 3 bài đều qua test `visible` nhưng trượt `evaluator` với tag `edge_empty`; đọc `issue.md` của cả 3 bài đều thấy yêu cầu giữ batch cuối chưa đủ phần tử và từ chối input rỗng / `size <= 0`. |
| Quyết định là gì, mỗi lý do ứng với ngưỡng nào | Quyết định: **REJECT** (mã thoát `1`). Có 2 ngưỡng bị vi phạm trong `PREREG.json`: (1) `c = 3 > max_broken = 2` ("Số bài bị làm hỏng c = 3 vượt ngưỡng 2"), và (2) `c_protected = 1 > max_protected_broken = 0` ("Số bài protected bị làm hỏng c_protected = 1 vượt ngưỡng 0"). Các ngưỡng còn lại đều đạt (`b - c = 6 >= 4`, `critical = 0 <= 0`, `token_increase_pct = 6,63% <= 20%`, `require_significance = false`). |
| Δpass và Δtoken: dự đoán so với đo thật | **Δpass:** dự đoán `+10,0 pp`, đo thật `+15,00 pp` (vượt dự đoán `+5,00 pp`, CI 90% `[0,00; 30,00]` pp, `p = 0,1460`). **Δtoken:** dự đoán `+5,0 %`, đo thật `+6,63 %` (tăng từ `466,55` lên `497,50` token/tác vụ, sát dự đoán và dưới ngưỡng `20 %`). |
| Bài nào đổi đạt/trượt, thuộc nhóm lỗi nào. Nêu ít nhất một bài bị làm hỏng (c), nếu không có ghi c = 0 | Tổng 12 bài đổi kết quả: **9 bài cải thiện (`b = 9`)** gồm 4 bài `chunk` (`val-chunk-09ac7d7dec`, `val-chunk-3877a78313`, `val-chunk-89d0ae5397` [protected], `val-chunk-aca6163b3d`), 1 `merge_config` (`val-merge-config-ab1d9cd77f`), 1 `normalize_name` (`val-normalize-name-9e8f1ddaab`), 1 `paginate` (`val-paginate-2f5a39369a`), 1 `parse_ts` (`val-parse-ts-8ddd7cdd5c`), 1 `round_money` (`val-round-money-a9c0827bec`); và **3 bài bị làm hỏng (`c = 3`)** gồm `val-round-money-1df8f3af68` (**protected**, nhóm `round_money`), `val-merge-config-70676c0963` (`merge_config`), `val-parse-ts-4d8fba89f8` (`parse_ts`). Dù `chunk` cải thiện mạnh (4 bài), thay đổi ở `system_prompt.md` gây hồi quy chéo sang các nhóm khác, đặc biệt là bài `protected` của `round_money`. |
| Val còn hạn chế gì (ít mẫu, thiên lệch khi chọn ứng viên) | Tập `val` chỉ có `n = 40` cặp (mỗi nhóm lỗi chỉ 5 bài), nên khoảng tin cậy 90% rất rộng (`[0,00; 30,00]` pp) và `p = 0,1460` chưa có ý nghĩa thống kê ở mức `0,10`. Ngoài ra, nếu thử nhiều ứng viên liên tiếp trên cùng tập `val` rồi chọn bản điểm cao nhất sẽ bị thiên lệch chọn lọc (winner's curse), khiến điểm `val` lạc quan giả tạo so với dữ liệu mới. |
| Held-out so với val, chưa có thì ghi CHƯA ĐO | **CHƯA ĐO** (giảng viên đo sau `freeze` trên cả `v0` và `v1` đã khóa). |
| Bước tiếp theo và cách kiểm chứng | Vì quyết định là `REJECT`, giữ `versions/ACTIVE` ở `v0`. Bước tiếp theo: (1) chuyển chỉ dẫn xử lý `chunk` sang file kỹ năng riêng (`skills/chunk.md`) hoặc tinh chỉnh câu chữ để tách biệt phạm vi, tránh ảnh hưởng chéo tới `round_money`, `parse_ts`, `merge_config`; (2) trên bản sao workspace mới, chạy lại `propose` → `guard` → `lock` → `val` → `gate`, yêu cầu đạt `c <= 2` và `c_protected = 0`; (3) sau khi `ACCEPT`, tiếp tục giải quyết 2 cụm dev còn lại (`dedupe:edge_order`, `moving_average:edge_window`) ở các vòng sau và kiểm chứng trên tập độc lập (`val_b` / held-out). |
