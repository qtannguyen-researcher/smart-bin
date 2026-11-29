| Cự ly (m) | QoS | Phiên | Gói gửi | Gói nhận | Packet loss (%) | RSSI TB (dBm) | RTT min (ms) | RTT max (ms) | RTT TB (ms) | SD (ms) | ACK timeout |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2 | 0 | livecheck | 5 | 5 | 0.00 | -52.4 | 7.67 | 19.98 | 14.89 | 4.62 | 0 |
| 2 | 1 | smoke_q1 | 8 | 8 | 0.00 | -53.0 | 13.80 | 56.20 | 22.67 | 13.70 | 0 |

Packet loss = (N_sent − N_received) / N_sent × 100, N_received đã khử trùng `(device_id, seq)`.
RTT = t_ack − t_send trên đồng hồ nút biên. Mẫu ACK timeout không vào RTT.
ACK timeout đếm riêng, không cộng vào packet loss chiều đi.
SD là độ lệch chuẩn mẫu (n − 1) trên các RTT hợp lệ. Một mẫu thì SD để trống.
RSSI trung bình bỏ qua cả cột nếu phiên có lần đọc `iw` không trả signal; ô đó là «—».
Bảng chỉ chứa phiên có trong `data/`. Không chép số liệu Bảng 4.3 của báo cáo.
