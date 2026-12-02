# x35: efootxi 1.8.1 trên iOS (24/11/2026)

Nền là x34 (Gốc + Buff). Gateway được gộp 3 chiều: efootxi 1.5 (gốc chung), x34 (iOS) và 1.8.1 (bản giải mã trong `D:\Telegram\efootxi_1.8.1_analysis`). Bundle ID, PESmobile, dylib, dt870 trong IPA và native-manifest giữ nguyên byte. Cài đè lên bản cũ thì save vẫn giữ.

## Đóng IPA (Codex/Gemini)
`D:\Efootxi2027-iOS\update-181\x35\build_x35.bat` tạo ra 2 file:
- `D:\Efootxi2027-iOS\out\x35\Efootxi-China-181-EFX-x35-Goc.ipa`
- `D:\Efootxi2027-iOS\out\x35\Efootxi-China-181-EFX-x35-Buff.ipa`

Nguồn là 2 IPA trong `out\x34` và 2 file `x35-overlay-*.zip` (168 file thay hoặc thêm). Script tự kiểm CRC toàn bộ và đối chiếu từng file. Thư mục `out\x35` đang có một file `*.building` dở, script sẽ tự xoá.
Lần mở đầu sau khi cài, game đồng bộ gateway mới (khoảng 10 giây).

## Có gì mới (từ 1.8.1)
- **Sửa Division "hết mùa"**: mùa (phase) của AI Division hết hạn ngày 05/11. x34 vẫn trả hạn cũ, nên không đá được. 1.8.1 tự gia hạn khi phase đã hết, và màn hình chính lấy đúng hạn mới. Đã thử lại trên save iPhone thật: x34 hỏng, x35 đá được.
- Ba cúp World Cup, EURO và C1 hiện trong mục Sự kiện, kèm tên tiếng Việt. Bổ sung riêng cho iOS:
  - Chọn đội không có suất thì tự nhường suất cuối hợp lệ (Android dùng bảng chọn riêng).
  - Độ khó chọn ở màn hình thách đấu sẽ được lưu (Android dùng "Cài đặt sự kiện").
- AI Division và cúp: đội máy được dựng từ toàn bộ kho cầu thủ, có tự thay người.
- Trận đang dở khi mở lại game sẽ quay về trước giờ bóng lăn.
- Thẻ Newest và weekly ngày 19/11, cùng chỉ số Live Update mới.
- Cập nhật dữ liệu HLV, tên cầu thủ và logo CLB cho từng thẻ.
- 15 thẻ DIY mới, chỉ bật khi đã import dữ liệu (xem phần dưới).

## Giữ nguyên của iOS
Những phần sau không đổi so với x34:
- Bảng EFX, Master League iOS, cúp 16 đội (1120005) và My League+.
- 5 ô kỹ năng phụ: PESmobile v7 chỉ có 5 ô, trong khi 1.8 dùng 20 ô. Đây là nguyên nhân lỗi abort ở x20.
- Banner trang chủ iOS và cách tăng sức mạnh của bản Buff.
- Đội hình có 2 thẻ của cùng một cầu thủ vẫn đá được. 1.8 chặn trường hợp này, nhưng trên iOS sẽ chỉ hiện "lỗi mạng".

## Vá thêm để save iOS chạy được 1.8.1 (file `efx_181_compat.py`, `diy_henry.py`)
- Pool 91000, 91001, 91002, 91005 có vài thẻ thừa so với danh sách đã công bố. Các thẻ này được ẩn khỏi lượt rút; thẻ vẫn còn.
- Thẻ đang bị ẩn vì thiếu ảnh được tạm hiện trong lúc gateway chạy migrate, rồi ẩn lại.
- Bản Buff: trong lúc gateway migrate, định nghĩa thẻ tạm dùng chỉ số gốc. Xong thì Buff được áp lại.
- Henry: ID 89138019956642 đang là thẻ Legend của iOS. Vì vậy chỉ chuyển pool DIY sang Henry DIY mới; Legend giữ nguyên.

## Ảnh, video và dt870 mới: import thủ công
- Tạo lại gói bằng `D:\Efootxi2027-iOS\tools\import181\nhap_data_efootxi.bat`. Script làm lần lượt:
  - tải mọi gói `.efr` từ GitHub, kể cả 3 gói nền ~1 GB (khoảng 3,7 GB, chỉ dùng làm dữ liệu phụ thuộc);
  - giải mã (khoá lấy từ APK, không lưu ra file);
  - đổi ảnh sang BGRA8, đóng video, gộp dt870;
  - tạo thư mục `update-181\Efootxi-Import`.
- Gói đã tạo sẵn ở `D:\Efootxi2027-iOS\update-181\Efootxi-Import` (khoảng 135 MB):
  - `pc9340`: 1.461 package gồm ảnh thẻ, mặt 3D, áo, logo và cổng sân. Mọi phụ thuộc đều đủ: 92 phần bị bỏ lần trước nay đã vào hết.
    - Dữ liệu bulk lấy theo chunk ID; phụ thuộc kiểm cả utoc nền iOS (pc0000…) lấy từ iPhone.
    - 4 ảnh của mặt Messi DIY 2015 không có mip lớn trong bất kỳ gói nào của efootxi, nên dùng mip nhỏ có sẵn trong package.
  - `pc9341` đến `pc9346`: 13 video thẻ và 3 màn LED mở thẻ mà iOS chưa có. Đây là file USM giữ nguyên byte, kèm package MediaSource.
  - `dt870`: thêm 460 cầu thủ, 36 HLV và 4 áo; dòng có sẵn giữ nguyên.
- Không đưa vào: 36 package giao diện TV riêng của cúp (`/Game/Efootxi/Cups`). Trên Android chúng chỉ được tráo vào bằng hook native; trên iOS không package nào tham chiếu tới, nên đưa vào cũng không hiện.
- Cài:
  1. Chép cả thư mục `Efootxi-Import` vào thư mục game (Tệp hoặc 3uTools).
  2. Tắt hẳn game rồi mở lại. Game kiểm SHA-256 từng file rồi tự cài, sau đó đổi tên thư mục thành `Efootxi-Import.da-cai-…`.
  3. Gói lỗi thì bị bỏ qua, không đụng vào dữ liệu đang có.
  4. Thẻ DIY mới xuất hiện ở lần mở game kế tiếp.

## LAN trên iOS (thử nghiệm)
Dùng hệ LAN của efootxi 1.8 (Friend Match native: phòng, P2P, đổi đội hình, kết quả). Phần sửa riêng cho iOS:
- Định danh máy: mỗi bản cài có mã riêng (thư mục `lan-identity` trong support) thay cho ANDROID_ID. Hai iPhone cùng save vẫn ra 2 người chơi khác nhau.
- Mạng: lấy IP Wi-Fi (en0). Số phòng chứa sẵn IP chủ phòng nên máy khách nối thẳng TCP, không cần broadcast (iOS cấm broadcast nếu thiếu entitlement). Info.plist đã có quyền Mạng cục bộ: lần đầu iOS hỏi thì bấm Cho phép.
- Đội hình có 2 thẻ của cùng một cầu thủ vẫn vào trận được.

Kiểm tra trên PC: 2 tiến trình giả 2 iPhone (một Buff, một Gốc) đi đủ luồng sau, ra kết quả thắng/thua đúng:
1. Tạo phòng, vào phòng, sẵn sàng, ghép trận.
2. Phiên P2P, xác nhận kết nối.
3. Bắt đầu trận (đổi đội hình 2 bên).
4. Gửi kết quả.

Chưa chắc: bản Android có thêm một bản vá trong libUE4 (ghi cặp IP vào bộ lọc native). Bản vá đó không chép sang iOS được vì là mã máy khác. Nếu 2 iPhone vào phòng được nhưng kẹt ở bước kết nối P2P, cần gửi log `Efootxi-China-logs` và file `lan-connection-feedback.json` của cả 2 máy. Mã lỗi native được ghi lại đầy đủ để sửa tiếp.

## Kiểm tra trên PC (CPython 3.12, bridge iOS thật, có loader R2)
- Khởi động 2 lần mỗi kịch bản: cài mới Buff, cài mới Gốc, nâng cấp save iPhone (Buff), nâng cấp x34 Gốc. Mỗi lần có LOGIN và 59 lệnh đọc, không lỗi.
- Đã chạy được các luồng: Division (phase còn hạn, đối thủ, bắt đầu trận); 3 cúp 1.8 (vào, chọn đội, đối thủ, bắt đầu); cúp 16 đội; chợ HLV; dữ liệu cầu thủ (≤5 kỹ năng phụ).
- Import: cài, khởi động lại, gói hỏng bị từ chối. 15 thẻ DIY được đăng ký sau khi import.

**Chưa thử trên iPhone.** Cần thử trên máy:
- Division
- 3 cúp mới (màn hình bảng đấu là giao diện gốc của game)
- Mở thẻ mới sau khi import ảnh

## Chưa làm
- Giao diện TV riêng của cúp: cần hook native, xem phần import.
- LAN: chưa thử trên 2 iPhone thật.
