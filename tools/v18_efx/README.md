# V18 + EFX (28/10/2026)

Ghép công cụ **EFX R2** (bản `Efootxi-V17-v2tools-R2-HAN.ipa`) vào **V18 Gốc** và **V18 Buff**, giữ nguyên 9 thẻ mới của V18.

## Cách dựng

Chạy `D:\Efootxi2027-iOS\dong_ipa_v18_efx.bat`. Kết quả:

- `out\Efootxi-China-V18-EFX-Goc.ipa`
- `out\Efootxi-China-V18-EFX-Buff.ipa`

Mỗi IPA có kèm file `.sha256`. Script kiểm tra mã băm của hai IPA V18 trước khi dựng, chép nguyên mọi file không đổi (không nén lại), chỉ thay hoặc thêm 30 file trong `files\` theo `manifest.json`, vá `PESmobile` theo `pesmobile_patch.json`, rồi kiểm tra CRC toàn bộ. Script không ghi đè IPA đã có. Muốn dựng lại thì xoá hoặc đổi tên bản cũ trước.

## Thay đổi so với V18

| Mục | Nội dung |
|---|---|
| Form A–E | Bản vá native của R2 trong `PESmobile`: 3 hook và adapter ở `0x5d7e000`, nằm ngoài mọi vùng V18 dùng. Panel EFX có nút Form A, B, C, D, E cho từng thẻ. |
| Booster 3 | Panel có ô Booster 1, 2, 3, ghi vào tham số 144, 145, 146. |
| Booster +10 | `PlayerBooster.bin` lấy từ R2 và thêm booster **777** = All Stats +10 cho cả 26 chỉ số. CPK dt870 là CPK V18 chỉ thay đúng file này; Player, PlayerAppearance và PlayerVariationDetail của V18 giữ nguyên. Panel có nút gắn 777 vào Booster 3. Ô chỉ số cho chỉnh 40–120, tức đã mở qua mốc 99. |
| Tên skill | Đối chiếu cờ skill của 7.093 thẻ chính thức với danh sách skill eFHub và bảng chữ `all.str` của game. Sửa: 5 và 6 bị đảo (6 = Cut Behind & Turn, 5 = Chop Turn), 8 = Tap Trick, 9 = Snap Strike, 31 = Attack Trigger (không phải Willpower). Bỏ nhãn tiếng Trung. Không còn cho chọn mã chưa có tên (26, 63, 70); trong game chúng chỉ hiện "Dummy". |
| Style chính/phụ | Style chính ghi vào tham số 61, style phụ ghi vào tham số 62. Sửa 13 = Deep-lying Forward và 22 = Target Man (R2 bị đảo). Thêm Build-up GK (34) và High Line GK (35). The Destroyer và hai style thủ môn chọn được ở cả hai ô. Luật ghép theo các cặp có thật trên 14.332 thẻ. |
| Style hiện trong game | `play_style` gửi xuống game luôn bằng đúng tham số 61/62. Trước đây code tự bịa style phụ theo vị trí, ví dụ trung vệ hiện "Sweeper GK"; vì vậy chọn "-" không hiện đúng, và game hiện một style trong khi trận đấu dùng style khác. |
| Nhãn booster | 201, 239, 283, 542 lấy tên theo catalog thật; trước đây gắn nhầm thành Big Time hoặc Special. |
| Live Update | REVISION 2026102802, dt870 mới (sha `cd5ad086…`), để máy tự cập nhật CPK. |

## Đã kiểm tra trên PC

- Panel chạy trên bản sao CSDL thật: lưu style [22, 24] thì tham số và `play_style` đều là [22, 24]; Booster 777/136/777 đọc lại đúng; style phụ "-" hiện "-"; các cặp sai bị chặn.
- Mã băm CPK trong bộ nạp R2, trong native-manifest và của file CPK khớp nhau. Các module R2 mang đúng `REPAIR_BUILD`.
- Thử dựng trên IPA thu nhỏ: `unzip -t` không lỗi, mọi file không đổi giữ nguyên từng byte, `PESmobile` đúng mã băm sau vá và giữ quyền chạy.

## Cần thử trên iPhone

Ký bằng ESign, cài, rồi mở panel EFX và chọn một cầu thủ. Thử Form, Booster 3 = 777 và style chính/phụ, sau đó mở lại trang cầu thủ và vào trận. Form A–E chỉ chạy trong game iOS vì dùng bản vá native.

Chữ "Dummy": client này không có chữ cho Tap Trick, Snap Strike, Attacking Surge và các style phòng ngự 23–33. Hiệu lực vẫn có, nhưng game có thể hiện tên trống hoặc "Dummy".
