# x36 (24/11/2026) = x35 + sửa lỗi My League

## Lỗi
Vào My League → game văng về màn hình tiêu đề (đăng nhập lại).
Log: CMD_GET_SEASON_INFO lỗi `weekly_live_conditions_version_mismatch` (official_weekly.grades).

## Nguyên nhân
efootxi 1.8.1 chỉ dùng bảng phong độ tuần (ai-live-conditions.json.gz) khi live data của máy đúng là
live data Android 1.8.1 (version 2026112002 + dt870 3489d7cc…). iOS có dt870 riêng (bản gộp), nên không bao giờ khớp.

## Sửa
gateway-release/work/tools/official_weekly.py: trên iOS (không có Java) vẫn dùng bảng phong độ 1.8.1 có sẵn;
Android giữ kiểm tra cũ. Mã bản: efx-bundle-release.txt = efootxi-1.8.1-r1812+ios-20261124-x36 (máy tự chép gateway mới).

## Đóng IPA
Chạy build_x36.bat (cần out\x34\Efootxi-China-V22-EFX-x34-Goc.ipa và -Buff.ipa như x35).
Ra: out\x36\Efootxi-China-181-EFX-x36-Goc.ipa / -Buff.ipa. Không cần nhập lại Efootxi-Import.

## Đã thử trên PC
- My League: vào mùa, CMD_GET_SEASON_INFO NOERR (x35 lỗi đúng như máy), lịch thi đấu, đối thủ.
- Khởi động 4 kiểu (Buff/Gốc, mới/save cũ) ×2: 59 lệnh, không lỗi. func_test 10/10, cup_test 7/7.
- Chưa thử trên iPhone.
