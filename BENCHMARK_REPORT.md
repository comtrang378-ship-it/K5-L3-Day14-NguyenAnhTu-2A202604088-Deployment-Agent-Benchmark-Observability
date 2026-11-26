# Benchmark & Observability Report — Day 14

**Họ tên:** Chưa điền  
**Ngày chạy:** 2026-11-26  
**Môi trường:** Windows, Python 3.12.10; local agent, MOCK_SLOW_RATE=0.03 except where noted. Docker Engine 29.9.3; Docker Desktop backend đang lỗi ghi filesystem.

## 1. SLO của agent

| SLI | SLO | Lý do chọn ngưỡng này |
|---|---:|---|
| p95 latency /ask | ≤ 500 ms | Bắt phần lớn trải nghiệm người dùng và phản ánh tail latency tốt hơn mean. |
| Error rate /ask | ≤ 2% | Giới hạn request thất bại ở mức thấp trong benchmark. |
| Accuracy trên golden dataset | ≥ 100% (quality gate cuối) | Dataset cố định 23 câu; gate cuối yêu cầu tất cả câu đúng, không regression so với baseline v2. |

## 2. Benchmark hiệu năng (develop, load_test.py)

### 2.1 Concurrency vs latency (agent v2)

| Concurrency | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error rate | SLO |
|---:|---:|---:|---:|---:|---:|---|
| 1 | 3.90 | 216.9 | 263.1 | 1715.9 | 0.67% | PASS |
| 10 | 38.07 | 202.0 | 676.3 | 1691.2 | 1.33% | FAIL (p95) |
| 50 | 58.96 | 297.8 | 1781.2 | 2130.8 | 0.67% | FAIL (p95) |
| 100 | 40.17 | 1276.5 | 4620.1 | 5359.1 | 1.67% | FAIL (p95) |

**Nhận xét:** RPS không tăng tuyến tính. Nó tăng tới concurrency 50 rồi giảm ở 100; thời gian p95/p99 tăng mạnh do tranh chấp tài nguyên và các request chậm, còn mock server và máy local có giới hạn xử lý. SLO p95 là 500 ms, error-rate là 2%.

### 2.2 Tail latency

| MOCK_SLOW_RATE | avg (ms) | p95 (ms) | p99 (ms) |
|---:|---:|---:|---:|
| 0 | 253.7 | 495.5 | 1710.0 |
| 0.03 (mặc định) | 278.6 | 515.5 | 1716.4 |
| 0.1 | 233.5 | 478.0 | 530.3 |

**Nhận xét:** Với 300 request mỗi lượt, slow injection mang tính ngẫu nhiên nên kết quả không tăng đơn điệu; lượt 0.1 tình cờ có p99 thấp hơn. Trong vận hành, percentile cao nhạy với request chậm ở tail hơn average; average có thể che khuất nhóm request rất chậm. Cần tăng số lần/lượng mẫu để kết luận định lượng về các tỷ lệ slow khác nhau.

## 3. Benchmark chất lượng (develop, eval/run_eval.py)

| Chỉ số | Agent v1 | Agent v2 | Agent v2 sau sửa KB |
|---|---:|---:|---:|
| Accuracy | 4.3% (1/23) | 91.3% (21/23) | 100% (23/23) |
| Avg tokens / câu | 56.5 | 109.3 | 114.2 |
| Tổng cost (USD) | 0.000396 | 0.000764 | 0.000795 |
| Cost / câu đúng (USD) | 0.00039555 | 0.00003639 | 0.00003456 |
| Quality gate | FAIL (baseline v1) | PASS (≥80%, không regression) | PASS (≥100%, không regression) |

**Những câu v2 trả lời sai ban đầu và cách sửa:**

| ID | Keyword bị thiếu | Đã sửa gì |
|---|---|---|
| security-02 | token, hết hạn, chữ ký | Thêm KB giải thích JWT/API key, token, thời hạn hết hạn và chữ ký. |
| scaling-03 | cpu, memory, custom metrics | Thêm KB về Kubernetes HPA scale theo CPU, memory và custom metrics. |

**Trade-off:** V2 tăng accuracy đáng kể nhưng dùng gần gấp đôi token trung bình so với v1. Cost trên mỗi câu đúng giảm vì v2 trả lời đúng nhiều câu hơn. Chỉ số latency có tail ngẫu nhiên; lượt eval sau sửa KB có p95 cao bất thường do một request slow, vì vậy cần nhiều lần đo trước kết luận latency.

**CI quality gate:** Đưa lệnh sau vào GitHub Actions sau khi service agent đã sẵn sàng; run_eval.py trả exit code khác 0 khi accuracy dưới ngưỡng hoặc có regression, làm job fail và chặn merge:

    python eval/run_eval.py --url http://localhost:8002 --min-accuracy 1.0 --baseline reports/eval_v2.json --out reports/eval_ci.json

Đã chạy thành công với exit code 0: Quality gate (accuracy ≥ 100%, không regression): PASS.

## 4. Observability stack (production) — chưa thực hiện

Docker Engine 29.9.3 truy cập được ngoài sandbox. Lệnh Compose build/pull đã thử nhưng thất bại khi Docker Desktop báo read-only file system lúc ghi image layer; `docker compose ps -a` xác nhận không có container. Do đó không có dữ liệu thật để điền trace, alert, log hoặc ảnh chụp.

### 4.1 Bằng chứng

- [ ] Dashboard Grafana khi đang có tải
- [ ] Trace chậm trong Jaeger
- [ ] Trace lỗi trong Jaeger và JSON log có cùng trace_id
- [ ] Ảnh Prometheus Alerts với ít nhất hai alert cùng firing (prometheus-alert-firing.png)

### 4.2 Thí nghiệm phá hệ thống

Chưa chạy — cần Docker Engine hoạt động. Thời gian tới lúc alert firing và tên alert cần ghi trực tiếp trong lúc thực nghiệm.

### 4.3 Debug bằng trace

Chưa có trace_id hoặc log JSON vì stack chưa chạy.

## 5. Benchmark scaling (production, Locust headless)

| Số instance | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Failures |
|---:|---:|---:|---:|---:|---:|
| 1 | Chưa đo | — | — | — | — |
| 3 | Chưa đo | — | — | — | — |

Chưa chạy Locust vì Docker Desktop không ghi được image layer (read-only file system) nên stack không được tạo. Sau khi backend Docker ổn định, dùng Locust headless theo CP8 để tạo scale_1_stats.csv và scale_3_stats.csv; chỉ điền bảng từ các CSV đó.

## 6. Kết luận

1. Percentile p95/p99 cho thấy tail latency mà average có thể che khuất.
2. So sánh cost trên mỗi câu đúng phản ánh giá trị chất lượng của phiên bản tốt hơn cost trên mỗi câu bất kể đúng sai.
3. Concurrency cao không đảm bảo throughput tăng tuyến tính; cần đo cùng latency và error rate.

Nếu đưa agent này lên production, tôi sẽ bổ sung alert cho quality regression, cost budget và saturation của worker/queue, đồng thời giữ trace_id xuyên suốt log và trace.
