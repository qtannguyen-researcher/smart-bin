# Hướng dẫn sử dụng Smartbin

Phần mềm chạy trên laptop `192.168.1.12`, mạng `192.168.1.0/24`. Máy vừa là broker MQTT, vừa là nút biên. Camera `192.168.1.7` chỉ để xem hình. Không nạp firmware mới và không mở `http://192.168.1.7/control?restart`.

Ba việc tách nhau:

- **Broker** nhận bản tin ở cổng `1883`.
- **Logger** ghi CSV, trả ACK, và mở trang giám sát.
- **Nút biên** phân loại ngay trên máy (LCD và còi giả lập), rồi mới gửi MQTT.

Quyết định loại rác không chờ mạng. Tắt broker thì LCD vẫn đổi. Bản tin chỉ đi khi Wi-Fi và broker đều sống.

## Chuẩn bị một lần

Trong thư mục `smartbin`:

```bash
cd smartbin
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
chmod +x broker/start.sh
```

Các lần sau chỉ cần:

```bash
cd smartbin
. .venv/bin/activate
```

Mọi lệnh bên dưới chạy trong thư mục này, sau khi đã kích hoạt `.venv`.

## Bật hệ thống

Mở ba terminal.

**Terminal 1, broker**

```bash
./broker/start.sh
```

Cửa sổ này đứng yên là broker đang nghe `0.0.0.0:1883`. Tắt bằng Ctrl-C.

**Terminal 2, logger**

```bash
python -m logger --broker 192.168.1.12 --listen 0.0.0.0 --http-port 18080
```

**Terminal 3, nút biên**

```bash
python -m edge serve --broker 192.168.1.12 --iface wlo1 --logger-url http://127.0.0.1:18080
```

Rồi mở:

- Giám sát: http://127.0.0.1:18080/
- Camera: http://127.0.0.1:8090/

Cổng 8080 trên máy này là pgAdmin, nên logger dùng 18080. Địa chỉ broker là `192.168.1.12`.

Khi nút biên nối được, terminal in `MQTT noi` và LCD chuyển từ `DANG NOI MQTT` sang `MQTT SAN SANG`.

## Phân loại một vật

Có hai cách, cùng một kết quả.

Trên terminal nút biên, gõ một dòng rồi Enter:

| Lệnh | Việc xảy ra |
|---|---|
| `huu_co` | Hữu cơ, thùng xanh, tắt còi |
| `tai_che` | Tái chế, thùng vàng, tắt còi |
| `khac` | Khác, thùng đỏ, tắt còi |
| `alarm` | Bật còi, gửi `alarm=true`. Chưa có loại nào thì ghi là `khac` |
| `full` | Đánh dấu thùng đầy |
| `available` | Đánh dấu thùng còn chỗ |

Trên http://127.0.0.1:8090/ , mô hình [uUg-HVyPX](https://teachablemachine.withgoogle.com/models/uUg-HVyPX/) đọc ảnh `http://192.168.1.7/capture`. Ba khung giống nhau và trên 70% thì gửi một lần: `TAICHE` vào thùng vàng, `KHONGTAICHE` vào thùng đỏ, `NGUYHAI` bật còi và ghi loại khác. `NEN` là nền, không gửi. Đưa vật ra khỏi khung rồi đưa vật mới vào thì mới ghi tiếp. Vẫn bấm được thùng bằng tay.

LCD đổi ngay, kể cả khi mất mạng. Dashboard cập nhật trong khoảng một giây: dòng chữ lớn là loại vừa xếp, thùng tương ứng có vạch màu, bảng dưới là các bản tin logger đã ghi.

Bấm cùng một lệnh hai lần trong 400 ms thì lần sau bị bỏ. Đó là lọc nhiễu. Đổi sang loại khác thì luôn được nhận.

`full` hoặc `available` khi chưa từng phân loại chỉ đổi LCD, không gửi MQTT, vì bản tin bắt buộc phải có loại rác.

## Đọc trang giám sát

http://127.0.0.1:18080/ trả lời câu: vật vừa vào thùng nào, và đường MQTT còn sống không.

- **LCD 16×2** là trạng thái cục bộ. `MAT KET NOI` nghĩa là mất Wi-Fi hoặc mất broker. Còi vẫn hiện riêng.
- **Broker sống / chết** là logger có đang nối được Mosquitto hay không.
- **Liên kết nút** là `nối`, `mất Wi-Fi`, hoặc `mất broker`.
- **Seq đã phát** là số thứ tự bản tin nút đã gửi. Phiên đo bắt đầu từ 1. Mất mạng không đưa số này về 0.
- **RSSI** là dBm đọc bằng `iw dev wlo1 link` đúng lúc gửi.
- **RTT** là mili-giây từ lúc gửi đến lúc nhận ACK, đo trên đồng hồ của nút. Ô trống là chưa có ACK hợp lệ.
- **Mất chiều đi** chỉ tính khi đã phát ít nhất một bản tin: `(đã phát − logger giữ) / đã phát`.
- Bảng **20 sự kiện cuối** là những gì logger đã ghi, mới nhất ở trên.

Hai số có thể lệch nhau một lúc: LCD đã đổi mà bảng chưa có dòng mới. Khi đó dòng dưới tiêu đề nói nút biên đã xếp loại, logger chưa ghi bản tin.

## Đo 100 bản tin tại một cự ly

Một phiên là một chỗ đứng, một mức QoS, đúng 100 bản tin, mỗi bản tin cách nhau 1 giây. Mang laptop tới mốc rồi mới chạy. Không gõ thêm lệnh trên trang camera trong lúc đo: trang đó bị khóa để không chen bản tin.

Để logger chạy sẵn ở terminal 2. Ở terminal 3, tắt `edge serve` (Ctrl-C) rồi chạy đo.

Mốc 2 m, QoS 0:

```bash
python -m edge measure --broker 192.168.1.12 --qos 0 --distance-m 2 \
  --run-id d2_q0 --count 100 --interval 1 --waste rotate --iface wlo1
```

Mốc 2 m, QoS 1, đổi tên phiên:

```bash
python -m edge measure --broker 192.168.1.12 --qos 1 --distance-m 2 \
  --run-id d2_q1 --count 100 --interval 1 --waste rotate --iface wlo1
```

Lặp cho 5 m, 10 m và 15 m. Mỗi lần một `--distance-m` và một `--run-id` mới, ví dụ `d5_q0`, `d5_q1`, `d10_q0`. `--run-id` chỉ dùng chữ, số, gạch ngang và gạch dưới.

`--waste rotate` lần lượt hữu cơ, tái chế, khác. Muốn giữ một loại thì `--waste huu_co` (hoặc `tai_che`, `khac`).

Chờ lệnh tự kết thúc, khoảng 100 giây cộng thời gian chờ ACK. Nút biên báo phiên cho logger trước bản tin đầu, nên không cần tắt logger giữa các mốc.

ACK chậm quá 2 giây thì bản tin đó không đưa vào RTT. Muốn cửa sổ 1 giây thì thêm `--ack-timeout-ms 1000`.

Sau mỗi phiên có ba file trong `data/`:

| File | Nội dung |
|---|---|
| `logger_<run_id>.csv` | Bản tin logger đã nhận, mỗi `(device_id, seq)` một dòng |
| `edge_<run_id>.csv` | Bản tin nút đã phát, kèm `rtt_ms` và `ack_timeout` |
| `outage_<run_id>.jsonl` | Mốc mất liên kết và lúc phân loại trong lúc mất |

`distance_m` và `run_id` không nằm trong JSON gửi đi. Chúng được gắn lúc ghi file.

Nếu `iw` không trả dòng `signal:`, ô RSSI của cả phiên để trống. Các cột khác vẫn tính.

## Ra bảng và biểu đồ

Khi đã có các phiên cần đưa vào báo cáo:

```bash
python -m analysis --data-dir data --out data/bang_4_3.md
```

`data/bang_4_3.md` là bảng: cự ly, QoS, tên phiên, gói gửi, gói nhận, packet loss, RSSI trung bình, RTT nhỏ nhất, lớn nhất, trung bình, độ lệch chuẩn, số ACK timeout.

`data/bang_4_3.svg` vẽ RTT trung bình kèm thanh SD, và RSSI theo cự ly. Nét liền là QoS 0, nét đứt là QoS 1.

Cách tính:

- Packet loss = (gói gửi − gói nhận) / gói gửi × 100. Gói nhận đã bỏ bản tin trùng seq.
- RTT chỉ lấy bản tin có ACK đúng hạn.
- ACK timeout đếm riêng, không cộng vào packet loss.
- Độ lệch chuẩn là SD mẫu. Phiên chỉ có một RTT hợp lệ thì ô SD để trống.

Phần mềm không điền số sẵn của Bảng 4.3 trong báo cáo. Bảng chỉ có phiên nào đã chạy.

## Thử mất broker

Làm khi `edge serve` đang chạy và đã phân loại ít nhất một lần. Nhớ số seq trên dashboard.

1. Ctrl-C ở terminal broker, hoặc `docker stop smartbin-mosquitto` nếu broker đang chạy bằng Docker.
2. Gõ `tai_che` hoặc bấm một thùng. LCD vẫn đổi loại, hàng dưới là `MAT KET NOI`. Seq không tăng, vì không có bản tin nào được gửi.
3. Bật lại broker: `./broker/start.sh`, hoặc chạy lại container. Khoảng 5 giây nút tự nối.
4. Phân loại lần nữa. Seq bằng số cũ cộng 1.

Ba mốc `link_down`, `local_classify`, `link_up` nằm trong `data/outage_<run_id>.jsonl`. Với `edge serve` không đặt `--run-id`, tên phiên là `interactive`.

## Sáu việc cần thấy khi kiểm tra

1. Mới bật: LCD `SAN SANG`, rồi nối MQTT.
2. Một lần bấm tạo một quyết định. Bấm lại ngay thì bị lọc.
3. Ba loại ra đúng chữ và đúng màu thùng trên dashboard.
4. `alarm` bật còi và có `true` trong CSV.
5. Logger nhận đủ `device_id`, `seq`, `waste_type`, `bin_status`, `alarm`, `rssi` trên topic `smartbin/BIN01/data`.
6. Mất broker vẫn phân loại cục bộ; nối lại thì seq tiếp tục, không về 0.

Topic xác nhận là `smartbin/BIN01/ack`. Trong payload, mã thiết bị là `BIN_01`.

## Việc cố ý không có

Không có TLS, không có mật khẩu MQTT, không có nhiều thùng cùng lúc, không có cảm biến đầy thật, không huấn luyện mô hình. Nhận dạng dừng ở nút bấm hoặc lệnh gõ.
