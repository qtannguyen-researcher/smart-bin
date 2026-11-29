# Smartbin

Cách vận hành từng bước nằm ở [HUONG_DAN.md](HUONG_DAN.md).

Phần mềm là kết quả thực nghiệm theo kiến trúc báo cáo *Phát triển mô hình phân loại rác thông minh theo hướng xử lý biên và truyền thông không dây MQTT* (COSC63050). Chạy trên laptop `192.168.1.12`, WLAN `192.168.1.0/24`.

Nút biên phân loại tại chỗ (LCD 16×2 và còi giả lập), rồi mới publish MQTT. Logger ghi CSV, khử trùng `(device_id, seq)` và trả ACK. RTT đo bằng đồng hồ của nút biên.

Không nạp firmware mới. Không gọi `/control?restart` trên camera `192.168.1.7`. Không bật TLS.

## Cài

```bash
cd smartbin
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
chmod +x broker/start.sh
```

Broker dùng lệnh `mosquitto` nếu đã cài, không thì Docker (`eclipse-mosquitto:2`).

## Chạy

Ba tiến trình, mỗi cái một terminal, thư mục làm việc là `smartbin/`.

```bash
./broker/start.sh
```

```bash
. .venv/bin/activate
python -m logger --broker 192.168.1.12 --listen 0.0.0.0 --http-port 18080
```

```bash
. .venv/bin/activate
python -m edge serve --broker 192.168.1.12 --iface wlo1 --logger-url http://127.0.0.1:18080
```

- Dashboard: http://127.0.0.1:18080/
- Camera (luồng `http://192.168.1.7:81/stream`): http://127.0.0.1:8090/
- Lệnh trên stdin của nút biên: `huu_co`, `tai_che`, `khac`, `alarm`, `full`, `available`

Topic dữ liệu `smartbin/BIN01/data`. Topic ACK `smartbin/BIN01/ack`. `device_id` trong payload là `BIN_01`.

## Gắn nhãn cự ly và đo 100 bản tin

Một phiên là một cự ly, một mức QoS, `N_sent = 100`, chu kỳ 1 giây. Mang máy tới mốc rồi chạy. Logger nhận `run_id` do nút biên báo trước khi phát.

QoS 0, mốc 2 m:

```bash
python -m logger --broker 192.168.1.12
```

```bash
python -m edge measure --broker 192.168.1.12 --qos 0 --distance-m 2 \
  --run-id d2_q0 --count 100 --interval 1 --waste rotate --iface wlo1
```

QoS 1, cùng cách, đổi `--qos 1` và `--run-id` (ví dụ `d2_q1`). Lặp cho 5 m, 10 m, 15 m. `--ack-timeout-ms` mặc định 2000, có thể đặt 1000.

`--waste rotate` xoay hữu cơ / tái chế / khác. `--waste huu_co` giữ một loại.

CSV:

- `data/logger_<run_id>.csv` — `ts_server`, `device_id`, `seq`, `waste_type`, `bin_status`, `alarm`, `rssi`, `qos`, `distance_m`, `run_id`
- `data/edge_<run_id>.csv` — `seq`, `t_send`, `t_ack`, `rtt_ms`, `ack_timeout`, `rssi`, `link`, …
- `data/outage_<run_id>.jsonl` — mốc mất liên kết, phân loại cục bộ lúc mất, mốc nối lại

`distance_m` và `run_id` không nằm trong payload. RSSI đọc bằng `iw dev wlo1 link` lúc publish. Nếu lệnh không trả `signal`, RSSI ghi trống và cả cột RSSI của phiên bị đánh dấu không hợp lệ.

Bản tin QoS 1 gửi lại cùng `(device_id, seq)` không tăng `N_received`. ACK vẫn được phát lại để nút ghép gói nếu ACK trước bị mất.

## Thống kê

```bash
python -m analysis --data-dir data --out data/bang_4_3.md
```

Ra bảng markdown (cự ly, QoS, phiên, gói gửi, gói nhận, packet loss, RSSI trung bình, RTT min/max/trung bình, SD, ACK timeout) và `data/bang_4_3.svg`. Không điền số của Bảng 4.3 trong báo cáo.

- Packet loss = (N_sent − N_received) / N_sent × 100, sau khử trùng seq
- RTT = t_ack − t_send trên đồng hồ nút. Mẫu ACK timeout không vào RTT
- ACK timeout đếm riêng, không cộng vào packet loss chiều đi
- SD là độ lệch chuẩn mẫu trên RTT hợp lệ

## Sáu kịch bản

1. Khởi động: LCD `SAN SANG` / `DANG NOI MQTT`, rồi nối broker.
2. Một sự kiện, một quyết định. Sự kiện lặp trong 400 ms bị bỏ.
3. `huu_co`, `tai_che`, `khac` ra đúng nhãn và đúng thùng xanh / vàng / đỏ trên dashboard.
4. `alarm` bật còi và ghi `alarm=true` trong CSV.
5. Logger nhận đủ trường trên `smartbin/BIN01/data`.
6. Tắt broker hoặc rời Wi-Fi: phân loại cục bộ vẫn ra LCD. Nút thử lại mỗi 5 giây. `seq` không quay về 0. Không gửi bù hàng đợi.

Mốc của kịch bản 6 nằm trong `data/outage_<run_id>.jsonl` (`link_down`, `local_classify`, `link_up`).

## Kiểm tra nhanh

```bash
python -m unittest tests.test_logic
```

## Ngoài phạm vi

TLS, mật khẩu MQTT, nhiều nút, cảm biến đầy, nắp, hộp che mạch, huấn luyện mô hình. Camera chỉ là nguồn hình. Người vận hành chọn nhóm trên trang camera.
