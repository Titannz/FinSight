# Hồ sơ 3 persona demo cho FinBot (AI 1)

Cập nhật 02/12/2026. Tài liệu này nối spec frontend của Võ Khả Nam (PR #3, `GET /api/users/{user_id}`) với dữ liệu thật và engine của AI 1. Chỉ gồm phần dữ liệu và kiểm chứng. Không có API server hay giao diện: môi trường `finguard` chưa có framework web, và hai việc đó thuộc Software Engineer.

## 1. Có gì

| Tệp | Nội dung |
|---|---|
| `configs/personas.yaml` | `user_01`/`user_02`/`user_03` → tài khoản, tên, nhãn persona, ngày đánh giá D = 29/11/2026, nhãn danh mục tiếng Việt |
| `predictive_ai/data/profiles.py` | `load_personas()` và `build_user_profile()`: dựng JSON đúng dạng `UserProfile` của spec từ giao dịch và số dư cuối ngày |
| `scripts/export_persona_profiles.py` | Ghi `tests/fixtures/profiles/user_0X.json` và `tests/fixtures/risk_user_0X.json` |
| `tests/test_persona_profiles.py` | 10 test: tính tay, các điều kiện lỗi, và so fixture với dữ liệu + engine |

Chạy lại (cần `data/raw/`, rồi `build_features.py` và `train_cashflow_model.py`):

```bash
python scripts/export_persona_profiles.py
python -m pytest tests/test_persona_profiles.py
```

SE dùng `tests/fixtures/profiles/*.json` làm `mockData.ts` ("trích từ synthetic-bank-dataset" theo spec mục 6.2).

## 2. Quy ước của hồ sơ

- `balance`: số dư cuối ngày D mà ngân hàng ghi nhận (`recorded_eod_balance`), USD. Đây là số truyền cho engine làm `current_balance`. Cả ba tài khoản có `balance_reconciled = false`, tức tổng `amount` không khớp số dư ghi nhận (vấn đề 56.407 dòng phí đã biết). Vì vậy engine không tự lấy số dư từ dataset và luôn cần caller truyền.
- `total_spent_this_month`: tổng ghi nợ từ ngày 01 của tháng đến D, tính cả phí, không tính chuyển khoản nội bộ.
- `transactions`: 15 giao dịch ghi nợ gần nhất đến D, `amount` dương, mới nhất trước. Danh mục dịch sang tiếng Việt theo `category_labels`; giá trị lạ thành "Khác".
- `is_anomaly` luôn `false`: dữ liệu không có nhãn bất thường hay gian lận.
- Chỉ dùng dữ liệu có ngày ≤ D.

## 3. Ba tài khoản

Tiêu chí chung cho `user_01` và `user_03`: có ít nhất 90 ngày lịch sử, ít nhất 15 giao dịch ghi nợ trong tháng, số dư ghi nhận trên 600 USD. `user_02` là ngoại lệ (số dư 510,30).

| Persona | Tài khoản | Cách chọn | Số dư | Chi tháng 11 |
|---|---|---|---:|---:|
| `user_01` Tiêu dùng cao | `A00004913` | Chi nhiều nhất trong nhóm có ≥ 45% chi vào ăn uống và mua sắm | 1.444,26 | 4.744,25 |
| `user_02` Cảnh báo bất thường | `A00000001` | Giữ đề xuất của AI 2. Dữ liệu không hỗ trợ "bất thường" | 510,30 | 1.037,94 |
| `user_03` Tiết kiệm | `A00002255` | Thu nhập ≥ 2 lần trong tháng, tỷ lệ tiết kiệm trên 50%, dự báo hợp lý so với lịch sử | 26.802,75 | 6.581,14 |

Đổi so với đề xuất của AI 2: `user_01` từ `A00000181` (chỉ 1 giao dịch trong tháng 11, chi tháng này bằng 0) sang `A00004913`; `user_03` từ `A00001058` (2 ngày lịch sử, luôn `insufficient_history`) sang `A00002255`. `user_02` giữ nguyên. Ví dụ J-5 trong fixture `ok_full.json` vẫn dùng `A00000181` và không đổi.

## 4. Kết quả engine với khoản chi 500 USD tại D = 29/11/2026

Số dư truyền vào là `balance` của hồ sơ. Cột cuối là kết quả của `decision_ai.decision.recommend` (nhánh `feature/ai2-multi-agent`, ngưỡng tạm 2/10/10).

| Persona | Dự báo dòng tiền 7 ngày | P(có ngày âm) không chi → chi | Tăng | AI 2 khuyến nghị |
|---|---:|---|---:|---|
| `user_01` | −2.036,88 | 95,8% → 99,1% | 3,3 điểm % | `caution` |
| `user_02` | −391,65 | 25,9% → 99,5% | 73,6 điểm % | `avoid` |
| `user_03` | +21,26 | 0,0% → 0,0% | 0,0 điểm % | `proceed` |

Ba persona cho ba khuyến nghị khác nhau. Tuy vậy tài khoản được chọn theo đặc điểm chi tiêu và tiết kiệm, không chọn theo kết quả, nên đây là ba ví dụ cho demo, không phải thống kê.

## 5. Điều cần biết

1. **Tài khoản chi nhiều thường đã có rủi ro nền cao.** `user_01` có xác suất âm 95,8% dù không chi thêm. Trong 8 tài khoản thuộc nhóm chi tiêu cao có số dư trên 600 USD ở mục 3, xác suất nền từ 31% đến 98% (chỉ 1 tài khoản dưới 50%). Câu "tăng 3,3 điểm phần trăm" của khoản chi 500 USD vì thế nhỏ so với rủi ro nền; lời giải thích của AI 2 nên nêu cả hai số.
2. **Dự báo thiếu tin cậy khi có khoản thu lớn bất thường.** Hai tài khoản đầu bảng tiết kiệm (`A00002862`, `A00002091`) nhận dự báo −3.200,39 và −2.427,14 USD trong 7 ngày, trong khi chi cả tháng chỉ 289 và 549 USD. Nguyên nhân chưa được điều tra (nghi ngờ do một khoản thu lớn làm các feature rolling vượt dải đã học). Tôi loại hai tài khoản này khỏi demo; engine chưa được sửa. Đây là hạn chế cần ghi cho người dùng demo.
3. **Tiền tệ.** Hồ sơ giữ USD (`currency: "USD"`). Spec định dạng VNĐ, ví dụ 25.400.000 đ. Nếu giao diện vẫn viết "đ" sau số USD thì sai ngữ nghĩa. Cần team chốt: đổi sang định dạng USD, hay quy đổi bằng tỷ giá demo ghi rõ ở tầng API. AI 1 không tự đặt tỷ giá.
4. **Widget cho khoản chi.** Spec chỉ có widget `none`, `chart`, `action`, và mục 4.4 ép các loại khác về `none`. Lớp chat của AI 2 trả widget `risk`. SE cần thêm `risk` vào `ChatWidget` và `responseNormalizer` (phương án B trong `docs/ai2-integration-proposal.md`).
5. **Bất thường/gian lận.** Persona `user_02` và cờ `isAnomaly` chỉ chạy được ở chế độ mock. Với backend thật, cờ luôn `false`.
6. **Chạy ở đâu.** Backend cần model và `data/raw/`, đều nằm ngoài Git. Spec chưa nói backend chạy ở đâu khi triển khai công khai.
