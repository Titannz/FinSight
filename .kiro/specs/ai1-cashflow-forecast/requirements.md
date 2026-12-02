# AI 1 — Dự báo tổng dòng tiền ròng 7 ngày theo tài khoản

Tại cuối mỗi ngày dự báo, AI 1 dùng lịch sử đã biết của từng tài khoản để dự báo tổng dòng tiền ròng bằng USD trong 7 ngày lịch kế tiếp. Ngày đầu tiên trong 7 ngày này là mốc dự báo (`origin`).

## Yêu cầu và tiêu chí nghiệm thu

1. **Chuẩn bị dữ liệu.** Với mỗi tài khoản, cộng `amount` có dấu theo ngày. Điền 0 cho ngày thiếu giao dịch kể từ giao dịch đầu tiên. Tổng dòng tiền ngày phải khớp tổng giao dịch nguồn của tài khoản trong sai số số học.
2. **Tạo đặc trưng.** Mỗi dự báo dùng lịch sử của chính tài khoản trước `origin` và thông tin lịch biết trước. Thay đổi giao dịch từ `origin` trở đi phải giữ nguyên đặc trưng tại mốc đó. Loại các trường số dư khỏi đầu vào mô hình. Với tài khoản có dưới 28 ngày lịch sử, trả trạng thái `insufficient_history`.
3. **Xây baseline.** Tính hai dự báo cho từng ngày mục tiêu bằng giá trị cùng thứ của tuần trước và trung bình cùng thứ của bốn tuần trước. Với mỗi phương pháp, cộng bảy dự báo ngày để thu được tổng tuần của từng tài khoản.
4. **Huấn luyện mô hình.** Huấn luyện XGBoost trên CUDA với các nhãn đã biết trước từng mốc đánh giá. Lưu mô hình cùng thứ tự đặc trưng, seed, cách chia tập và phiên bản dữ liệu. Nạp lại trên CPU và kiểm tra dự báo khớp trên cùng đầu vào trong sai số số học.
5. **Đánh giá theo thời gian.** Chọn cấu hình trên validation, khóa cấu hình rồi đánh giá trên holdout. So sánh XGBoost và cả hai baseline trên cùng các cặp tài khoản–tuần với cùng giá trị thực. Chỉ số chính là MAE của tổng 7 ngày. Với mỗi cặp, cộng bảy dự báo, cộng bảy giá trị thực, lấy trị tuyệt đối của chênh lệch rồi mới tính trung bình qua các cặp. Giữ baseline nếu XGBoost không cải thiện chỉ số chính.

## Tài liệu liên quan

- [Thiết kế panel, đặc trưng và các cửa sổ đánh giá](../../../docs/feature_engineering.md)
- [Quy tắc so sánh, giới hạn của holdout và tiến độ AI 1](../../../docs/ai1-handoff.md)
