# DIY trên PC: tự tạo thẻ có ảnh riêng, mặt, ngoại hình

Thẻ DIY vào **gói Huyền thoại** trong game, được buff cùng công thức với thẻ khác (bản Buff), có ảnh, nền, logo riêng.

## Các bước
1. Đặt ảnh vào `D:\Efootxi2027-iOS\tools\diy\anh\`. Mỗi thẻ cần 2 file, có thể thêm file thứ 3 (`<key>` là tên ngắn của thẻ):
   - `<key>_head.png`: chân dung, PNG vuông nền trong suốt (512×512 là đẹp).
   - `<key>_full.png`: ảnh thẻ lớn, PNG vuông nền trong suốt (1024×1024).
   - `<key>_nen.png` (tuỳ chọn): nền riêng của thẻ. Không có file này thì thẻ dùng nền Big Time.
2. Khai báo thẻ trong `tools\diy\diy_cards.json`. Mẫu: `diy_cards.example.json`.
3. Chạy `python tools\diy\build_diy.py --kiem-tra` để kiểm tra trước: script in id thẻ, mặt 3D sẽ dùng và rating.
4. Chạy `python tools\diy\build_diy.py` để dựng. Script tự làm hết: dòng cầu thủ trong dt870, thẻ, gói ảnh pc9320, file buff, manifest, chép sang stage.
5. Đóng IPA: `dong_ipa_v17.bat`.

Sửa thẻ: đổi trong `diy_cards.json` rồi chạy lại bước 4. Thẻ giữ nguyên id và chỉ số trong game đổi theo. Xoá thẻ khỏi file thì thẻ biến mất khỏi game, kể cả bản người chơi đã có, nên tránh xoá thẻ đã phát.

## Các trường của một thẻ
| Trường | Ý nghĩa | Ví dụ |
|---|---|---|
| `key` | tên ngắn, chữ thường/số/`-`, trùng tên ảnh | `"maradona-napoli"` |
| `player` | tên cầu thủ gốc (lấy dòng cầu thủ, mặt 3D) | `"Diego Maradona"` |
| `pid` | id cầu thủ, dùng khi tên bị trùng | `134639` |
| `donor_card` | lấy chỉ số/dữ liệu từ đúng một thẻ có sẵn | `89327803698671` |
| `kind` | `bigtime` / `epic` / `legendary` (nền + loại thẻ) | `"bigtime"` |
| `face_variant` | chọn bản mặt 3D khác của cầu thủ | `"ep01v0996"` |
| `appearance_from` | mượn ngoại hình (tóc, dáng…) của cầu thủ/thẻ khác | `34098` |
| `label` | dòng chữ phụ trên thẻ | `"Big Time Napoli 1987"` |
| `team` / `national` | logo CLB / đội tuyển (id Team.bin) | `327` / `50` |
| `stats` | chỉ số 40–103, `"all": 3` cộng đều | `{"all": 3, "Speed": 95}` |
| `position` | GK CB LB RB DMF CMF LMF RMF AMF LWF RWF SS CF | `"CF"` |
| `style` | playing style (tên tiếng Anh) | `"Classic No. 10"` |
| `skills` | thêm skill có sẵn trên thẻ (tối đa 10 skill/thẻ) | `["Double Touch"]` |
| `level_cap` | level tối đa | `40` |
| `age` | tuổi in trên thẻ | `26` |

Một số id hay dùng:
- CLB: 100 Man Utd, 101 Arsenal, 103 Liverpool, 108 Barcelona, 109 Real Madrid, 114 PSG, 119 Inter, 120 Juventus, 127 Bayern, 173 Man City, 327 Napoli.
- Đội tuyển: 24 Croatia, 50 Argentina.

Nếu cầu thủ không có mặt 3D nào trong game, script báo trước và thẻ sẽ dùng mặt mặc định.


## Ghi chú 29/10
- Ảnh thẻ DIY nay nằm trong gói `pc9320` (trước là `pc9301`, trùng với gói bảng LED bỏ quảng cáo của `go_quang_cao.py`; `pc9302` đã dùng cho V18).
- `stats` nhận cả số chỉ số (ví dụ `"20": 92`), `skills` nhận cả id skill (ví dụ `1`), `style` nhận cả id style. Trình làm thẻ trong `D:\Telegram` ghi file theo cách này.
