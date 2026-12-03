# FinSight Web (SE-2)

Giao diện demo kiểm tra rủi ro trước khi thanh toán. Giao diện gọi API trong `services/api` (hợp đồng `0.2-proposed`).

**Người dùng nhập:**
- Mã tài khoản.
- Ngày quyết định D, mặc định và tối đa là `data_end_date` lấy từ `GET /v1/meta`.
- Số tiền định chi.
- Số dư hiện tại (tùy chọn).

**Giao diện hiển thị:**
- Trạng thái và lý do.
- Xác suất có ít nhất một ngày số dư âm khi không chi và khi chi, kèm mức tăng theo điểm phần trăm.
- Số dư ngay sau khi chi, và số dư thấp nhất ở P05.
- Biểu đồ hai đường số dư, mỗi đường có dải P05–P95.
- Bảng dự báo 7 ngày.
- Các giới hạn mà `evaluation_flags` báo.

Cách xử lý từng trạng thái:

| `status` | Giao diện |
|---|---|
| `ok` | Đủ thẻ xác suất, biểu đồ và bảng số dư |
| `insufficient_history` | Thông báo số ngày lịch sử đang có và số ngày cần. Không hiện con số dự báo nào |
| `balance_unavailable` | Yêu cầu nhập số dư: tô sáng ô số dư, có nút “Nhập số dư” để chuyển con trỏ vào ô. Vẫn hiện bảng dòng tiền 7 ngày |
| `artifact_unavailable` | Giải thích vì sao ngày D này chưa dùng được, kèm nút “Dùng ngày dữ liệu mới nhất” |

Ba kịch bản mẫu ứng với `scripts/demo_payment_risk.py`. Kịch bản J-5 là `A00000181`, ngày 29/11/2026, chi 500 USD.

Giao diện chưa gửi `payment_date`, nên khoản chi luôn bị trừ ngay sau ngày D. API đã nhận trường này (xem `services/api/README.md`).

## Chạy

Cần Node ≥ 22.12. API phải chạy trước (xem `services/api/README.md`).

```bash
cd frontend
npm ci
npm run dev        # http://localhost:5173, /v1 và /healthz được proxy tới http://127.0.0.1:8000
npm run build      # kiểm tra kiểu (tsc -b) rồi build ra dist/ (file tĩnh)
npm run preview    # phục vụ dist/ ở http://localhost:4173, cùng proxy với dev
npm run test       # Vitest + Testing Library (jsdom)
npm run lint       # oxlint, coi cảnh báo là lỗi
```

- Đổi đích proxy bằng biến shell `FINSIGHT_API_PROXY_TARGET=http://host:port`.
- Khi build để triển khai, đặt `VITE_API_BASE_URL` và `VITE_API_TIMEOUT_MS` (xem `.env.example`). Để trống `VITE_API_BASE_URL` khi hạ tầng chuyển `/v1` tới API trên cùng domain.

## Cấu trúc

Theo quy ước MVC trong spec FinBot của Khả Nam (nhánh `docs/finbot-frontend-spec`). Giao diện cũng dùng cùng bộ màu và chuẩn `data-testid` của spec đó.

```
src/
├── models/        # TypeScript thuần, không import React
│   ├── types.ts           # DTO của API (snake_case) và kiểu domain (camelCase)
│   ├── formatters.ts      # định dạng tiền USD, xác suất, ngày theo kiểu Việt Nam
│   ├── formModel.ts       # kịch bản mẫu, kiểm tra form (cùng giới hạn với API)
│   └── riskViewModel.ts   # thông báo trạng thái, thẻ rủi ro, điểm biểu đồ, bảng, giới hạn
├── services/      # gọi API
│   ├── apiConfig.ts           # đọc VITE_API_BASE_URL, VITE_API_TIMEOUT_MS
│   ├── apiClient.ts           # fetch, timeout, ApiError cho mọi kiểu lỗi
│   ├── responseNormalizer.ts  # kiểm tra JSON và đổi snake_case sang camelCase; sai dạng thì báo lỗi
│   └── paymentRiskService.ts
├── controllers/usePaymentRiskController.ts   # state, gọi service, dữ liệu dẫn xuất; không có JSX
├── views/         # component chỉ nhận props
└── __tests__/     # test Vitest; fixtures/ là bản sao services/api/samples/
```

Biểu đồ (Recharts) được tách thành chunk riêng và chỉ tải khi có kết quả đầu tiên.

## Đã kiểm tra (02/12/2026)

- Kết quả lệnh:
  - `npm run test`: 47 test đạt.
  - `npm run lint` và `npm run build` không có lỗi hay cảnh báo.
  - Các lệnh trên cũng chạy lại được từ một bản sao sạch bằng `npm ci`.
- Chạy thử trên Chrome headless với API thật (`npm run preview` cùng `services/api/start.sh`):
  - Đi qua đủ 4 trạng thái.
  - Kịch bản J-5 hiện 0% → 6,3% (+6,3 điểm %), số dư sau khi chi 784,81 USD, P05 thấp nhất −6,41 USD, khớp `docs/ai1-handoff.md`.
  - Nhập số dư 1.000 USD cho `A00000001` thì trạng thái chuyển sang `ok`.
  - Không có lỗi console. Ở chiều rộng 390 px không bị tràn ngang.
