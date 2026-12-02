# HƯỚNG DẪN SỬ DỤNG: BỘ MOD PC7000 & ĐỒNG BỘ SAVE PES 2027 iOS

> **Ngày cập nhật:** 24/10/2026  
> **Phiên bản mod:** PC7000 Package Store Rebuild (Sửa triệt để lỗi đen nền thẻ cầu thủ)  
> **Áp dụng cho:** Cả 2 bản game trên iPhone:
> - **Bản Offline:** `jp.konami.pesactionmobile`
> - **Bản Online (PES - No Public):** `jp.konami.pesactionmobile.zero`

---

## 1. Tổng Quan Về Bản Mod Này

### Vấn đề đã được khắc phục:
- **Lỗi đen nền thẻ cầu thủ (như Neymar, Epic, Big Time):** Ở các bản dựng mod trước, bảng tài nguyên (Package Store) khai báo 0 package, dẫn đến game không tìm được liên kết tới 124 video asset nền thẻ (`/Content/Movies/PlayerCard`).
- **Khắc phục:** 
  - Đã tái cấu trúc và dựng lại hoàn chỉnh bảng nạp với **4.967 package** (khớp chuẩn 4.581 package chung với bộ gốc).
  - Giữ nguyên 100% giao diện mod mới và bộ trang phục thi đấu của **Đội tuyển Quốc gia Việt Nam**.
  - Đã tích hợp đủ 124 video/hiệu ứng nền thẻ động mà không làm đè hay xung đột ID tài nguyên.

---

## 2. Danh Sách Tệp & Mã Kiểm Tra (SHA-256)

Thư mục chuẩn: `D:\Telegram\files\pc7000_moi_sua_bang_package\`

| Tên tệp | Dung lượng | Mã SHA-256 | Chức năng |
| :--- | :--- | :--- | :--- |
| **`pc7000_mobile_ios.utoc`** | **2,136,455 bytes** | `db32d86a93943452cbc5cd43f7a2c6cb57225c0c009131fd6dca457dffdd2f2b` | Mục lục gói, chứa bảng nạp 4.967 package |
| **`pc7000_mobile_ios.ucas`** | **705,377,369 bytes** | `09316ed3945e3050555612b922f5c664f6ac852d62e088b8bb025d6675eea896` | Dữ liệu khối chứa giao diện, kit VN và nền thẻ |
| **`pc7000_mobile_ios.pak`** | **132,725,571 bytes** | `725ab4087f07d961438f4e083c0b079c3b60e504df6c50ea4e3e816aa5b6946c` | Gói video usm tài nguyên |

---

## 3. Hướng Dẫn Cài Đặt Vào iPhone

### Lưu ý bắt buộc:
1. **Thoát hẳn ứng dụng game** trên iPhone (vuốt tắt từ trình đa nhiệm App Switcher) trước khi thao tác chép file.
2. Giữ nguyên cáp kết nối USB ổn định.

---

### Cách 1: Nạp tự động bằng Python (Khuyên dùng - Nhanh & Chuẩn xác)

Chạy môi trường Python của dự án:
```powershell
& "D:\PES2027\device-tools\.venv\Scripts\python.exe" "D:\PES2027\device-tools\apply_package_store_to_zero.py"
```
*Script sẽ tự động kiểm tra, nạp đúng dung lượng và xác thực mã băm SHA-256 trên thiết bị.*

---

### Cách 2: Chép thủ công (Qua 3uTools, Filza hoặc ESign File Manager)

Sao chép cả 3 tệp (`.utoc`, `.ucas`, `.pak`) từ thư mục `D:\Telegram\files\pc7000_moi_sua_bang_package` vào **cả 2 vị trí** sau trong sandbox của mỗi ứng dụng:

#### Đối với Bản Offline (`jp.konami.pesactionmobile`):
- Thư mục 1: `/Documents/pak/`
- Thư mục 2: `/Documents/Efootxi-China-Data/pak/`

#### Đối với Bản Online (`jp.konami.pesactionmobile.zero`):
- Thư mục 1: `/Documents/pak/`
- Thư mục 2: `/Documents/Efootxi-China-Data/pak/`

*(Chọn "Ghi đè" / Replace all khi được hỏi).*

---

## 4. Hướng Dẫn Đồng Bộ Dữ Liệu Save (Offline ➡️ Online)

Khi bạn xếp đội hình hoặc quay (roll) cầu thủ mới ở bản Offline và muốn chuyển nguyên vẹn sang bản Online mà không cần cày lại:

### Dữ liệu bao gồm:
1. **Sơ đồ & Đội hình đã xếp:** `/Documents/SaveData/SYSTEM/SYSTEM000` (454 KB).
2. **Database cầu thủ đã sở hữu (283+ cầu thủ):**  
   `/Library/Application Support/Efootxi2027-China/release-1.3.2-r1303/gateway-release/outputs/efootball/local-club.sqlite3` (~62.8 MB).

### Lệnh đồng bộ tự động 1-click:
```powershell
& "D:\PES2027\device-tools\.venv\Scripts\python.exe" "D:\PES2027\device-tools\sync_save_off_to_on.py"
```

### Script thực hiện các bước chuẩn:
- Tự động sao lưu bản Online cũ về máy tính trước.
- Checkpoint toàn bộ giao dịch vào file database SQLite chính.
- Xóa các file log tạm `.sqlite3-wal` và `.sqlite3-shm` cũ để game nạp DB mới sạch sẽ.
- Dọn dẹp `InterruptGameFile.dat` để vào thẳng Menu chính, không bị lỗi tiếp tục trận dở.

---

## 5. Danh Mục Các Thư Mục Sao Lưu (Backup) Trên PC

Mọi trạng thái dữ liệu đều đã được lưu trữ an toàn:

- **Bộ PC7000 sửa Package Store mới nhất:**  
  [D:\Telegram\files\pc7000_moi_sua_bang_package](file:///D:/Telegram/files/pc7000_moi_sua_bang_package)
- **Bộ PC7000 trước khi sửa bảng package:**  
  [D:\Telegram\files\pc7000_moi_da_sua_nen_the](file:///D:/Telegram/files/pc7000_moi_da_sua_nen_the)
- **Bộ PC7000 nguyên bản trích từ điện thoại (584 MB):**  
  [D:\PES2027\backup_phone_pc7000_20261024](file:///D:/PES2027/backup_phone_pc7000_20261024)  
  [D:\Telegram\files\bo_pc7000_cu_tu_dien_thoai](file:///D:/Telegram/files/bo_pc7000_cu_tu_dien_thoai)
- **Bản sao lưu Save Online trước khi đồng bộ:**  
  [D:\PES2027\backup_online_save_20261024_1535](file:///D:/PES2027/backup_online_save_20261024_1535)

---

## 6. Xử Lý Sự Cố Thường Gặp

| Triệu chứng | Nguyên nhân | Cách xử lý |
| :--- | :--- | :--- |
| **Thẻ cầu thủ vẫn bị đen nền** | Game đọc nhầm file pak trong cache cũ hoặc game chưa tắt hẳn | Tắt hẳn game từ đa nhiệm. Đảm bảo file trong cả `/Documents/pak` và `/Documents/Efootxi-China-Data/pak` đều khớp kích thước 705.4 MB. |
| **Bản Online không hiện đội hình vừa xếp** | Chưa chép đè `SYSTEM000` hoặc chưa xóa `InterruptGameFile.dat` | Chạy lại `sync_save_off_to_on.py` để đồng bộ lại file `SYSTEM000`. |
| **Game báo lỗi dữ liệu khi mở** | File `-wal` của SQLite xung đột với file `.sqlite3` | Xóa 2 file `local-club.sqlite3-wal` và `local-club.sqlite3-shm` trong thư mục `outputs/efootball/`. |
