# x37e (26/11/2026): MỘT bản duy nhất

Từ x37 chỉ còn **1 IPA**: `out\x37\Efootxi-China-181-EFX-x37e.ipa`. Không còn bản Gốc/Buff/Online riêng.

## Lỗi đã sửa
| Lỗi | Nguyên nhân | Sửa |
|---|---|---|
| Bấm vào Cúp C1 / World Cup / Euro thì văng game | Trên iOS không có màn chọn đội, game gửi `select_team_id=0`, nên gateway không tạo giải. Lúc lưu đội hình gateway trả lỗi `cup_not_entered` và game văng (SIGSEGV) | `cup_gateway.py`: trên iOS tự vào giải bằng đội đã chọn trong EFX (mặc định Barcelona / Argentina / Tây Ban Nha). Màn đội hình không còn nhận lỗi, vì lỗi đó làm iOS văng |
| Division chỉ gặp vài đội | Đội máy chỉ lấy tên/áo, còn cầu thủ thì lấy chung từ kho thẻ "mạnh nhất theo vị trí", nên đội nào cũng ra cùng nhóm siêu sao | `ai_opponent_lineup.py`: dùng đội hình thật của 417 CLB/đội tuyển. Hạng thấp gặp đội yếu, hạng cao gặp đội mạnh. Bản cũ giữ lại để dự phòng |
| Cúp 16 đội văng khi vào trận, đội hiện "%%" | Sự kiện 1120005 được gửi với `is_custom_team: NO` và danh sách đội rỗng; iOS không có màn chọn đội có sẵn nên vào trận với team 262143 + đội hình nhà rỗng (log 26/11 09:30) | x37e `efx_cup16.py`: trên iOS Cúp 16 mang cờ đội + danh sách đội cơ bản giống Master League → đá bằng đội hình của mình. Thử PC: vào giải, đối thủ, bắt đầu (23 cầu thủ), trả kết quả đều NOERR |
| Lần mở trận đầu chậm | `opponent_squad.external_caps()` đọc 7.094 file JSON (91 MB) | x37e: bảng tra dựng sẵn `outputs/reference/external-caps.json` (137 KB, 7.086 thẻ), cùng kết quả |
| Chế độ theo mùa báo hết hạn | Dữ liệu menu chụp từ IPA cũ mang mốc hết hạn năm 2026 đã trôi qua: Campaign Pass (22/10), thử thách theo mùa (10/09) | x37d `efootxi_ios.py`: mọi mốc kết thúc mùa/sự kiện/thử thách/Campaign Pass trong menu đã hết hạn hoặc sắp hết (dưới 7 ngày) được nới tới 2036 |
| Không tự vào hiệp phụ / luân lưu | Cờ hiệp phụ/luân lưu của các giải knock-out chỉ được bật khi EFX Thời tiết đang bật | `efootxi_catalogue.py`: luôn bật cho trận knock-out. C1/WC/Euro vẫn tự quyết theo từng trận (lượt đi C1 không đá hiệp phụ) |
| Ghi bàn xong không thấy cầu thủ ăn mừng (Henry…) | Mã ăn mừng riêng của 334 thẻ huyền thoại/thẻ thêm trên iOS giống hệt Android (Player.bin bit 352), iOS có đủ 5.800 file hoạt cảnh | x37d: **luôn ăn mừng như Android**, không có nút bật/tắt (đã bỏ kiểu thay bằng ăn mừng chuẩn của x37/x37b) |

## Mới
- **Tool EFX > Cài đặt > Chỉ số thẻ (Buff)**: một nút để Bật/Tắt Buff. Thẻ đang có giữ nguyên level, điểm luyện và booster. Save cũ của bản Buff vẫn giữ Buff, save mới mặc định là Gốc.
- **Tool EFX > Cài đặt**: chọn đội của bạn cho Cúp C1 / World Cup / Euro.
- **Tool EFX > tab LAN**: chọn đá với bạn qua **LAN (cùng Wi-Fi)** hoặc **Online (server AWS)**. Mặc định là LAN.
- Gateway: `efx-bundle-release.txt = efootxi-1.8.1-r1812+ios-20261126-x37e` (máy tự chép gateway mới).

## Đóng IPA
Bấm đúp `build_x37.bat` (cần `out\x36\Efootxi-China-181-EFX-x36-Buff.ipa` và bản Online x34 ở `D:\Efootxi2027-Online\out\x34`).
Không cần nhập lại Efootxi-Import. Cài đè lên app cũ (cùng bundle id, giữ save).

## Online qua AWS: đã đủ trong x37b
- Dylib x36 (giữ nguyên trong x37b) **đã build kèm PES_NO_PUBLIC**: có chuyển STUN `*.stun.service.konami.net` sang server riêng, bật khi IPA có `efootxi/online.json`.
- `efootxi/online.json` lấy từ online/online.example.json (server tự host <YOUR_SERVER_IP>:8443, chứng chỉ ghim, token — đã loại bỏ khỏi repo public). Không cần build lại dylib.
- Lớp Python `efootxi_online.py` (giống bản online cũ) chỉ chạy khi chọn **Online** ở EFX > tab LAN. Mặc định là LAN.
- Bạn bè đang cài app riêng "PES - No Public" (bundle `jp.konami.pesactionmobile.zero`): cài x37b là app chính, rồi xóa app cũ đi.
- Cách thử: 2 iPhone cài x37b → EFX > tab LAN > bấm **Online (server)** → vào Friend Match trong game: máy A tạo phòng, máy B nhập số phòng, cả hai bấm Sẵn sàng.
- Server: phải đang chạy bản pnp-1.4 trên Server 3 (`curl.exe -k https://<YOUR_SERVER_IP>:8443/health`). kiểm tra `/health` trước khi thử.

## Đã thử trên PC
- Tái hiện log 25/11 15:51 (vào C1 → `cup_not_entered`). x37: vào C1 (8 trận vòng phân hạng), WC và Euro (3 trận vòng bảng), lưu đội hình NOERR, có đối thủ.
- Division: D10 gặp 7 đội khác nhau (sức mạnh 2268–2619), D5 gặp 6, D1 gặp 5 (3036–3285).
- Buff: Bật → Tắt → Bật, chỉ số thẻ sở hữu trở về đúng con số ban đầu.
- LAN 2 máy giả lập: tạo phòng → vào → ghép → bắt đầu → kết quả. Online: chuyển chế độ đúng, lệnh phòng đi lên server.
- Bài thử cũ: khởi động 59 lệnh, func_test 10/10, cup_test 7/7 ×3, My League OK.
- **Chưa thử trên iPhone.** Lỗi mặt cầu thủ bị vỡ (ảnh BAR–LIV) chưa sửa vì chưa biết là cầu thủ nào.

## Gửi sang iPhone
Cắm iPhone (mở khóa, bấm Tin cậy), bấm đúp `x37e_server_va_gui_iphone.bat`: kiểm tra server rồi chép x37e vào ESign > Downloads. Kết quả ở `x37e-kiem-tra.log`.
