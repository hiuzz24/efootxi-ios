# Online Friend Match Server (Self-Hosted)

Máy chủ Signaling API (HTTPS) + TURN/STUN (`coturn`) dùng cho chế độ Online Friend Match.
Toàn bộ cấu hình AWS riêng (`client.json`, `online.json`, token, chứng chỉ, IP) đã được loại bỏ khỏi mã nguồn mở.

## Triển khai trên VPS (Ubuntu 24.04)

1. Mở cổng Security Group / Firewall: `TCP 8443`, `TCP/UDP 3478`, `TCP 5349`, `UDP 49160-49259`.
2. Copy thư mục `online/server/` lên VPS và chạy:
   ```bash
   sudo bash setup_ec2.sh <YOUR_SERVER_IP>
   ```
3. Lấy file cấu hình `/etc/pes-no-public/client.json` từ VPS về máy local (không commit lên Git).
4. Kiểm tra kết nối:
   ```bash
   curl -k https://<YOUR_SERVER_IP>:8443/health
   python3 online/server/smoke_online.py --config path/to/client.json --output smoke-result.json
   ```
