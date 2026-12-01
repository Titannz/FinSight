# Phản hồi của Nam (AI 2) về hợp đồng `0.2-proposed`

- **J-1.** AI 2 đề xuất tính thiếu tiền khi có ít nhất một ngày trong bảy ngày dự báo có số dư cuối ngày dưới 0 USD. MVP dùng ngưỡng này cho mọi tài khoản, kể cả tài khoản có hạn mức thấu chi. Đề nghị AI 1 xác nhận.
- **J-2.** Trừ khoản chi giả định đúng một lần, ngay sau cuối ngày D và trước dòng tiền D+1. Âm ngay sau khi trả là một tín hiệu riêng.
- **J-3.** Backend truyền `current_balance` đã xác nhận tại cuối ngày D. Bản demo có thể dùng số dư cuối ngày D đã đối soát. Khi nhận `balance_unavailable`, giao diện yêu cầu người dùng nhập số dư.
- **J-4.** Đề nghị Software Engineer chốt các trường hiển thị cùng AI 2. AI 2 cần `status`, `reasons`, `scenarios.no_payment.prob_any_eod_negative_7d`, `scenarios.with_payment.prob_any_eod_negative_7d`, `risk_change.prob_any_eod_negative_7d_increase_pp` và `scenarios.with_payment.negative_immediately_after_decision`. Lời giải thích còn dùng `scenarios.with_payment.min_eod_balance_7d_p05_usd` và, khi thiếu lịch sử, `forecast.required_history_days`.

Team chưa chốt ngưỡng cho `proceed`, `caution` và `avoid`. AI 1 đánh giá rủi ro trên dữ liệu tổng hợp, chỉ ở nhóm có số dư đối soát được (khoảng 46% tài khoản). Nhóm này ít khi có số dư âm hơn. Holdout đã được xem trong quá trình so sánh mô hình nên chưa có kết quả kiểm thử độc lập.

[Hợp đồng và ba ca demo, mục 8](ai1-handoff.md#L171) · [Quyết định cần chốt, mục 3](team-tasks.md#L42)
