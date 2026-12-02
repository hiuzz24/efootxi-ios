# EFOOTXI (PES 2027 ZIRU MOD iOS) - HƯỚNG DẪN KỸ THUẬT & MỞ KHÓA 120 FPS

> **Dự án:** eFootXI / PES 2027 Offline Mod Engine cho iOS  
> **Nền tảng:** iOS 15.0+ (Tối ưu hóa ProMotion 120Hz cho iPhone 13 Pro - 16 Pro Max, iPad Pro)  
> **Kiến trúc:** ARM64 (Unreal Engine 4.26 Mobile + Metal Graphics API)  
> **Phiên bản:** Release 1.1.2 / 1.3.2 (Hỗ trợ cả bản Offline và Online Zero)

---

## MỤC LỤC
1. [Tổng Quan Về Bản Mod Efootxi](#1-tổng-quan-về-bản-mod-efootxi)
2. [Kiến Trúc & Chi Tiết Kỹ Thuật Hệ Thống](#2-kiến-trúc--chi-tiết-kỹ-thuật-hệ-thống)
3. [Cơ Chế Hoạt Động Của 120 FPS Trên iOS (Deep-Dive)](#3-cơ-chế-hoạt-động-của-120-fps-trên-ios-deep-dive)
4. [Hướng Dẫn Cấu Hình & Kích Hoạt 120 FPS](#4-hướng-dẫn-cấu-hình--kích-hoạt-120-fps)
5. [Cấu Trúc Dữ Liệu & Hướng Dẫn Cài Đặt](#5-cấu-trúc-dữ-liệu--hướng-dẫn-cài-đặt)
6. [Xử Lý Sự Cố (Troubleshooting) & Tối Ưu Hóa](#6-xử-lý-sự-cố-troubleshooting--tối-ưu-hóa)

---

## 1. TỔNG QUAN VỀ BẢN MOD EFOOTXI

**Efootxi** là bản tùy biến và mở khóa toàn diện của eFootball (trước đây là PES Mobile) dành cho hệ điều hành iOS, chuyển giao tinh hoa từ bản mod nổi tiếng *Ziru Offline Android* sang kiến trúc hệ thống của Apple:

* **Mô phỏng Server Ngoại Tuyến Cục Bộ (Local Offline Server):** Toàn bộ các API yêu cầu xác thực máy chủ Konami được điều hướng về engine mô phỏng viết bằng C++ nhúng sẵn trong ứng dụng, cho phép truy cập đầy đủ các tính năng kể cả khi không có kết nối Internet.
* **Bộ sưu tập Cầu thủ Full Epic / Big Time / Legend:** Tích hợp sẵn hàng trăm cầu thủ huyền thoại đỉnh cao (Ronaldo R9, Zidane, Messi Big Time, Neymar, Ronaldinho,...) với bảng chỉ số, kỹ năng booster được cấu hình chuẩn xác.
* **Tùy biến Giao diện, Kit & Bình luận:** Tích hợp bộ áo đấu Đội tuyển Quốc gia Việt Nam, giao diện người dùng mới, hệ thống thẻ bài động (124+ video nền thẻ `PlayerCard`) và hỗ trợ gói bình luận Tiếng Việt bản quyền.
* **Mở khóa Đồ Họa & Tần Số Quét Cao (120 FPS):** Phá bỏ giới hạn 60 FPS mặc định của Unreal Engine 4 trên iOS, tận dụng tối đa màn hình 120Hz ProMotion của các dòng iPhone Pro.

---

## 2. KIẾN TRÚC & CHI TIẾT KỸ THUẬT HỆ THỐNG

### 2.1. Dynamic Library Injection (`ZiruOffline.dylib`)
Bản mod hoạt động dựa trên cơ chế nạp động thư viện (`LC_LOAD_DYLIB`) được vá trực tiếp vào Mach-O header của executable `PESmobile`:
* **Hooking Objective-C Runtime:** Sử dụng kỹ thuật Method Swizzling để can thiệp vào các phương thức vòng đời ứng dụng trong `IOSAppDelegate` (`didFinishLaunchingWithOptions`, `applicationDidBecomeActive`,...).
* **Intercept Network Layer:** Đánh chặn trực tiếp các lớp mạng native của Konami:
  - `HttpImplAsyncRequest::SetRequest`
  - `HttpImplRequest::SetRequest`
  - `HttpImpl2Request::SetRequest`
  Mọi request gửi tới máy chủ Konami được bộ điều phối URL (`zsv::OfflineServer::redirectUrl`) bắt giữ và định tuyến nội bộ, trả về các gói tin mã hóa chuẩn MessagePack (`serveJsonAsEncryptedMsgPack`).

### 2.2. Điều Hướng Đường Dẫn Bộ Nhớ (I/O Redirection)
Trong bản gốc của eFootball iOS, các tệp dữ liệu lớn (`.cpk`, `.pak`, `.utoc`, `.ucas`) được đóng gói tĩnh trong `AppBundle/`. Để người dùng có thể tùy biến mà không cần đóng gói lại toàn bộ IPA dung lượng lớn:
* Can thiệp hàm native `basic::PathGet(PathType)` tại offset `0x1000155BC` và `0x10001561C`:
  - Đổi thanh ghi trỏ đường dẫn từ `AppBundlePath` (`x20`) sang `DocumentsPath` (`x21`).
  - Toàn bộ dữ liệu mod được đọc trực tiếp từ `/Documents/pak/` và `/Documents/cpk/` trong Sandbox.

### 2.3. Bảng Vá Nhị Phân ARM64 Trực Tiếp (Binary Patches)
Để đảm bảo trải nghiệm liền mạch và loại bỏ các lỗi phát sinh từ client gốc:
1. **Bypass Điều khoản EULA & Quyền riêng tư:**
   - Patch `UUEMenuEulaAgree::IsSkip` (`0x100CD1618`): Trả về `1` (True) vô điều kiện.
   - Patch `onlinemode::UtilityEula::SetupBeforeEulaAgree` (`0x1048AB730`): Ép cờ kiểm tra về `0` để vào thẳng Menu không bao giờ bị popup chặn.
2. **Ngăn Crash Observer Camera & Stadium Task:**
   - Sửa lỗi con trỏ null `x19 == 0` trong `IMatchDataStoreObserver::execMatchCameraTypeChanged` (`0x1014D52E0`) qua một đoạn mã trampoline nhảy an toàn.
   - Sửa lỗi crash tải sân vận động tại `AddStadiumDlTask::Bind` (`0x1046FE0B0`).
3. **Mở khóa Tên In Lưng Áo & Format Title Case:**
   - Kích hoạt cờ `SetUniformName` (`actor + 0xf10`).
   - Tái cấu trúc hàm `ConvertAllCaps` (`0x1046D2E0C`) để tên cầu thủ hiển thị dạng viết hoa chữ cái đầu (Title Case) thay vì in hoa toàn bộ.
4. **Mở khóa Chọn Sân Vận Động Thực Tế:**
   - NOP lệnh rẽ nhánh điều kiện tại `GetSelectableStadium` (`0x104892B08`).

---

## 3. CƠ CHẾ HOẠT ĐỘNG CỦA 120 FPS TRÊN IOS (DEEP-DIVE)

Để đưa eFootball chạy thực tế ở **120 FPS** trên iOS là một bài toán kỹ thuật phức tạp, bởi Unreal Engine 4 và iOS ProMotion có đến **5 lớp rào cản độc lập**. Efootxi xử lý triệt để cả 5 tầng này:

```
[Màn Hình 120Hz ProMotion]
          ▲
          │ (120 Hz Sync)
[Tầng 1: Metal Viewport FramePace] ──► Patch bEnableDynamicMaxFPS (__DATA 0x10716a062)
          ▲
          │ (120 Hz Target)
[Tầng 2: CADisplayLink Hooks]      ──► Swizzle setPreferredFrameRateRange(60, 120, 120)
          ▲
          │ (t.MaxFPS=120)
[Tầng 3: Engine Tick Rate]         ──► Documents/ue4commandline.txt & FCommandLine::Set
          ▲
          │ (Mode 0: 60 -> 120)
[Tầng 4: Binary FrameRate Table]   ──► Patch FrameRateController (0x1057461F8)
          ▲
          │ (UI String Display)
[Tầng 5: In-game Menu UI]          ──► Hook StringDataManager::GetString -> "120 fps"
```

### Tầng 1: Khóa Pacing Tại Metal Renderer (`GetFramePace`)
* **Bản chất vấn đề:** Trong renderer Metal của Unreal Engine 4 (`FMetalViewport::Present`), mỗi khung hình được gửi lên màn hình kèm theo tham số:
  $$\text{afterMinimumDuration} = \frac{1}{\text{FIOSPlatformRHIFramePacer::GetFramePace()}}$$
  Hàm `GetFramePace` (offset `0x101aee720`) chỉ trả về tần số quét thực của màn hình chia cho `SyncInterval` nếu biến `[/Script/IOSRuntimeSettings.IOSRuntimeSettings] bEnableDynamicMaxFPS` trong `DefaultEngine.ini` bằng `true`.
  Tuy nhiên, eFootball **không kích hoạt cờ này**. Do đó, `GetFramePace` luôn trả về giá trị cứng là **60 FPS**! Hệ quả là mỗi khung hình bị giữ tối thiểu $16.7\text{ ms}$, khiến game **không bao giờ vượt quá 60 FPS**, dù bạn có chỉnh bất kỳ lệnh console nào.
* **Giải pháp trong Dylib:** `GetFramePace` lưu cache giá trị đã đọc từ ini vào 2 byte trong phân vùng `__DATA` (offset tĩnh `0x10716a062` = giá trị, `0x10716a063` = cờ "đã nạp"). Mod can thiệp trực tiếp bằng cách ghi đè bộ nhớ runtime:
  ```cpp
  intptr_t slide = _dyld_get_image_vmaddr_slide(0);
  volatile uint8_t* cached = (volatile uint8_t*)(0x10716a062 + slide);
  cached[0] = 1;  // bEnableDynamicMaxFPS = true
  cached[1] = 1;  // Xác nhận giá trị đã được đọc
  ```
  Nhờ đó, tốc độ đẩy khung của Metal được mở bung hoàn toàn theo tần số của màn hình (`UIScreen.mainScreen.maximumFramesPerSecond`).

### Tầng 2: Khống Chế Bộ Điều Phối Khung Hình iOS (`CADisplayLink`)
* **Bản chất vấn đề:** iOS điều phối việc vẽ đồ họa bằng `CADisplayLink`. Trên các màn hình ProMotion, nếu game chỉ thiết lập `preferredFramesPerSecond = 60`, iOS sẽ tự động giới hạn rendering ở 60Hz.
* **Giải pháp trong Dylib:** Hook 3 phương thức cốt lõi của `CADisplayLink`:
  1. `hookSetPreferredFramesPerSecond`: Ép FPS mục tiêu lên 120.
  2. `hookDisplayLinkWithTarget`: Khởi tạo link ban đầu với `preferredFramesPerSecond = maxFps`.
  3. `hookSetPreferredFrameRateRange` (Dành riêng cho iOS 15+ ProMotion):
     ```objc
     CAFrameRateRange range;
     range.minimum = 60.0f;
     range.maximum = maxFps;   // 120.0f
     range.preferred = maxFps; // 120.0f
     self.preferredFrameRateRange = range;
     ```
     Cấu hình này ngăn không cho iOS tự động tụt tần số quét về 30Hz/60Hz trong các pha bóng nhanh hoặc khi pin ấm.

### Tầng 3: Engine Tick Rate Cap (`t.MaxFPS=120`)
* **Cơ chế:** Unreal Engine sử dụng CVar `t.MaxFPS` để giới hạn số vòng lặp `Tick()` của main thread mỗi giây.
* **Giải pháp:**
  - Cơ chế chính: Ngay khi nạp dylib, mod tự động tạo file `Documents/ue4commandline.txt` chứa tham số `-t.MaxFPS=120` trước khi Engine khởi tạo.
  - Cơ chế dự phòng: Gọi trực tiếp hàm nội bộ `FCommandLine::Set` (`0x101825828 + slide`) hoặc `FCommandLine::Append` (`0x101825d60 + slide`) bằng chuỗi `UTF-16` để đảm bảo cờ `t.MaxFPS=120` được áp dụng 100%.

### Tầng 4: Sửa Bảng Tốc Độ Khung Hình Game (`FrameRateController`)
Game quản lý các mức FPS trong file thực thi qua một mảng cấu trúc 4 phần tử tại địa chỉ `0x1057461F8`:
* **Bảng gốc:**
  - `Mode 0: 60 FPS (0x0000003C)`
  - `Mode 1: 30 FPS (0x0000001E)`
  - `Mode 2: 20 FPS (0x00000014)`
  - `Mode 3: 15 FPS (0x0000000F)`
* **Bảng đã patch của Efootxi:**
  - `Mode 0: 120 FPS (0x00000078)` 🌟
  - `Mode 1: 90 FPS (0x0000005A)`
  - `Mode 2: 60 FPS (0x0000003C)`
  - `Mode 3: 30 FPS (0x0000001E)`

### Tầng 5: Trampoline UI Menu (Hiển thị nhãn 120 FPS)
* Game hiển thị các lựa chọn cài đặt bằng cách gọi `stringdb::StringDataManager::GetString(strId)`.
* Efootxi đặt một bộ trampoline tại vùng dead code của `SetupBeforeEulaAgree` (`0x1048AB758`), can thiệp hàm `GetString` (`0x104B73B80`). Khi phát hiện ID chuỗi FPS tương ứng, hệ thống lập tức trả về các con trỏ chuỗi: `"120 fps"`, `"90 fps"`, `"60 fps"`, `"30 fps"`. Người chơi sẽ nhìn thấy chính xác nhãn **120 fps** trong menu Cài đặt đồ họa.

### Tầng 6: Bộ Đo FPS Độc Lập & Chống Khựng (Stuttering Mitigation)
* **Fps Meter:** Dylib swizzle method `-[CAMetalLayer nextDrawable]`. Mỗi khi GPU Metal sẵn sàng một frame để hiển thị, biến nguyên tử đếm frame tăng lên và in ra log console mỗi 10 giây:
  `[FPS] 119.8 drawables/s (screen max 120 Hz)`
* **Tối ưu Frame Pacing:** Loại bỏ các cờ can thiệp render thread nguy hiểm như `-r.FinishCurrentFrame=0`, giữ nhịp render mượt mà và triệt tiêu hiện tượng micro-stutter (khựng khung hình ngắn).

---

## 4. HƯỚNG DẪN CẤU HÌNH & KÍCH HOẠT 120 FPS

### 4.1. Điều Kiện Cần Về Phần Cứng & Hệ Điều Hành
1. **Thiết bị hỗ trợ:** Thiết bị phải có màn hình **Apple ProMotion 120Hz**:
   - iPhone: iPhone 13 Pro, 13 Pro Max, 14 Pro, 14 Pro Max, 15 Pro, 15 Pro Max, 16 Pro, 16 Pro Max.
   - iPad: iPad Pro 10.5", 11" (tất cả các đời), iPad Pro 12.9" (Gen 2 trở lên).
   *(Lưu ý: Đối với các dòng iPhone tiêu chuẩn như iPhone 13, 14, 15 thường, màn hình phần cứng chỉ đạt tối đa 60Hz, hệ thống sẽ tự động ghim ở mức 60Hz ổn định).*
2. **Kiểm tra thiết lập iOS:**
   - **Tắt chế độ Tiết kiệm pin (Low Power Mode):** Vì khi bật Tiết kiệm pin, iOS tự động ép trần màn hình ProMotion về 60Hz.
   - **Kiểm tra Giới hạn tốc độ khung hình:**  
     Vào `Cài đặt (Settings)` ➡️ `Trợ năng (Accessibility)` ➡️ `Chuyển động (Motion)` ➡️ Đảm bảo tùy chọn **Giới hạn tốc độ khung hình (Limit Frame Rate)** đang được **TẮT**.

### 4.2. Thao Tác Kích Hoạt Trong Game
1. Mở ứng dụng game **PES 2027 / Efootxi**.
2. Tại màn hình chính hoặc màn hình tiêu đề, bấm vào biểu tượng dấu 3 gạch hoặc icon cài đặt ➡️ Chọn **Cài đặt hiển thị / đồ họa (Graphics Settings)**.
3. Tìm đến mục **Tốc độ khung hình (Frame Rate)**:
   - Bạn sẽ nhìn thấy 4 tùy chọn: **120 fps**, **90 fps**, **60 fps**, **30 fps**.
   - Nhấn chọn **120 fps**.
4. Chọn chất lượng đồ họa phù hợp (Khuyên dùng: **Chuẩn / Standard** hoặc **Cao / High** tùy nhiệt độ máy).
5. Xác nhận lưu cài đặt và vào trận đấu để tận hưởng tốc độ 120 FPS mượt mà tuyệt đối.

---

## 5. CẤU TRÚC DỮ LIỆU & HƯỚNG DẪN CÀI ĐẶT

### 5.1. Cấu Trúc Thư Mục Dữ Liệu Trên iPhone (Sandbox)
Khi kết nối iPhone với PC qua công cụ quản lý tệp (3uTools, ESign, Filza), các tệp mod được đặt tại:

```
[Sandbox của App]/
├── Documents/
│   ├── pak/                        <-- Chứa bộ file pc7000 (giao diện, kit, nền thẻ)
│   │   ├── pc7000_mobile_ios.utoc  (2.13 MB - Bảng nạp 4.967 package)
│   │   ├── pc7000_mobile_ios.ucas  (705.38 MB - Khối texture & card background)
│   │   └── pc7000_mobile_ios.pak   (132.73 MB - Video tài nguyên USM)
│   ├── Efootxi-China-Data/pak/     <-- Thư mục đồng bộ dự phòng cho engine mod
│   │   └── (Bộ 3 file .utoc, .ucas, .pak tương tự)
│   ├── SaveData/
│   │   └── SYSTEM/
│   │       └── SYSTEM000           (File lưu cấu hình sơ đồ & đội hình)
│   └── ue4commandline.txt          (Tự sinh bởi Dylib: -t.MaxFPS=120)
└── Library/
    └── Application Support/
        └── Efootxi2027-China/release-1.3.2-r1303/gateway-release/outputs/efootball/
            └── local-club.sqlite3   (~62.8 MB - Database sở hữu 283+ cầu thủ)
```

### 5.2. Các Bước Cài Đặt Bộ Mod & Fix Đen Nền Thẻ
1. **Tắt hoàn toàn game:** Vuốt game khỏi màn hình đa nhiệm (App Switcher) trên iPhone.
2. **Chép gói dữ liệu PC7000:**
   - Chép 3 tệp `pc7000_mobile_ios.utoc`, `pc7000_mobile_ios.ucas`, `pc7000_mobile_ios.pak` vào cả hai đường dẫn:
     - `/Documents/pak/`
     - `/Documents/Efootxi-China-Data/pak/`
3. **Đồng bộ dữ liệu Save (Offline ➡️ Online):**
   - Chạy script đồng bộ:
     ```powershell
     & "D:\PES2027\device-tools\.venv\Scripts\python.exe" "D:\PES2027\device-tools\sync_save_off_to_on.py"
     ```
   - Script tự động giải phóng lock SQLite, xóa sạch các tệp tạm `.sqlite3-wal`, `.sqlite3-shm`, và dọn dẹp file `InterruptGameFile.dat` để đảm bảo nạp toàn bộ danh sách cầu thủ sạch sẽ.

---

## 6. XỬ LÝ SỰ CỐ (TROUBLESHOOTING) & TỐI ƯU HÓA

| Triệu chứng | Nguyên nhân kỹ thuật | Hướng khắc phục |
| :--- | :--- | :--- |
| **Đã chọn 120 FPS nhưng cảm giác vẫn như 60 FPS** | Bật chế độ Tiết kiệm pin hoặc iOS bật giới hạn tần số quét màn hình. | Tắt Tiết kiệm pin trong Cài đặt iOS; kiểm tra `Trợ năng > Chuyển động > Giới hạn tốc độ khung hình` đảm bảo đã TẮT. |
| **Máy bị ấm và tụt FPS sau 2-3 trận** | Cơ chế Thermal Throttling của iOS tự hạ xung GPU/màn hình khi quá nhiệt. | Chỉnh chất lượng đồ họa từ *Cao* xuống *Tiêu chuẩn (Standard)* trong game, hoặc sử dụng sò lạnh tản nhiệt khi thi đấu thời gian dài. |
| **Thẻ cầu thủ bị đen nền (Neymar, Epic,...)** | Cache gói `pc7000` bị sai lệch hoặc bảng package bị nạp đè bởi bộ cũ 0 package. | Đảm bảo file `pc7000_mobile_ios.ucas` đủ dung lượng **705,377,369 bytes** và `pc7000_mobile_ios.utoc` đủ **2,136,455 bytes** ở cả 2 thư mục `pak/`. |
| **Vào game bị văng (Crash) khi bấm Tiếp tục trận dở** | Tệp trạng thái trận đấu cũ `InterruptGameFile.dat` không tương thích dữ liệu mới. | Xóa tệp `Documents/SaveData/InterruptGameFile.dat` qua 3uTools hoặc chạy script đồng bộ `sync_save_off_to_on.py`. |
| **Mất cầu thủ hoặc không cập nhật đội hình mới** | Tệp nhật ký SQLite Write-Ahead Log (`-wal`) ghi đè trạng thái cũ lên database chính. | Xóa 2 file `local-club.sqlite3-wal` và `local-club.sqlite3-shm` trong thư mục `outputs/efootball/`. |

---
*Tài liệu kỹ thuật được biên soạn phục vụ phát triển và vận hành hệ sinh thái mod eFootball / PES 2027 iOS.*
