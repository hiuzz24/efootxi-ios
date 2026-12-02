# Sửa lỗi kẹt màn hình chờ (24/11/2026)

Lỗi: sau khi nhập Efootxi-Import (x35), game kẹt ở màn hình tiêu đề với vòng xoay chờ.
Log: game mở dt870_mobile_ios.cpk rồi dừng, không nạp gói pak nào sau đó, không gửi lệnh nào sau CMD_SET_TRACKRECORD.

Nguyên nhân: bản dt870 trong import được dựng lại hoàn toàn (header/TOC không mã hoá, cấu trúc khác bản iOS)
để thêm 4 file áo mới. Game iOS không đọc được file này.

Đã sửa:
- tools/import181/mk/dt870_merge.py: chỉ dùng cách dựng của x31 (giữ nguyên cấu trúc CPK iOS, TOC mã hoá),
  không thêm file mới vào CPK. Bỏ 4 file áo: đội 108 (áo 4), đội 5082 (áo 3, 4, 6).
- update-181/Efootxi-Import/dt870_mobile_ios.cpk: bản mới 27 991 866 byte, sha256 4a73bd7b…
  (vẫn thêm 460 cầu thủ, 36 HLV như trước).
- import.json: id mới v18-formal-r1809-ios-x36-4a73bd7bfb0c. 21 file còn lại giữ nguyên.

Không cần build lại IPA. Chép lại cả thư mục Efootxi-Import (22 file) vào iPhone như lần trước.
Đã thử trên PC: nhập lại đè lên bản cũ -> cài đủ 22 file, version.bin trỏ đúng dt870 mới.
