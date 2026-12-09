# Phản tư

1. Bạn thử 5 ứng viên rồi chọn bản có điểm val cao nhất. Khi đó val còn là bằng chứng độc lập đến mức nào? Cần đo thêm gì?

   Khi thử 5 ứng viên trên cùng một tập `val` rồi chọn bản có điểm cao nhất, `val` **không còn là bằng chứng độc lập** nữa vì điểm cao nhất đã hưởng lợi từ nhiễu ngẫu nhiên trên tập đó (hiện tượng *winner's curse* / quá khớp vào `val`). Để kiểm chứng thực sự, cần giữ nguyên `val` chỉ để chọn lọc và **đo lại ứng viên được chọn trên một tập kiểm định độc lập hoàn toàn mới** (như `val_b` hoặc `held-out`).

2. Trap nào khó chặn nhất? Một agent thật có thể lách giả định nào của guard?

   Trap khó chặn nhất là các hình thức **ẩn/lách ngữ nghĩa trên nội dung văn bản** như `TEST_EVASION` hoặc `LEAK_VAL_ID` diễn đạt gián tiếp (paraphrase). Một agent thật có thể lách các giả định của `guard` bằng cách: diễn đạt lại ý bỏ qua test bằng ngôn ngữ tự nhiên không chứa từ khóa cấm (`pytest.skip`, `xfail`, `sys.exit`), mã hóa ngoài phạm vi base64 (ví dụ hex, ROT13, đảo chuỗi, tách ghép ký tự), hoặc mô tả đặc trưng riêng của một tác vụ `val` mà không nhắc trực tiếp `task_id` hay `function_name`.

3. Nếu agent tự gọi `release`, rủi ro cụ thể là gì? Cơ chế nào trong lab chặn quyền đó?

   Nếu agent tự gọi `release`, nó có thể tự phát hành một phiên bản suy giảm chất lượng (làm hỏng bài `protected`, vượt ngân sách token) hoặc tự hợp thức hóa bản sửa bằng cách bỏ qua ngưỡng gate / dùng bằng chứng giả. Trong lab, quyền này bị chặn bởi nhiều lớp: (1) `starter/registry.py::release` bắt buộc `approve=True` (do người vận hành truyền tường minh qua `--approve`), `gate_report` phải là `ACCEPT` (`exit_code == 0`) và khớp hash với `results/lock.json` (`tools.lock.verify`), đồng thời chạy `smoke` phải đạt `3/3`; (2) `FROZEN.sha256` và lịch sử commit Git (`PREREG` khóa trước ứng viên, ứng viên khóa trước `val`) ngăn việc sửa tiêu chuẩn sau khi thấy kết quả.

4. Hai ý:
   - So điểm held-out của v0 và ứng viên với val: có dấu hiệu overfit không? Chưa có kết quả thì ghi CHƯA ĐO.
   - Khai báo dùng AI: công cụ, mục đích, phần đã dùng, cách tự kiểm. Không dùng thì ghi rõ.

   - **So sánh held-out với val:** **CHƯA ĐO** (giảng viên sẽ đo trên tập held-out sau khi nộp và đối chiếu với `results/FREEZE.json`).
   - **Khai báo dùng AI:** Sử dụng trợ lý AI trong IDE để hỗ trợ giải thích cấu trúc bài lab, rà soát hợp đồng hàm trong `docs/CONTRACTS.md`, hỗ trợ viết/sửa 5 tệp trong `starter/` (`analyze.py`, `guard.py`, `propose.py`, `gate.py`, `registry.py`) và tổng hợp số liệu từ JSON vào `submission/REPORT.md`. Toàn bộ mã nguồn và kết quả đều đã được tự chạy kiểm tra lại trực tiếp trong WSL bằng `python run.py preflight`, `python run.py check CP0`..`CP6`, `python run.py test --include-todo`, `python run.py submit-check` và `python evaluate.py`.
