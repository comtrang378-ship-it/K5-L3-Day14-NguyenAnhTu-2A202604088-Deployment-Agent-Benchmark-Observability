# CP1 — Laptop khác môi trường thật (Development ≠ Production)

## 1. Mục tiêu

Chạy ứng dụng ở hai cấu hình Develop và Production, nhận diện anti-pattern trong bản Develop, rồi so sánh với bản Production dựa trên code và kết quả gọi HTTP thực tế.

## 2. Năm vấn đề phát hiện trong Develop

| STT | Vị trí | Vấn đề | Ảnh hưởng thực tế |
|---|---|---|---|
| 1 | `develop/app.py`, `OPENAI_API_KEY` và `DATABASE_URL` | Giá trị nhạy cảm được đặt trực tiếp trong source (key hiện là giá trị giả để minh họa). | Nếu dùng thông tin thật và push repo public, credentials có thể bị lộ; cần rotate key đã lộ. |
| 2 | `develop/app.py`, `DEBUG` và `MAX_TOKENS` | Cấu hình cố định, không đọc từ environment. | Khó thay đổi an toàn giữa local, staging và production. |
| 3 | `develop/app.py`, handler `/ask` | Dùng `print()` và in cả API key. | Log khó truy vấn tập trung; nếu dùng key thật thì log làm lộ secret. |
| 4 | `develop/app.py` | Không khai báo health/readiness endpoint. | Nền tảng không có endpoint phù hợp để kiểm tra liveness/readiness. |
| 5 | Khối `uvicorn.run()` trong `develop/app.py` | Host `localhost`, port `8000` và `reload=True` được đặt cố định. | Không nhận port do platform cấp; chỉ bind loopback và bật reload không phù hợp cho production. |

## 3. So sánh Develop và Production

| Tiêu chí | Develop | Production | Vì sao cần thay đổi? |
|---|---|---|---|
| Secrets | Có giá trị key/URL đặt trong source. | `config.py` đọc `OPENAI_API_KEY` và `AGENT_API_KEY` từ environment; nếu `ENVIRONMENT=production` mà thiếu `AGENT_API_KEY` thì app fail-fast. | Tách secrets khỏi source và cho phép cấu hình riêng theo môi trường. Lưu ý: `production/app.py` hiện chưa dùng `settings.api_key` để bảo vệ `/ask`; chỉ kiểm tra key có được cấu hình hay không. |
| Cấu hình | `DEBUG=True`, `MAX_TOKENS=500` cố định. | Settings tập trung trong `config.py`; host, port, debug, model, origins và environment lấy từ environment (có giá trị mặc định). | Dễ quản lý cấu hình nhất quán. `config.py` không gọi `load_dotenv()`, nên chỉ tạo file `.env` sẽ không tự nạp biến; cần export/set environment hoặc bổ sung cơ chế nạp dotenv. |
| Giao thức `/ask` | `POST /ask?question=Hello`; trả `{ "answer": ... }`. | `POST /ask` với JSON `{"question":"Hello"}`; trả question, answer và model. | Client phải dùng đúng request contract của từng app. Gửi JSON cho Develop thiếu query parameter sẽ nhận 422. |
| Logging | `print()`; có in key. | Dùng `logging` với format dạng JSON và không log key. Tuy nhiên, các message đã `json.dumps()` lại được chèn nguyên văn vào trường `msg`, nên một số dòng log có thể không phải JSON hợp lệ. | Dễ tập trung/phân tích log và tránh ghi secret; cần formatter escape message đúng cách để bảo đảm mỗi dòng là JSON hợp lệ. |
| Health/readiness | Không có `/health`, `/ready`, `/metrics`. | Có cả ba endpoint. `/health` là liveness; `/ready` trả 503 khi chưa sẵn sàng; `/metrics` hiện trả JSON metadata cơ bản, chưa phải định dạng Prometheus. | Orchestrator cần phân biệt process còn sống với app đã sẵn sàng nhận traffic. |
| Host/port | `localhost:8000` cố định. | Host mặc định `0.0.0.0`, port đọc từ `PORT` (mặc định 8000). | Nhận traffic ngoài container và tương thích port do nền tảng cấp. |
| Reload | Luôn bật. | Chỉ bật khi `DEBUG=true`. | Tránh reload ngoài ý muốn trong môi trường production. |
| Shutdown | Không có lifecycle/shutdown hook. | Có FastAPI lifespan và Uvicorn xử lý tín hiệu dừng; handler SIGTERM tùy chỉnh chỉ ghi log, chưa tự dọn tài nguyên bên ngoài. | Cho phép đóng tài nguyên trong lifespan; nếu app dùng DB/queue thật, cần thêm cleanup tương ứng. |

## 4. Kết quả chạy thử trên máy

Máy kiểm thử chạy Windows, Python 3.12.10. Cổng 8000 đã được Docker Desktop/WSL port forwarding sử dụng, nên hai app được chạy trên cổng cô lập `18080` và `18081` để tránh gọi nhầm service. Bản Develop có port cố định trong `app.py`, vì vậy khi kiểm thử cô lập đã khởi chạy đối tượng FastAPI bằng Uvicorn trên `18080`; bản Production chạy `python app.py` với `PORT=18081`.

| Bản chạy | Request | Kết quả |
|---|---|---|
| Develop | `GET /` | HTTP 200 |
| Develop | `POST /ask?question=Hello`, Windows mặc định (`cp1258`) | HTTP 500; `print()` response tiếng Việt gây lỗi encoding |
| Develop | `POST /ask?question=Hello`, `PYTHONUTF8=1` | HTTP 200 |
| Develop | `GET /health` | HTTP 404 |
| Develop | `POST /ask` với JSON body | HTTP 422 — endpoint yêu cầu `question` ở query string |
| Production (`ENVIRONMENT=production`, `DEBUG=false`) | `GET /`, `/health`, `/ready`, `/metrics` | HTTP 200 cho cả bốn endpoint sau khi app khởi động |
| Production | `POST /ask` với `{"question":"Hello"}` | HTTP 200 |
| Production | `POST /ask?question=Hello` không có JSON body | HTTP 500 — code gọi `request.json()` nhưng không xử lý trường hợp body rỗng |

Máy kiểm thử có `sys.stdout.encoding=cp1258`. Để gọi thành công Develop trong terminal này, bật UTF-8 cho process (ví dụ PowerShell: `$env:PYTHONUTF8="1"` trước khi chạy app). Khi tắt UTF-8, `print()` response tiếng Việt gây `UnicodeEncodeError` trong server và trả HTTP 500. Đây là vấn đề encoding/logging của bản demo, không phải request contract.

## 5. Kết luận

Bản Develop phù hợp để minh họa nhanh trên máy cá nhân nhưng không cấu hình linh hoạt, thiếu endpoint vận hành và có nguy cơ log secret. Bản Production cải thiện cấu hình, logging, health checks và khả năng chạy trong container/cloud. Tuy vậy, đây vẫn là ví dụ học tập: cần gửi đúng request contract, xử lý body không hợp lệ rõ ràng, thực sự áp dụng xác thực API key và cấu hình CORS/secrets phù hợp trước khi xem là sẵn sàng production.
