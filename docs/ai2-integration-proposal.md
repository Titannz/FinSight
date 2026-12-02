# Đề xuất tích hợp lớp quyết định AI 2 vào FinBot

## 1. Ánh xạ đầu vào từ FinBot sang AI 1

Theo spec FinBot, giao diện lấy hồ sơ qua `GET /api/users/{user_id}` và gửi `{user_id, message}` đến `POST /api/chat`. Hàm `assess_payment_risk` nhận các đầu vào sau. D là ngày đánh giá, sau khi đã chốt số dư cuối ngày.

| Đầu vào (INPUT) | Nguồn và cách dùng |
|---|---|
| `account_id` | [Chưa chốt] Ánh xạ các persona `user_01`, `user_02`, `user_03` sang tài khoản trong dữ liệu. Handoff dùng `A00000181` cho ví dụ bên dưới. |
| `as_of_date` | Ngày lịch D, muộn nhất là ngày cuối có dữ liệu. Handoff dùng `2026-11-29`. [Chưa chốt] Ngày dùng cho demo FinBot. |
| `payment_amount` | Khoản chi giả định bằng USD, hữu hạn và ≥ 0. Engine trừ một lần ngay sau khi chốt ngày D, trước dòng tiền ngày D+1. Ví dụ dùng 500 USD. |
| `current_balance` | Bên gọi hàm cung cấp số dư USD hữu hạn đã xác nhận tại cuối ngày D (`opening_balance.source = "caller"`). Nếu bỏ qua hoặc truyền `None`, engine tra `recorded_eod_balance` của đúng tài khoản và ngày D với `balance_reconciled = true`. Khi đã có dự báo nhưng thiếu bảng, thiếu bản ghi hoặc số dư chưa đối soát, engine trả `balance_unavailable`. |

## 2. Ánh xạ kết quả sang `{reply, widget}`

| Trạng thái AI 1 | Kết quả AI 2 hiện tại | Đề xuất hiển thị trong FinBot [Chưa chốt] |
|---|---|---|
| `ok` | `action` là `proceed`, `caution` hoặc `avoid` theo mục 6. | Dùng `Recommendation.message` làm `reply`. Có thể kèm biểu đồ của kịch bản thanh toán hoặc so sánh cả hai kịch bản. |
| `balance_unavailable` | `action = "need_balance"`, `figures = null`. AI 1 vẫn trả dự báo dòng tiền. Mã lý do là `no_balance_table`, `no_balance_record` hoặc `balance_not_reconciled`. | Dùng `reply` để hỏi số dư cuối ngày D. Khi người dùng xác nhận, bên gọi truyền lại số dư qua `current_balance` cho cùng tài khoản, ngày và khoản chi. |
| `insufficient_history` | `action = null`. Lấy số ngày tối thiểu từ `figures.forecast.required_history_days`. AI 1 trả mã `insufficient_history` hoặc `no_transaction_history`. | Nêu số ngày cần có trong `reply`. Ví dụ handoff ghi 2 ngày lịch sử trên 28 ngày cần cho `A00001058`. |
| `artifact_unavailable` | Bộ phân tích trong `agents/contract.ts` chưa nhận trạng thái này. Với `forecast_not_available_as_of`, AI 1 trả `forecast = null`. Với `calibration_not_available_as_of`, đã có dự báo và số dư đầu kỳ. Cả hai đều có `scenarios = null` và `risk_change = null`. | [Chưa chốt] Payload cho FinBot, gồm lời trả lời và widget khi gặp từng mã lý do. |

### Phương án A — Dùng widget trong spec hiện tại

`chartData` nhận một chuỗi các cặp `{label, value}`. Với biểu đồ số dư sau thanh toán, ghép từng `forecast_dates[i]` với `scenarios.with_payment.projected_eod_balance_usd[i]` để vẽ đủ 7 cột. Tooltip hiện dùng VNĐ theo spec, nên đơn vị phải khớp với dữ liệu ở mục 3.

Với `need_balance`, có thể trả lời bằng văn bản. Widget `action` hiện dành cho `SET_BUDGET` và `CREATE_GOAL`. Spec yêu cầu `category` và `amount > 0`. Ví dụ dùng thông điệp trong `agents/decision.ts`.

```json
{
  "reply": "Vui lòng nhập số dư đã xác nhận tại cuối ngày đánh giá để xem tác động của khoản chi.",
  "widget": { "type": "none" }
}
```

### Phương án B — Thêm widget `risk` để so sánh hai kịch bản

[Chưa chốt] Widget này cần bổ sung vào spec, `src/models/types.ts`, `responseNormalizer.ts` và phần hiển thị. AI 2 cung cấp `message`, `status`, `action` và `reasons`. Để vẽ biểu đồ, lớp tích hợp cần lấy ngày, dòng tiền, chuỗi số dư và phân vị từ kết quả AI 1 gốc. `Recommendation.figures` hiện chỉ giữ các số liệu tóm tắt khi `ok`.

Ví dụ đề xuất cho `A00000181`, D = `2026-11-29`, chi 500 USD. Số liệu lấy từ mục 8 của [handoff AI 1](ai1-handoff.md) và [fixture ok](../tests/fixtures/ok.json). Engine trả 7 ngày liên tiếp từ D+1 đến D+7. Mỗi chuỗi theo ngày dưới đây có 7 phần tử trong kết quả thật. Ký hiệu `"..."` lược các giá trị chưa được công bố trong hai nguồn và chỉ dùng trong tài liệu.

```json
{
  "reply": "Theo mô phỏng, xác suất có ngày số dư cuối ngày âm trong tuần dự báo tăng từ 0,0% lên 6,3%, tức 6,3 điểm phần trăm. Khi thanh toán, phân vị thứ năm của số dư cuối ngày thấp nhất là −6,41 USD.",
  "widget": {
    "type": "risk",
    "riskData": {
      "account_id": "A00000181", "as_of_date": "2026-11-29", "currency": "USD",
      "status": "ok", "action": "caution", "reasons": [],
      "payment": { "amount_usd": 500 },
      "opening_balance": { "value_usd": 1284.81, "source": "dataset_reconciled_eod" },
      "forecast_dates": ["2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"],
      "forecast": {
        "daily_net_cashflow_usd": [29.17, -7.40, -3.35, -1.10, 0.18, -0.38, 1.24],
        "total_7d_net_cashflow_usd": 18.36
      },
      "scenarios": {
        "no_payment": {
          "balance_after_decision_usd": 1284.81, "prob_any_eod_negative_7d": 0,
          "projected_eod_balance_usd": [1313.98, "...", 1303.17],
          "min_eod_balance_7d_p05_usd": 493.59
        },
        "with_payment": {
          "balance_after_decision_usd": 784.81, "prob_any_eod_negative_7d": 0.063,
          "negative_immediately_after_decision": false,
          "projected_eod_balance_usd": [813.98, "...", 803.17],
          "eod_balance_p05_usd": ["..."],
          "eod_balance_p50_usd": ["..."],
          "eod_balance_p95_usd": ["..."],
          "min_eod_balance_7d_p05_usd": -6.41
        }
      },
      "risk_change": { "prob_any_eod_negative_7d_increase_pp": 6.3 },
      "evaluation_flags": { "horizon_validated": true, "as_of_weekday_evaluated": true, "forecast_out_of_sample": true, "risk_residuals_precede_as_of": true }
    }
  }
}
```

Mục 8 ghi số dư dự báo điểm ở ngày đầu và ngày cuối của mỗi kịch bản. Giá trị −6,41 USD là P05 của số dư cuối ngày **thấp nhất trong cả tuần** khi thanh toán. Handoff và fixture chưa nêu P05, P50 hay P95 của từng ngày.

## 3. Đơn vị tiền tệ

[Chưa chốt] Giữ USD trên biểu đồ và trong lời trả lời, hoặc quy đổi sang VNĐ với tỷ giá demo ghi rõ. Nếu chọn quy đổi, cần thống nhất tỷ giá, chiều quy đổi khoản chi và số dư đầu vào, cùng cách làm tròn khi hiển thị. Engine nhận USD.

## 4. Nơi chạy lớp quyết định AI 2

A2-3 tìm khoản chi thay thế bằng cách gọi lại engine với các số tiền khác nhau, giữ cùng tài khoản, ngày, số dư, mô hình và seed. Thời gian mỗi lần gọi `assess_payment_risk` **chưa đo**.

| Phương án [Chưa chốt] | Tác động đến A2-3 và triển khai | Kiểm thử tích hợp |
|---|---|---|
| Dịch vụ Node riêng | Có thể giữ mã TypeScript. Nếu vòng tìm kiếm ở Node và engine ở Python, mỗi lần thử đi qua ranh giới dịch vụ. | Giữ bộ Vitest và kiểm tra trao đổi Node–Python. |
| Chuyển lớp quyết định sang backend Python | Vòng tìm kiếm có thể gọi engine trong cùng tiến trình. | Đối chiếu kết quả Python với fixture và các ca kiểm thử của TypeScript, kể cả giá trị đúng ngưỡng. |
| Chạy ở tầng dịch vụ frontend | Có thể dùng TypeScript trong bản triển khai Vercel/Netlify. Nếu frontend điều phối vòng tìm kiếm, mỗi lần thử cần gọi backend. | Kiểm tra luồng chat với engine và timeout của giao diện (30 giây theo spec). |

## 5. Từ tin nhắn đến lời gọi engine

[Chưa chốt] Một phương án là để backend nhận diện ý định đánh giá khoản chi, trích số tiền và đơn vị từ `message`, rồi tra tài khoản và ngày theo mục 1. Theo spec, `mockService.ts` xử lý từ khóa khi `VITE_USE_MOCK_API=true`. Team cần thống nhất cách hỏi lại nếu thiếu số tiền, có nhiều khoản chi hoặc cần xác nhận số dư cuối ngày.

## 6. Ngưỡng quyết định và các điểm cần team chốt

Chính sách mặc định trong [agents/decision.ts](../agents/decision.ts) là **PLACEHOLDER** [Chưa chốt]. `safeIncreasePp = 2` và `cautionIncreasePp = 10` dùng **điểm phần trăm**. `maxAbsoluteRiskPct = 10` dùng **phần trăm**.

Với `status = "ok"`, mã kiểm tra các ngưỡng hữu hạn, `0 ≤ safeIncreasePp ≤ cautionIncreasePp ≤ 100` và `0 ≤ maxAbsoluteRiskPct ≤ 100`. Vi phạm gây `RangeError`. Với chính sách hợp lệ, đánh giá theo thứ tự và dừng ở điều kiện đầu tiên khớp. Mức tăng lấy từ `risk_change.prob_any_eod_negative_7d_increase_pp`.

| Ưu tiên | Điều kiện trong mã | Hành động |
|---|---|---|
| 1 | `scenarios.with_payment.negative_immediately_after_decision` là `true` hoặc mức tăng `> cautionIncreasePp`. | `avoid` |
| 2 | Mức tăng `> safeIncreasePp` hoặc `scenarios.with_payment.prob_any_eod_negative_7d × 100 > maxAbsoluteRiskPct`. | `caution` |
| 3 | Các trường hợp còn lại. | `proceed` |

Mọi phép so sánh ngưỡng khi chọn hành động đều dùng `>`. Các cờ `evaluation_flags` có giá trị `false` chỉ bổ sung cảnh báo vào thông điệp. Ví dụ demo tăng 6,3 điểm phần trăm, xác suất sau thanh toán là 6,3% và số dư ngay sau thanh toán vẫn dương, nên chính sách PLACEHOLDER trả `caution`.

[Chưa chốt] Team cần thống nhất phạm vi demo, loại widget, tiền tệ, ánh xạ persona và ngày đánh giá, lớp xử lý chat và nơi chạy AI 2, cùng các quyết định J-1 đến J-5 trong [kế hoạch nhóm](team-tasks.md).

Đã đối chiếu quy tắc với bộ kiểm thử TypeScript trên nhánh này. Từ thư mục gốc, `npm test` đạt 31 ca kiểm thử và `npm run typecheck` thành công.
