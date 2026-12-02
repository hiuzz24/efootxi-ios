# Hướng dẫn tự cài mod sân đấu và cầu thủ (Efootxi 2027 trên iOS)

Hướng dẫn này dành cho người chơi bản Efootxi 2027 iOS (cài qua ESign). Tài liệu chia làm hai phần:

| Loại mod | Tự cài được không | Ghi chú |
|---|---|---|
| **Sân đấu** (pc30xx) | **Có** — game tự nhận | Cách làm chắc chắn, xem Phần 1 |
| **Hình cầu thủ** (mặt, ảnh thẻ, áo, giày) | **Thử nghiệm** | Xem Phần 2 |
| **Chỉ số, tên, thẻ mới, gói mới** | **Không** | Phải đóng gói lại vào IPA, xem Phần 3 |

> Trước khi cài bất kỳ mod nào: **sao lưu** thư mục `Efootxi-China-Data` (ít nhất là `Download` và `pak`) sang máy tính hoặc iCloud.

---

## 0. Mở thư mục dữ liệu của game

**Trên iPhone (ứng dụng Tệp/Files):**
1. Mở **Tệp** → **Trên iPhone** → thư mục của game (biểu tượng eFootball).
2. Bên trong có thư mục `Efootxi-China-Data`. Cấu trúc chính:

```
Efootxi-China-Data/
├── Download/     ← sân đấu tải thêm (pc30xx_mobile_ios.*)
├── pak/          ← gói đồ họa của game (đừng xóa file gốc)
├── cpk/          ← dữ liệu và âm thanh của game
├── livedata/     ← dữ liệu cập nhật của bản mod (game tự ghi lại, đừng sửa)
└── pak_extra/
```

**Trên máy tính:** dùng **3uTools** → Ứng dụng → chọn game → Tài liệu (Documents). Sao chép bằng 3uTools nhanh hơn nhiều với file lớn (một sân thường nặng 200–400 MB).

---

## 1. Cài mod sân đấu

### 1.1 Mod sân phải như thế nào
- Đủ **3 file cùng tên**, ví dụ:
  ```
  pc3002_mobile_ios.pak
  pc3002_mobile_ios.ucas
  pc3002_mobile_ios.utoc
  ```
- Tên có dạng `pc30` + 2 chữ số + `_mobile_ios`. **`pc3001` và `pc3011` là sân gốc của game, không thay được bằng cách này.**
- Phải là bản **iOS**. File Android (`_mobile_and`) đổi tên sang `_mobile_ios` vẫn là dữ liệu Android: sân có thể bị **khán đài trắng** hoặc hiện sai, vì đồ họa (shader) của Android không chạy trên iPhone.
- Chỉ dùng được những sân mà game đã có trong dữ liệu (đúng mã pc30xx của sân đó). Mod mang mã sân game không biết sẽ không hiện ra.

### 1.2 Các bước cài
1. **Tắt hẳn game**: vuốt lên trong trình chuyển ứng dụng.
2. Chép **cả 3 file** vào thư mục của game. Đặt ở đâu cũng được: thẳng trong thư mục game, trong `Efootxi-China-Data`, hoặc trong một thư mục con bạn tự tạo (tối đa 4 cấp).
3. Mở game. Lúc khởi động, game tự động:
   - chuyển các file sân vào `Efootxi-China-Data/Download/`;
   - đổi tên file sân cũ cùng tên thành `….previous-<số>` để giữ lại, không xóa;
   - kiểm tra mã băm và ghi danh sách sân (`version_stadium.bin`) để game nạp sân.
4. Vào chọn sân trong trận giao hữu hoặc cài đặt đội.

> Lần đầu mở game sau khi chép sân có thể chậm hơn bình thường vài chục giây, vì game phải kiểm tra file lớn. Đừng tắt game giữa chừng.

### 1.3 Gỡ mod sân / quay về sân cũ
1. Tắt hẳn game.
2. Vào `Efootxi-China-Data/Download/`, xóa 3 file `pc30xx_mobile_ios.*` của mod.
3. Nếu muốn dùng lại bản cũ, đổi tên các file `….previous-<số>` về đúng tên gốc, ví dụ `pc3002_mobile_ios.ucas`.
4. Mở lại game.

### 1.4 Lỗi thường gặp
| Hiện tượng | Nguyên nhân / cách xử lý |
|---|---|
| Sân không hiện | Thiếu 1 trong 3 file, hoặc tên không đúng dạng `pc30xx_mobile_ios`. Kiểm tra lại cả 3 file đã nằm trong `Download/`. |
| Khán đài/sân màu trắng | Đây là mod Android đổi tên. Cần bản iOS. |
| Game văng khi vào trận | Mod lỗi hoặc không đúng phiên bản. Gỡ mod (mục 1.3) rồi thử lại. |
| Đá online với bạn bị lỗi khi chọn sân | Cả hai máy phải có **cùng bộ sân**. Nếu không, chọn sân gốc. |

---

## 2. Mod hình cầu thủ (mặt, ảnh thẻ, áo, giày) — thử nghiệm

Hình ảnh của game nằm trong các gói **IoStore** (bộ 3 file `.pak` + `.ucas` + `.utoc`). Mod hình là một bộ 3 file chứa những ảnh hoặc model được thay.

### 2.1 Mod phải như thế nào
- Đủ 3 file cùng tên, có đuôi `_mobile_ios`, ví dụ `pc9500_mobile_ios.pak/.ucas/.utoc`.
- **Đặt tên không trùng** với gói có sẵn trong `pak/` hoặc `livedata/` (không dùng `pc0000`, `pc0100`, `pc92xx`…). Nên dùng số từ `pc9500` trở lên.
- Texture phải là **định dạng iOS**. Texture Android (ETC2) đưa sang iPhone thường làm **mặt cầu thủ bị trắng**.
- Đường dẫn bên trong gói phải trùng đường dẫn gốc của game. Ví dụ, ảnh thẻ nằm ở `/Game/Assets/...`, và tên ảnh phải theo đúng mã thẻ của cầu thủ.

### 2.2 Cách cài
1. Tắt hẳn game.
2. Chép bộ 3 file vào `Efootxi-China-Data/pak/`.
3. Mở game, rồi kiểm tra cầu thủ trong mục Cầu thủ.

### 2.3 Lưu ý
- Đây là cách **thử nghiệm**. Gói mod có thể không được ưu tiên hơn gói gốc, khi đó hình vẫn như cũ. Nếu không thấy thay đổi, thì mod đó cần được đóng gói thẳng vào bản cài (xem Phần 3).
- Không chép mod hình vào `livedata/`: game kiểm tra mã băm thư mục này và tự ghi lại dữ liệu chuẩn mỗi lần mở.
- Khi bản IPA mới mang **bộ data China mới**, game cài lại cả thư mục `pak/`. Thư mục cũ được đổi tên thành `pak.previous-<số>`, nên mod hình trong đó cần chép lại vào `pak/` mới.
- Gỡ mod: tắt game, xóa bộ 3 file đã chép vào `pak/`, rồi mở lại.

---

## 3. Những thứ không tự mod được

Những thứ sau nằm trong dữ liệu game `dt870` và được **kiểm tra mã băm** mỗi lần mở game. Sửa trên máy sẽ bị game trả lại như cũ, hoặc báo lỗi dữ liệu:

- Chỉ số, tên, vị trí, kỹ năng của cầu thủ.
- Thêm thẻ mới, thẻ huyền thoại, gói thẻ hay HLV mới.
- Ảnh thẻ của thẻ mới, vì thẻ mới cần cả dữ liệu lẫn ảnh.

Muốn có những thay đổi này, hãy gửi yêu cầu cho người làm bản mod. Họ sẽ đóng gói vào bản IPA mới, giống cách các thẻ huyền thoại R9, Zidane, Henry, CR7, Pogba đã được thêm vào. Khi gửi, kèm theo:
- tên cầu thủ và mùa giải hoặc phiên bản thẻ mong muốn;
- ảnh thẻ, nếu có. Chất lượng tốt nhất là ảnh dọc tỉ lệ 512×720, nền trong suốt.

---

## 4. Mẹo chung
- Luôn **tắt hẳn game** trước khi chép hoặc xóa file.
- Còn trống ít nhất **2–3 GB** dung lượng khi cài sân lớn.
- Cài IPA mới qua ESign (cùng bundle id) **không xóa** thư mục game. Mod sân trong `Download/` được giữ lại. File trong `livedata/` luôn được game ghi lại theo bản cài. Mod hình trong `pak/` phải chép lại nếu bản mới có data China mới (xem 2.3).
- Đừng xóa file gốc trong `pak/` hay `cpk/`. Thiếu file gốc, game sẽ không vào được.
