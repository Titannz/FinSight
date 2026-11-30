# TECHNICAL SPECIFICATION: FINBOT AI — TRỢ LÝ TÀI CHÍNH CÁ NHÂN

## 1. Tổng quan & Phạm vi sản phẩm

* **Tên sản phẩm:** FinBot AI (Personal Financial Copilot).
* **Bối cảnh:** Sản phẩm dự thi MoMo TechDay — chủ đề **Trợ lý AI (Trợ lý tài chính)** kết hợp nhận diện giao dịch bất thường.
* **Mục tiêu cốt lõi:** Xây dựng ứng dụng Web Chatbot tài chính cá nhân chạy trực tuyến (không cần đăng nhập, Ban giám khảo trải nghiệm ngay qua 3 tài khoản mẫu). Khác với chatbot hỏi đáp thuần chữ, FinBot AI hiển thị trực quan dữ liệu (biểu đồ mini) và **thực hiện hành động thật** (tạo/cập nhật hạn mức chi tiêu, mục tiêu tiết kiệm) trực tiếp từ khung chat.
* **Phân tách trách nhiệm hệ thống:**
  * **Frontend (Web App — phạm vi của Spec này):** Hiển thị giao diện 2 cột, quản lý trạng thái người dùng, lưu trữ hạn mức cục bộ, chuẩn hóa dữ liệu từ AI, chạy được độc lập ở chế độ Mock API trước khi nối Server AI thật.
  * **Backend (AI Server — nhóm AI đảm nhận):** Nạp dữ liệu từ `synthetic-bank-dataset`, chạy Model AI xử lý ngôn ngữ và truy vấn giao dịch, cung cấp 2 REST API chuẩn hóa cho Frontend.

---

## 2. Tech Stack & Quy tắc kiến trúc MVC

### 2.1. Công nghệ sử dụng
* **Core:** Vite + React 18+ + TypeScript (Strict Mode).
* **Styling:** Tailwind CSS.
* **Icons & Charts:** `lucide-react`, `recharts`.
* **Markdown Parsing:** `react-markdown` (hoặc parser nhẹ hỗ trợ `**in đậm**` và danh sách gạch đầu dòng).
* **Testing:** `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom` (Unit/Integration test) + chuẩn thuộc tính `data-testid` cho công cụ MCP E2E (Playwright/Browser MCP).

### 2.2. Nguyên tắc kiến trúc MVC bắt buộc
1. **Model (`src/models/`) & Service (`src/services/`):**
   * Viết bằng **TypeScript thuần**, tuyệt đối không import `react` hay bất kỳ thư viện UI nào.
   * Chịu trách nhiệm định nghĩa kiểu dữ liệu, tính toán nghiệp vụ (tính %, cảnh báo vượt mức, format tiền tệ), quản lý `localStorage`, gọi API và chuẩn hóa (normalize) JSON từ Backend.
2. **Controller (`src/controllers/`):**
   * Đóng gói dưới dạng **React Custom Hooks** (`useFinanceController.ts`).
   * Điều phối toàn bộ state, side-effect (`useEffect`), xử lý sự kiện từ người dùng và gọi xuống Model/Service.
   * Tuyệt đối **không chứa mã JSX/HTML**.
3. **View (`src/views/`):**
   * Là các **Presentational Components** thuần túy, chỉ nhận dữ liệu và callback handlers qua `props`.
   * Không trực tiếp gọi `fetch`, không đọc/ghi `localStorage`, không tự tính toán logic nghiệp vụ phức tạp.

---

## 3. Cấu trúc thư mục dự án

```text
finbot-web/
├── .env.example                 # Khai báo biến môi trường mẫu
├── vitest.config.ts             # Cấu hình Vitest + jsdom
├── src/
│   ├── models/                  # [MODEL] Kiểu dữ liệu & Logic nghiệp vụ thuần
│   │   ├── types.ts             # Toàn bộ Interfaces/Types (Domain & API DTO)
│   │   ├── formatters.ts        # Format tiền VNĐ, ngày tháng, rút gọn trục biểu đồ
│   │   ├── budgetModel.ts       # Tính %, cảnh báo >85%, thêm/cập nhật hạn mức
│   │   └── storageModel.ts      # Đọc/ghi danh sách Budget vào localStorage theo user_id
│   │
│   ├── services/                # [MODEL - DATA LAYER] Giao tiếp API & Mock
│   │   ├── apiConfig.ts         # Đọc VITE_USE_MOCK_API, VITE_API_URL, timeout
│   │   ├── responseNormalizer.ts# Chuyển snake_case -> camelCase & fallback chống crash
│   │   ├── mockData.ts          # Dữ liệu 3 Persona trích xuất từ synthetic-bank-dataset
│   │   ├── mockService.ts       # Giả lập độ trễ & trả response theo từ khóa
│   │   └── financeService.ts    # Điều phối gọi mockService hoặc Real Backend API
│   │
│   ├── controllers/             # [CONTROLLER] Quản lý State & Luồng nghiệp vụ
│   │   └── useFinanceController.ts
│   │
│   ├── views/                   # [VIEW] Giao diện thuần túy
│   │   ├── layout/
│   │   │   └── MainLayout.tsx           # Khung 2 cột responsive (Desktop split / Mobile drawer)
│   │   ├── sidebar/
│   │   │   ├── SidebarView.tsx          # Logo, Dropdown User, Tổng quan, Danh sách hạn mức
│   │   │   ├── BudgetItem.tsx           # Thanh tiến độ từng hạn mức + hiệu ứng highlight
│   │   │   └── TransactionModal.tsx     # Popup bảng lịch sử giao dịch gốc để đối chiếu
│   │   └── chat/
│   │       ├── ChatView.tsx             # Header chat, danh sách tin nhắn, Quick Prompts, Input
│   │       ├── MessageBubble.tsx        # Render tin nhắn User/Bot + gọi Widget tương ứng
│   │       ├── ChartWidget.tsx          # Biểu đồ cột/tròn mini (Recharts)
│   │       └── ActionCardWidget.tsx     # Thẻ xác nhận hành động (Đồng ý / Hủy)
│   │
│   ├── __tests__/               # [TESTING] Bộ Unit & Hook Test chạy bằng Vitest
│   │   ├── budgetModel.test.ts
│   │   ├── responseNormalizer.test.ts
│   │   ├── storageModel.test.ts
│   │   └── useFinanceController.test.ts
│   │
│   ├── App.tsx                  # Gắn useFinanceController vào MainLayout
│   └── main.tsx                 # Entry point
```

---

## 4. Đặc tả dữ liệu & Hợp đồng API (API Contract)

> **Lưu ý cho nhóm AI Backend:** Frontend sử dụng `camelCase` nội bộ, nhưng lớp `responseNormalizer.ts` sẽ chịu trách nhiệm map từ `snake_case` của Backend sang `camelCase`. Backend cần mở **CORS** cho phép domain Frontend truy cập.

### 4.1. Domain Models (`src/models/types.ts`)

```typescript
export interface Transaction {
  id: string;
  date: string;           // Định dạng YYYY-MM-DD hoặc ISO string
  merchant: string;       // Tên cửa hàng / nội dung giao dịch
  category: string;       // VD: "Ăn uống", "Mua sắm", "Di chuyển", "Khác"
  amount: number;         // Số tiền dương (VNĐ)
  isAnomaly?: boolean;    // Cờ đánh dấu giao dịch bất thường (nếu có)
}

export interface UserProfile {
  userId: string;
  name: string;
  personaTag: string;     // Mô tả ngắn vai trò mẫu (VD: "Chi tiêu nhiều")
  balance: number;
  totalSpentThisMonth: number;
  transactions: Transaction[];
}

export interface BudgetItemData {
  id: string;
  type: "SET_BUDGET" | "CREATE_GOAL";
  category: string;
  limitAmount: number;
  currentSpent: number;
  isNew?: boolean;        // Cờ để View kích hoạt hiệu ứng highlight khi mới tạo
}

export interface ChartDataPoint {
  label: string;
  value: number;
}

export interface ActionPayload {
  actionType: "SET_BUDGET" | "CREATE_GOAL";
  category: string;
  amount: number;
  currentSpent: number;
}

export interface ChatWidget {
  type: "none" | "chart" | "action";
  title?: string;
  chartData?: ChartDataPoint[];
  actionData?: ActionPayload;
}

export type ActionStatus = "pending" | "confirmed" | "cancelled";

export interface ChatMessage {
  id: string;
  sender: "user" | "bot";
  text: string;
  timestamp: string;
  widget?: ChatWidget;
  actionStatus?: ActionStatus; // Chỉ áp dụng khi widget.type === "action"
  isError?: boolean;
}
```

### 4.2. Endpoint 1: Lấy dữ liệu tài chính User
* **Method & Path:** `GET /api/users/{user_id}`
* **Thời điểm gọi:** Khi khởi tạo ứng dụng hoặc khi người dùng đổi tài khoản ở Dropdown.
* **Response (200 OK):**

```json
{
  "user_id": "user_01",
  "name": "Nguyễn Văn A",
  "balance": 25400000,
  "total_spent_this_month": 8500000,
  "transactions": [
    {
      "id": "tx_01",
      "date": "2026-11-28",
      "merchant": "Highlands Coffee",
      "category": "Ăn uống",
      "amount": 65000,
      "is_anomaly": false
    }
  ]
}
```

### 4.3. Endpoint 2: Gửi tin nhắn & Nhận phản hồi AI
* **Method & Path:** `POST /api/chat`
* **Headers:** `Content-Type: application/json`
* **Timeout phía Frontend:** `30000ms` (30 giây — dự phòng trường hợp model AI xử lý chậm).
* **Request Body:**

```json
{
  "user_id": "user_01",
  "message": "Phân tích chi tiêu tháng này giúp tôi"
}
```

* **Response Body (200 OK — Có Biểu đồ):**

```json
{
  "reply": "Tháng này bạn đã chi tổng cộng **8.500.000 đ**, nhiều nhất là Ăn uống (38%).",
  "widget": {
    "type": "chart",
    "title": "Cơ cấu chi tiêu tháng này",
    "chartData": [
      { "label": "Ăn uống", "value": 3200000 },
      { "label": "Mua sắm", "value": 2800000 },
      { "label": "Di chuyển", "value": 1500000 },
      { "label": "Khác", "value": 1000000 }
    ]
  }
}
```

* **Response Body (200 OK — Có Hành động):**

```json
{
  "reply": "Tôi đã chuẩn bị thiết lập hạn mức mới cho bạn. Vui lòng xác nhận bên dưới:",
  "widget": {
    "type": "action",
    "title": "Xác nhận đặt hạn mức",
    "actionData": {
      "actionType": "SET_BUDGET",
      "category": "Ăn uống",
      "amount": 3000000,
      "currentSpent": 2100000
    }
  }
}
```

### 4.4. Quy tắc phòng thủ dữ liệu (`responseNormalizer.ts`)
Tránh sập UI khi Model AI trả về dữ liệu không đầy đủ hoặc sai kiểu:
* Nếu `reply` rỗng hoặc `null` -> fallback sang chuỗi `"Xin lỗi, tôi chưa nhận được nội dung phản hồi rõ ràng. Bạn vui lòng thử lại."`.
* Nếu `widget` là `null`/`undefined` hoặc `widget.type` không thuộc `["none", "chart", "action"]` -> ép về `{ type: "none" }`.
* Nếu `widget.type === "chart"` nhưng `chartData` không phải mảng hoặc mảng rỗng -> hạ cấp về `{ type: "none" }`.
* Nếu `widget.type === "action"` nhưng thiếu `category` hoặc `amount <= 0` -> hạ cấp về `{ type: "none" }`.
* Nếu gọi API lỗi mạng / timeout / HTTP 5xx -> Controller đẩy 1 tin nhắn Bot có `isError: true` báo lỗi thân thiện kèm giữ nguyên lịch sử chat trước đó.

---

## 5. Đặc tả giao diện (UI/UX) & Luồng tương tác

### 5.1. Hệ thống thiết kế (Design System)
* **Bố cục:** 1 màn hình duy nhất (`h-screen overflow-hidden`), chia 2 cột trên Desktop (`lg:flex-row`). Trên màn hình nhỏ (`< 1024px`), Sidebar ẩn vào Drawer trượt từ bên trái kèm nút mở ở Header.
* **Bảng màu:**
  * Nền chính khung chat: `#FFFFFF`.
  * Nền Sidebar & bong bóng tin nhắn Bot: `#F8FAFC` / `#F1F5F9`.
  * Màu nhấn chủ đạo (Primary Accent): `#A50064` (hover `#850050`), dùng cho nút Gửi, bong bóng User, nút Xác nhận và thanh tiến độ bình thường.
  * Màu cảnh báo (Warning/Danger): `#DC2626` (Đỏ) cho thanh tiến độ vượt `>= 85%` và thẻ cảnh báo giao dịch bất thường.
  * Màu thành công (Success): `#16A34A` (Xanh lá) cho trạng thái "Đã xác nhận".
* **Định dạng số:** Toàn bộ tiền tệ hiển thị chuẩn VNĐ có dấu chấm phân cách hàng nghìn (VD: `25.400.000 đ`).

### 5.2. Chi tiết Cột Trái — Sidebar Thông tin (Rộng `320px` cố định trên Desktop)
1. **Header Sidebar:** Biểu tượng ví/bot + tên **FinBot AI** + badge nhỏ `MoMo TechDay`.
2. **Bộ chọn tài khoản mẫu (Persona Switcher):**
   * Dropdown gồm 3 tài khoản cố định:
     * `user_01`: Nguyễn Văn A — *Tiêu dùng cao (Ăn uống/Mua sắm)*
     * `user_02`: Trần Thị B — *Cảnh báo giao dịch bất thường*
     * `user_03`: Lê Văn C — *Tập trung tiết kiệm*
3. **Thẻ Tổng quan tháng này:**
   * Hiển thị **Số dư hiện tại** và **Tổng chi tháng này** lấy từ `UserProfile`.
   * Có skeleton loading trong lúc chờ `GET /api/users/{user_id}`.
4. **Khu vực Hạn mức & Mục tiêu (`Budgets & Goals`):**
   * Danh sách các mục tiêu/hạn mức đang áp dụng cho User hiện tại.
   * Mỗi dòng gồm: Tên danh mục, nhãn loại (`Hạn mức` hoặc `Mục tiêu`), số tiền `đã chi / hạn mức`, phần trăm `%` và thanh Progress Bar (giới hạn chiều rộng tối đa `100%` kể cả khi vượt mức, đổi màu đỏ khi `>= 85%`).
   * Khi có mục mới vừa được tạo/cập nhật từ khung chat, mục đó tự động hiện viền sáng nhẹ trong 2 giây để gây chú ý.
5. **Nút "Xem lịch sử giao dịch":**
   * Nằm ở đáy Sidebar. Bấm vào mở **TransactionModal** hiển thị toàn bộ mảng `transactions` dưới dạng bảng (Ngày, Cửa hàng, Danh mục, Số tiền). Giao dịch có `isAnomaly: true` được đánh dấu tag đỏ `"Bất thường"`.

### 5.3. Chi tiết Cột Phải — Khung Chat chính (Chiếm phần chiều rộng còn lại)
1. **Chat Header:**
   * Tên trợ lý + trạng thái trực tuyến (`Online` kèm chỉ báo đang dùng `Mock Mode` hay `AI Live`).
   * Nút **"Làm mới chat"** (xóa lịch sử tin nhắn hiện tại, giữ lại tin nhắn chào mừng mở đầu).
2. **Danh sách tin nhắn (Message List):**
   * Tự động cuộn xuống tin nhắn mới nhất (`scrollIntoView`).
   * **Tin nhắn mở đầu tự động:** Khi nạp xong User, Bot tự hiển thị 1 lời chào tóm tắt nhanh tình hình User đó (VD: *"Xin chào Nguyễn Văn A! Tháng này bạn đã chi 8.500.000 đ..."*).
   * **Render 3 loại Widget trong bong bóng Bot:**
     * `none`: Chỉ hiển thị văn bản Markdown.
     * `chart`: Văn bản + khung thẻ trắng chứa `BarChart` (Recharts `ResponsiveContainer`, chiều cao cố định `200px`, có Tooltip hiển thị tiền VNĐ khi di chuột).
     * `action`: Văn bản + thẻ xác nhận chứa thông tin loại hành động, danh mục, số tiền mục tiêu.
       * Trạng thái `pending`: Hiện 2 nút **[Hủy]** và **[Đồng ý tạo]**.
       * Trạng thái `confirmed`: Ẩn 2 nút, hiện nhãn xanh *"✓ Đã áp dụng vào bảng theo dõi"*.
       * Trạng thái `cancelled`: Ẩn 2 nút, hiện nhãn xám *"Đã hủy thao tác"*.
   * **Trạng thái Loading:** Hiện bong bóng Bot với animation chấm nhấp nháy + dòng chữ *"Trợ lý đang phân tích giao dịch..."*.
3. **Thanh gợi ý nhanh (Quick Prompts):**
   * 4 nút chip nằm ngay trên ô nhập liệu, bấm vào là gửi ngay lập tức (disable khi đang loading):
     1. `"Phân tích chi tiêu tháng này"`
     2. `"Có giao dịch nào bất thường không?"`
     3. `"Đặt hạn mức ăn uống 3 triệu giúp tôi"`
     4. `"Gợi ý cách tiết kiệm tháng tới"`
4. **Thanh nhập liệu (Input Bar):**
   * Ô `<input>` + nút Gửi. Hỗ trợ nhấn `Enter` để gửi. Chặn gửi nếu chuỗi rỗng hoặc đang ở trạng thái `isLoading`.

### 5.4. Luồng xử lý chính trong Controller (`useFinanceController.ts`)
1. **Khởi tạo & Đổi User:** Khi `selectedUserId` thay đổi -> gọi `financeService.getUserProfile(userId)` -> nạp `budgets` từ `storageModel.loadBudgets(userId)` (nếu chưa có trong `localStorage` thì khởi tạo danh sách hạn mức mặc định của User đó) -> reset `messages` về lời chào mở đầu của User mới.
2. **Gửi tin nhắn (`sendMessage`):** Thêm ngay tin nhắn User vào state -> bật `isLoading = true` -> gọi `financeService.sendChatMessage(userId, text)` -> đi qua `responseNormalizer` -> thêm tin nhắn Bot vào state -> tắt `isLoading`.
3. **Xác nhận Hành động (`handleActionConfirm`):** Tìm tin nhắn theo `messageId` -> cập nhật `actionStatus = "confirmed"` -> gọi `budgetModel.upsertBudget(...)` (nếu trùng danh mục thì cập nhật hạn mức mới, chưa có thì thêm mới) -> lưu xuống `storageModel.saveBudgets(...)` -> cập nhật state `budgets` để Sidebar đổi ngay lập tức.
4. **Hủy Hành động (`handleActionCancel`):** Cập nhật `actionStatus = "cancelled"` trên tin nhắn tương ứng, không thay đổi Sidebar.

---

## 6. Chế độ Mock & Lưu trữ cục bộ

### 6.1. Biến môi trường (`.env`)

```env
VITE_USE_MOCK_API=true
VITE_API_URL=http://localhost:8000
VITE_API_TIMEOUT_MS=30000
```

* Khi `VITE_USE_MOCK_API=true`: Toàn bộ ứng dụng chạy qua `mockService.ts` với độ trễ giả lập `800ms`.
* Khi `VITE_USE_MOCK_API=false`: Chuyển sang gọi thật tới `VITE_API_URL` mà không cần sửa code ở View hay Controller.

### 6.2. Kịch bản dữ liệu Mock (`mockData.ts` & `mockService.ts`)
* Mỗi Persona có sẵn **10–15 giao dịch mẫu** mô phỏng từ `synthetic-bank-dataset`.
* Riêng `user_02` (Trần Thị B) bắt buộc có ít nhất 1 giao dịch giá trị lớn bất thường vào khung giờ khuya (`isAnomaly: true`) để demo tính năng phát hiện lừa đảo/bất thường.
* `mockService.ts` phân nhánh theo từ khóa trong câu hỏi (không phân biệt hoa/thường):
  * Chứa `"phân tích"` hoặc `"chi tiêu"` hoặc `"nhiều nhất"` -> trả `widget.type = "chart"` tính toán thật từ mảng `transactions` của User đang chọn.
  * Chứa `"hạn mức"` hoặc `"mục tiêu"` hoặc `"ngân sách"` -> trích xuất số tiền (mặc định `3000000` nếu không ghi rõ) và trả `widget.type = "action"`.
  * Chứa `"bất thường"` hoặc `"lừa đảo"` -> lọc các giao dịch `isAnomaly` của User để cảnh báo (hoặc báo an toàn nếu không có).
  * Các câu hỏi khác -> trả `widget.type = "none"` kèm lời khuyên tài chính dựa trên số liệu tổng chi của User.

### 6.3. Quy ước `localStorage` (`storageModel.ts`)
* **Key format:** `finbot_budgets_v1_{userId}` (VD: `finbot_budgets_v1_user_01`).
* Mọi thao tác `JSON.parse` / `localStorage.getItem` đều phải bọc trong `try/catch` để tránh lỗi khi dữ liệu trình duyệt bị hỏng hoặc chạy ở chế độ ẩn danh bị chặn storage.

---

## 7. Đặc tả Kiểm thử (Vitest & MCP E2E)

### 7.1. Unit & Integration Test bằng Vitest (`npm run test`)
Cấu hình `vitest.config.ts` dùng môi trường `jsdom`. Bắt buộc vượt qua 4 bộ test sau:
1. **`budgetModel.test.ts`:**
   * Tính đúng phần trăm chi tiêu; trả về `isWarning: true` khi đạt `>= 85%`.
   * Xử lý an toàn khi `limitAmount === 0` (không trả `NaN` hay `Infinity`).
   * Hàm `upsertBudget`: thêm mới khi danh mục chưa tồn tại, ghi đè đúng hạn mức mới khi danh mục đã tồn tại.
2. **`responseNormalizer.test.ts`:**
   * Map chính xác DTO `snake_case` của Backend sang `camelCase`.
   * Không crash và fallback đúng sang `widget.type = "none"` khi AI trả `widget: null`, `chartData: []`, hoặc thiếu `actionData.amount`.
3. **`storageModel.test.ts`:**
   * Lưu và đọc đúng dữ liệu theo từng `userId` tách biệt.
   * Không crash khi `localStorage` chứa chuỗi JSON lỗi.
4. **`useFinanceController.test.ts` (dùng `renderHook`):**
   * Đổi từ `user_01` sang `user_02` -> reset danh sách tin nhắn và tải đúng số dư của `user_02`.
   * Gửi tin nhắn tạo hạn mức -> gọi `handleActionConfirm` -> mảng `budgets` tăng thêm hoặc cập nhật đúng số tiền và `actionStatus` đổi thành `"confirmed"`.

### 7.2. Từ điển `data-testid` chuẩn cho MCP Browser Testing
Bắt buộc gắn đầy đủ các thuộc tính `data-testid` sau vào tầng View:

| `data-testid` | Phần tử UI | Mục đích kiểm thử MCP |
| :--- | :--- | :--- |
| `user-selector` | `<select>` đổi tài khoản mẫu | Kiểm tra đổi Persona |
| `sidebar-balance` | Text hiển thị Số dư | Đối chiếu số liệu sau khi đổi User |
| `sidebar-spent` | Text hiển thị Tổng chi | Đối chiếu số liệu sau khi đổi User |
| `budget-list` | Container danh sách hạn mức | Đếm số lượng hạn mức hiện có |
| `budget-item-{category}` | Thẻ hạn mức cụ thể | Xác nhận hạn mức mới xuất hiện sau khi bấm Đồng ý |
| `open-transactions-btn` | Nút "Xem lịch sử giao dịch" | Mở bảng giao dịch gốc |
| `transaction-modal` | Container popup bảng giao dịch | Kiểm tra dữ liệu bảng hiển thị & nút đóng |
| `close-transactions-btn` | Nút đóng Modal giao dịch | Đóng popup |
| `reset-chat-btn` | Nút "Làm mới chat" | Kiểm tra xóa lịch sử hội thoại |
| `message-list` | Vùng cuộn chứa tin nhắn | Đếm số tin nhắn User/Bot |
| `chat-loading-indicator` | Bong bóng trạng thái đang gõ | Xác nhận hiện loading khi chờ API |
| `widget-chart` | Khung biểu đồ trong tin nhắn | Xác nhận biểu đồ được render |
| `widget-action-card` | Thẻ xác nhận hành động | Xác nhận Action Card được render |
| `action-confirm-btn` | Nút "Đồng ý tạo" | Test hành động AI cập nhật vào Sidebar |
| `action-cancel-btn` | Nút "Hủy" | Test hủy thao tác không đổi Sidebar |
| `quick-prompt-0` .. `3` | 4 nút gợi ý câu hỏi nhanh | Test click gửi nhanh |
| `chat-input` | Ô nhập liệu tin nhắn | Test gõ câu hỏi tự do |
| `chat-send-btn` | Nút gửi tin nhắn | Gửi câu hỏi |

### 7.3. Kịch bản E2E chuẩn để chạy qua MCP
1. Mở trang -> xác nhận `sidebar-balance` có dữ liệu của `user_01`.
2. Click `quick-prompt-0` (*"Phân tích chi tiêu tháng này"*) -> chờ `widget-chart` xuất hiện trong `message-list`.
3. Click `quick-prompt-2` (*"Đặt hạn mức ăn uống 3 triệu giúp tôi"*) -> chờ `widget-action-card` xuất hiện -> click `action-confirm-btn` -> xác nhận `budget-item-Ăn uống` trên Sidebar cập nhật đúng hạn mức `3.000.000 đ`.
4. Reload trang (F5) -> xác nhận hạn mức vừa tạo vẫn còn nhờ `localStorage`.
5. Đổi `user-selector` sang `user_02` -> mở `open-transactions-btn` -> xác nhận có giao dịch bất thường trong `transaction-modal`.

---

## 8. Tiêu chuẩn hoàn thành & Triển khai (Deployment)

* `npm run build` không có lỗi TypeScript (`tsc --noEmit`) và không có warning nghiêm trọng.
* `npm run test` (Vitest) đạt **100% pass** trên toàn bộ test suite.
* Deploy thành công lên **Vercel** hoặc **Netlify** có đường link HTTPS truy cập công khai 24/7 phục vụ Ban giám khảo.
* Khi chuyển sang ghép Model AI thật: chỉ cần cập nhật `VITE_USE_MOCK_API=false` và điền `VITE_API_URL` trên bảng điều khiển biến môi trường của Vercel/Netlify, redeploy và chạy lại kịch bản MCP E2E để nghiệm thu.