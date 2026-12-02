# Quy tắc quyết định AI 2

Các ngưỡng dưới đây đều là **PLACEHOLDER**, chờ team phê duyệt; chúng không phải kết luận về mức rủi ro chấp nhận được. Xác suất là tỷ lệ kịch bản mô phỏng có ít nhất một số dư cuối ngày âm trong 7 ngày, không phải xác suất ngân hàng từ chối giao dịch.

| Status / điều kiện | Action | Thông điệp và dữ liệu hiển thị |
|---|---|---|
| `balance_unavailable` | `need_balance` | Yêu cầu nhập số dư cuối ngày đánh giá đã xác nhận; không có figures. |
| `insufficient_history` | `null` | Không khuyến nghị; hiển thị số ngày tối thiểu từ `forecast.required_history_days`. |
| `artifact_unavailable` | `null` | Chỉ thông báo rằng chưa thể đánh giá rủi ro đáng tin cậy tại ngày này vì quá trình huấn luyện, chọn phương pháp dự báo hoặc hiệu chỉnh mô hình đã dùng dữ liệu sau ngày đánh giá. AI 2 trả `figures = null` và giữ nguyên mã cùng thông điệp của engine trong `reasons`. |
| `ok`, âm ngay sau quyết định | `avoid` | Áp dụng ghi đè bất kể các ngưỡng. |
| `ok`, mức tăng > `cautionIncreasePp` (PLACEHOLDER 10 điểm phần trăm) | `avoid` | Áp dụng kể cả khi rủi ro tuyệt đối thấp. |
| `ok`, mức tăng > `safeIncreasePp` (PLACEHOLDER 2 điểm phần trăm), hoặc xác suất có thanh toán × 100 > `maxAbsoluteRiskPct` (PLACEHOLDER 10%) | `caution` | Chỉ áp dụng nếu không có quy tắc `avoid` ở trên. Rủi ro tuyệt đối cao không tự chuyển thành `avoid`. |
| `ok`, các điều kiện còn lại | `proceed` | Các phép so sánh đều dùng `>`: bằng `safeIncreasePp` hoặc `maxAbsoluteRiskPct` không kích hoạt riêng điều kiện tương ứng; bằng `cautionIncreasePp` không kích hoạt `avoid` nhưng vẫn có thể kích hoạt `caution`. |

Với `ok`, thông điệp nêu xác suất trước và sau thanh toán, mức tăng theo điểm phần trăm (hoặc mức không đổi), phân vị thứ năm của số dư cuối ngày thấp nhất trong kịch bản thanh toán, và cảnh báo nếu số dư âm ngay sau thanh toán. Các con số lấy từ engine; định dạng chỉ chuyển xác suất sang phần trăm và làm tròn theo độ chính xác hiển thị. `reasons` của engine được trả riêng. Với mỗi cờ sau có giá trị `false`, thông điệp bổ sung giới hạn tương ứng:

| Cờ | Giới hạn hiển thị |
|---|---|
| `horizon_validated` | Kỳ dự báo này chưa được kiểm chứng. |
| `as_of_weekday_evaluated` | Thứ trong tuần của ngày đánh giá chưa được kiểm chứng chính thức. |
| `forecast_out_of_sample` | Quá trình huấn luyện hoặc chọn phương pháp dự báo đã dùng dữ liệu sau ngày đánh giá. |
| `risk_residuals_precede_as_of` | Kho sai số mô phỏng có dữ liệu sau ngày đánh giá. |

Các ngưỡng phải hữu hạn; `0 ≤ safeIncreasePp ≤ cautionIncreasePp ≤ 100` và `0 ≤ maxAbsoluteRiskPct ≤ 100`. Với `ok`, kiểm tra chính sách được thực hiện trước các quy tắc `avoid` và giá trị sai gây `RangeError`; các status còn lại không kiểm tra chính sách. Các quyết định chung J-1 đến J-4 và hợp đồng `0.2-proposed` vẫn chờ team thống nhất.

## A2-3: tìm số tiền lớn nhất còn trong ngưỡng

Khi gặp `artifact_unavailable`, hàm dừng ngay và trả nguyên phản hồi AI 1. Với `forecast_not_available_as_of`, `forecast` và các giá trị trong `opening_balance` đều là `null`. Với `calibration_not_available_as_of`, phản hồi giữ dự báo dòng tiền và số dư đầu kỳ. Cả hai trường hợp đều có `scenarios`, `risk_change` và `simulation` bằng `null`.

Hai fixture cho trạng thái này lấy từ phản hồi thực tế trong `tests/test_payment_risk.py::test_historical_forecast_checks_selection_and_calibration`. Đã kiểm tra lớp AI 2 bằng `npm run typecheck` và `npm test -- --pool=threads` (Vitest gặp `spawn EPERM` khi tạo tiến trình con trong sandbox).

`findMaxAffordableAmount` gọi `assess` với khoản chi yêu cầu (mặc định 0 USD). Nếu AI 1 trả trạng thái thiếu dữ liệu, hàm trả nguyên phản hồi đó. Nếu `recommend` trả `proceed` và khoản chi nằm trong số dư, hàm trả ngay khoản chi đã kiểm tra. Nếu cần tìm phương án thay thế, hàm chia đôi khoảng từ 0 đến số dư đầu kỳ, theo từng cent.

Mọi lần gọi phải dùng cùng tài khoản, ngày, số dư, mô hình và seed để rủi ro không giảm khi số tiền tăng. Nếu quan sát thấy khoản lớn hơn được chấp nhận trong khi khoản nhỏ hơn đã bị từ chối, hàm dừng với `monotonicity_violation`. Tìm nhị phân chỉ kiểm tra các khoản đã thử. Nếu khoản 0 USD cũng không đạt, hàm trả `baseline_risk_too_high` cùng số liệu của lần đánh giá 0 USD.

Kết quả tìm được gồm số tiền và khuyến nghị tiếng Việt từ đúng phản hồi của engine, kèm số lần gọi. Giới hạn mặc định là 20 lần, tính cả lần đầu. Khi hết lượt, `exhausted: true` cho biết số tiền trả về là khoản lớn nhất **đã thử và đạt**. Nếu hết lượt trước khi có khoản nào đạt, hàm trả `call_budget_exhausted`. Hiện bên gọi cung cấp hàm `assess`; SE-1 sẽ nối hàm này với API của AI 1.

## Dùng lớp quyết định Python

Gói `decision_ai` dùng thư viện chuẩn Python. Trong khi nhóm chọn runtime backend, `agents/decision.ts` là bản tham chiếu cho khuyến nghị, `agents/contract.ts` cho kiểm tra đầu vào và `agents/counterfactual.ts` cho tìm kiếm khoản chi. Hai bản dùng chung dữ liệu kiểm thử trong `tests/fixtures/`.

Từ thư mục gốc, chạy ví dụ với fixture hoặc chạy bộ kiểm thử AI 2:

```sh
python -c "import json; from pathlib import Path; from decision_ai import recommend; print(recommend(json.loads(Path('tests/fixtures/ok.json').read_text(encoding='utf-8'))).message)"
python -m pytest -q tests/test_decision_ai_recommend.py tests/test_decision_ai_counterfactual.py
```

Backend có thể gọi `recommend(result)` với dict từ engine. Để tìm khoản chi thay thế, gọi `find_max_affordable_amount(assess, policy, requested_amount_usd=amount)` với hàm đồng bộ `assess(amount_usd)` giữ cố định tài khoản, ngày, số dư, mô hình và seed. Kết quả tìm kiếm giữ các khóa của bản TypeScript, gồm `amountUsd` khi có khoản chi.

## Câu hỏi mở cho team

## Nhận diện câu hỏi thanh toán trong chat

## A2-4: luồng multi-agent

`decision_ai.orchestrator.run_decision` chạy agent rủi ro, agent mục tiêu, phân tích xung đột và agent giải thích theo thứ tự. Với status thiếu dữ liệu, luồng dừng ngay sau agent rủi ro, trả lời về dữ liệu thiếu và không đánh giá mục tiêu. Log gồm các mục `agent`, `input`, `output`, `note`; mục rủi ro giữ kết quả của mọi lần gọi engine, kể cả các phép thử counterfactual.

Ba mục tiêu `min_buffer_usd`, `max_risk_pct`, `savings_target_usd` là đề xuất AI 2, chưa có trong hợp đồng AI 1. Chúng lần lượt so với P05 của số dư cuối ngày thấp nhất, xác suất âm sau chi và số dư ngay sau quyết định. Bằng ngưỡng được tính là đạt. Giả định chọn P05 làm đại diện cho mức đệm và xem mục tiêu dưới ngưỡng rủi ro tuyệt đối của chính sách là chặt hơn, kể cả khi mục tiêu đang đạt. Nếu chính sách cho `proceed` mà mục tiêu không đạt hoặc mức rủi ro người dùng chặt hơn, kết quả thành `caution`; `caution` và `avoid` giữ nguyên. Xung đột và các số nguồn được ghi trong log và thông điệp. Mục tiêu đệm hoặc tiết kiệm không có ngưỡng tương đương trong chính sách, nên chỉ báo xung đột khi mục tiêu không đạt và chính sách cho `proceed`.

Agent counterfactual dùng lại lần đánh giá đầu và các tham số tài khoản, ngày, số dư cùng policy. Caller chịu trách nhiệm giữ mô hình và seed cố định. Khi hết ngân sách tìm kiếm, kết quả chỉ là khoản lớn nhất đã thử và đạt. `python -m decision_ai.demo` chạy J-5 với và không có mục tiêu. Demo dùng fixture và hàm rủi ro bậc thang giả lập để minh họa, không phản ánh kết quả engine thật cho các khoản khác.

Khi có mục tiêu, mỗi khoản counterfactual chỉ được chấp nhận nếu policy cho `proceed` và tất cả mục tiêu đạt trên đúng phản hồi engine tại khoản đó. Giả định các điều kiện đạt không đảo chiều khi khoản chi tăng, như yêu cầu cho tìm kiếm nhị phân; thuật toán báo nếu phát hiện vi phạm trong các lần thử. Nếu không đạt mục tiêu tại khoản chi bằng không, luồng trả `goals_unattainable` và thông báo không có khoản phù hợp. Nếu hết lượt trước khi tìm được khoản đạt, kết quả báo hết ngân sách tìm kiếm.

## A2-5: nguồn số trong giải thích

Lời giải thích chỉ dùng số của kết quả engine, các ngưỡng chính sách trong log và mục tiêu do người dùng cung cấp, trong đó xác suất engine được hiển thị dưới dạng phần trăm. Các cờ giới hạn của engine được giữ qua `recommend`. Test kiểm tra nguồn các số trong `tests/test_decision_ai_orchestrator.py` và `tests/test_decision_ai_chat.py`.

`decision_ai.intent.parse_payment_question` chuẩn hóa Unicode NFC, dùng từ khóa để nhận diện câu hỏi thanh toán và yêu cầu đúng một số tiền có đơn vị USD, $, đô, đô la, dollar hoặc dollars. Các câu hỏi khác được chuyển cho bộ xử lý chat hiện có. Số tiền thiếu đơn vị, VNĐ, nghìn, k, triệu hoặc nhiều số đều cần hỏi lại bằng USD. Không chuyển đổi từ VNĐ.

Khi có đơn vị USD và số tiền có cả dấu chấm lẫn dấu phẩy, dấu cuối là dấu thập phân nếu theo sau bởi một hoặc hai chữ số, dấu còn lại phân cách hàng nghìn theo nhóm ba chữ số. Ví dụ `1,250.50 USD` và `1.250,50 USD` đều là 1250,50 USD. Với một loại dấu và đúng ba chữ số sau dấu, `1.250 USD` và `1,250 USD` đều là 1250 USD. Nếu thiếu đơn vị, hệ thống hỏi lại bằng USD.

`decision_ai.chat.handle_payment_risk` nhận hàm `assess` và session do caller quản lý. Khi thiếu số dư, session giữ tài khoản, ngày và khoản chi để đánh giá lại với số dư USD do người dùng xác nhận tại cuối ngày D. Một câu hỏi thanh toán mới xóa yêu cầu số dư cũ. Nếu caller không cung cấp số dư, engine tự tra số dư dataset đã đối soát. Khi `ok`, widget `risk` lấy trực tiếp bảy ngày, hai chuỗi số dư và hai xác suất từ engine. Khi `caution` hoặc `avoid`, tìm khoản thay thế và nêu số liệu của lần đánh giá khoản tìm được. Trạng thái thiếu dữ liệu chỉ trả văn bản.

Ánh xạ persona trong `PERSONA_ACCOUNTS`, ngày demo và các trường widget `riskData` là đề xuất [Chưa chốt], chờ SE xác nhận. Caller cần nối hàm `assess` với engine, duy trì session theo người dùng và chuyển riêng `reply`, `widget` qua HTTP.

- Ba ngưỡng `safeIncreasePp` 2 điểm phần trăm, `cautionIncreasePp` 10 điểm phần trăm và `maxAbsoluteRiskPct` 10% đều là PLACEHOLDER, chờ team phê duyệt.
- Rủi ro tuyệt đối cao chỉ tự dẫn đến `caution`, không tự dẫn đến `avoid`. Ví dụ, rủi ro nền 60% và tăng 1 điểm phần trăm vẫn là `caution` nếu số dư không âm ngay sau thanh toán. Team có muốn thêm ngưỡng `avoid` cho rủi ro tuyệt đối không?
- J-1 đến J-4 và hợp đồng `0.2-proposed` vẫn cần AI 1 và Software Engineer xác nhận cùng AI 2.
