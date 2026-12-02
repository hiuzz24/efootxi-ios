# Hướng dẫn tự tạo, đóng gói và cài mod cho Efootxi 2027 iOS

Dành cho người chơi muốn **tự làm mod**: ảnh thẻ, mặt cầu thủ, logo, áo, hoặc đóng gói sân đấu để chia sẻ. Mọi thao tác làm trên máy tính Windows bằng bộ công cụ **Efootxi Modkit** (`efootxi_modkit.py`).

> Nguyên tắc vàng: **luôn làm trên bản sao**. Không sửa trực tiếp file trong thư mục game. Modkit không bao giờ sửa file đầu vào, nó chỉ ghi ra file mới.

## Mục lục
1. Chuẩn bị
2. Hiểu nhanh về file của game
3. Lấy file gốc từ iPhone
4. Tìm đúng file cần mod
5. Mod ảnh thẻ cầu thủ
6. Mod mặt cầu thủ (texture 3D)
7. Mod logo, áo, ảnh khác
8. Lấy mod từ bản Android sang iOS
9. Đóng gói thành mod
10. Cài mod và thử
11. Đóng gói sân đấu để chia sẻ
12. Những gì không làm được
13. Lỗi thường gặp

---

## 1. Chuẩn bị

1. Cài **Python 3.10 trở lên** từ python.org. Khi cài, tích **Add python.exe to PATH**.
2. Giải nén bộ Modkit vào một thư mục, ví dụ `D:\EfootxiModkit\`:
   ```
   efootxi_modkit.py   cityhash64.py   modkit.bat   cai_thu_vien.bat   requirements.txt
   ```
3. Bấm đúp **`cai_thu_vien.bat`** một lần để cài thư viện (texture2ddecoder, Pillow, cryptography).
4. Mở **Command Prompt** tại thư mục đó: gõ `cmd` vào thanh địa chỉ của File Explorer rồi Enter. Thử:
   ```
   modkit -h
   ```
   Hiện danh sách lệnh là xong.

Phần mềm nên có: **3uTools** để chép file với iPhone, và một trình sửa ảnh như **Photoshop**, **GIMP** hoặc **Photopea** (chạy trên web) để sửa ảnh PNG có nền trong suốt.

---

## 2. Hiểu nhanh về file của game

Đồ họa của game nằm trong các **gói IoStore**. Mỗi gói là **bộ 3 file cùng tên**:

| File | Vai trò |
|---|---|
| `pcXXXX_mobile_ios.utoc` | Mục lục: tên và vị trí từng file bên trong |
| `pcXXXX_mobile_ios.ucas` | Dữ liệu thật (ảnh, model…) |
| `pcXXXX_mobile_ios.pak` | File nhỏ đi kèm (365 byte), bắt buộc phải có |

Bên trong gói là các **package** `.uasset`. Mỗi package là một ảnh (texture), một model hoặc một vật liệu, và có **đường dẫn cố định**. Ví dụ:

| Nội dung | Đường dẫn trong gói |
|---|---|
| Ảnh thẻ (nhỏ) | `ui/Data/Thumbnail/Player/Variation2022/<mã thẻ>_.uasset` |
| Ảnh thẻ (lớn, trang chi tiết) | `ui/Data/Thumbnail/Player/Variation2022/<mã thẻ>_l.uasset` |
| Ảnh cầu thủ thường | `ui/Data/Thumbnail/Player/<mã cầu thủ>_.uasset` |
| Mặt 3D | `character/RealFace/T_<mã cầu thủ>_Face_D.uasset` (màu), `_N` (khối), `_SRO` (độ bóng) |
| Logo đội | `ui/Data/Symbol/Emblem/...` |
| Ảnh áo | `ui/Data/Thumbnail/Uniform/...` |

Mod thay hình là tạo một gói mới chứa package **cùng đường dẫn** nhưng hình mới.

**Mã thẻ và mã cầu thủ:** mỗi thẻ có mã 14 chữ số, ví dụ `89136409088426`. Mã cầu thủ (ví dụ `56321`) được mã hóa bên trong mã thẻ, nhìn bằng mắt không đọc ra được. Lệnh `find` của Modkit tự tính và liệt kê mọi thẻ của một mã cầu thủ (mục 4).

**Định dạng ảnh:** iPhone dùng `PF_B8G8R8A8` hoặc `PF_ASTC_*`. Ảnh lấy từ Android (`PF_ETC2_*`) đưa thẳng sang iPhone sẽ bị **trắng**. Lệnh `to-ios` và `replace-image` tự đổi sang `PF_B8G8R8A8`.

---

## 3. Lấy file gốc từ iPhone

Dùng **3uTools** → Ứng dụng → chọn game → Tài liệu (Documents) → `Efootxi-China-Data`. Chép về máy tính, ví dụ vào `D:\EfootxiGoc\`:
- thư mục `pak` (nặng; có thể chỉ chép các file `.utoc` trước để tìm, rồi mới chép `.ucas` cùng tên khi cần);
- thư mục `livedata` (nhỏ; chứa ảnh thẻ của các thẻ được thêm sau).

> Mỗi `.utoc` cần có `.ucas` cùng tên nằm cạnh, thì mới giải nén (`extract`) được.

---

## 4. Tìm đúng file cần mod

Tìm theo mã cầu thủ, hoặc theo chữ có trong tên file:
```
modkit find D:\EfootxiGoc 56321
```
Kết quả liệt kê gói nào chứa file nào, ví dụ:
```
pc9295_mobile_ios.utoc   character/RealFace/T_56321_Face_D.uasset
pc9295_mobile_ios.utoc   ui/Data/Thumbnail/Player/Variation2022/88046292753409_l.uasset
```
Xem toàn bộ một gói, hoặc lọc theo chữ:
```
modkit list D:\EfootxiGoc\livedata\pc9295_mobile_ios.utoc --find Variation2022
```
Giải nén các file cần (luôn có `--find` để không giải nén cả gói):
```
modkit extract D:\EfootxiGoc\livedata\pc9295_mobile_ios.utoc D:\ModCuaToi\goc --find 88046292753409
```
Xem thông tin một file:
```
modkit info D:\ModCuaToi\goc\ui\Data\Thumbnail\Player\Variation2022\88046292753409_l.uasset
```
→ cho biết tên package, định dạng ảnh, kích thước, và có cần đổi sang iOS không.

---

## 5. Mod ảnh thẻ cầu thủ

**Bước 1. Xuất ảnh gốc ra PNG** để xem kích thước và bố cục:
```
modkit export-image goc\ui\Data\Thumbnail\Player\Variation2022\88046292753409_l.uasset thegoc_l.png
```

**Bước 2. Làm ảnh mới** (PNG, nền trong suốt):

| File | Kích thước nên làm | Cách thay |
|---|---|---|
| `<mã thẻ>_l` (ảnh lớn) | **512×720** (dọc) | `--fit stretch` |
| `<mã thẻ>_` (ảnh nhỏ) | đúng kích thước ảnh gốc (xem `info`) | `--fit cover` (mặc định) |

> Vì sao ảnh lớn làm 512×720 và dùng `stretch`: texture lưu dạng vuông 512×512, nhưng game kéo giãn nó thành 512×720 khi hiển thị. Làm ảnh 512×720 rồi để Modkit nén về 512×512 thì lên game sẽ đúng tỉ lệ, không bị méo.

**Bước 3. Thay ảnh:**
```
modkit replace-image goc\ui\Data\Thumbnail\Player\Variation2022\88046292753409_l.uasset anh_moi_512x720.png moi\88046292753409_l.uasset --fit stretch
modkit replace-image goc\ui\Data\Thumbnail\Player\Variation2022\88046292753409_.uasset  anh_nho.png        moi\88046292753409_.uasset
```
Ghi file kết quả vào một thư mục riêng (ở đây là `moi\`). Chỉ những file trong thư mục này được đóng gói ở mục 9.

**Bước 4. Kiểm tra lại:**
```
modkit export-image moi\88046292753409_l.uasset kiemtra.png
```
Mở `kiemtra.png`: thấy ảnh mới của bạn là đúng. Ảnh trông hơi bẹp vì là ảnh vuông; vào game sẽ được kéo lại đúng tỉ lệ.

---

## 6. Mod mặt cầu thủ (texture 3D)

Mặt cầu thủ gồm model `SK_<mã>_Face` và các texture `T_<mã>_Face_D/_N/_SRO`. Bạn **chỉ nên đổi texture màu `_D`**, ví dụ chỉnh tông da, râu, hình xăm. **Giữ nguyên bố cục UV** của ảnh gốc.

```
modkit extract D:\EfootxiGoc\pak\pc0102_mobile_ios.utoc goc --find T_12345_Face
modkit export-image goc\character\RealFace\T_12345_Face_D.uasset face_D.png
(sửa face_D.png, giữ nguyên kích thước)
modkit replace-image goc\character\RealFace\T_12345_Face_D.uasset face_D_moi.png moi\T_12345_Face_D.uasset --fit stretch
```
- Nếu `info` báo texture có mip trong `.ubulk`, giải nén cả file `.ubulk` cùng tên và để nó nằm cạnh file `.uasset`. Modkit tự dùng, hoặc chỉ định bằng `--ubulk`. Kết quả gộp thành một file `.uasset`.
- Không đổi được hình khối khuôn mặt (model). Thay `SK_..._Face` từ cầu thủ khác gần như luôn lỗi, vì khung xương và vật liệu phải khớp.

---

## 7. Mod logo, áo, ảnh khác

Cách làm giống mục 5: `find` → `extract` → `export-image` → sửa → `replace-image` (giữ đúng kích thước gốc, `--fit stretch`).

---

## 8. Lấy mod từ bản Android sang iOS

Mod hoặc dữ liệu Android dùng file `_mobile_and` với texture ETC2. Bạn có thể lấy các package ảnh trong đó và đổi sang iOS:
```
modkit find D:\ModAndroid 12345
modkit extract D:\ModAndroid\pc5000_mobile_and.utoc goc_android --find 12345
modkit to-ios goc_android\ui\Data\Thumbnail\Player\12345_.uasset moi\12345_.uasset
```
- `to-ios` đổi ETC2 (và ASTC, DXT) sang BGRA8. Từng pixel được giữ nguyên.
- Chỉ đổi được **ảnh (texture)**. Sân đấu, model và shader của Android thì không đổi được. Xem mục 11 và 12.
- Lệnh `pack` sẽ cảnh báo nếu trong thư mục còn texture dạng Android.

---

## 9. Đóng gói thành mod

Đặt **tất cả file `.uasset` đã sửa** vào một thư mục, ví dụ `moi\`. Cấu trúc thư mục con không quan trọng, vì Modkit đọc đường dẫn có sẵn bên trong từng file. Sau đó:
```
modkit pack moi D:\ModCuaToi\dong_goi --name pc9500 --zip
```
Kết quả:
```
dong_goi\pc9500_mobile_ios.pak
dong_goi\pc9500_mobile_ios.ucas
dong_goi\pc9500_mobile_ios.utoc
dong_goi\pc9500-mod.zip        ← file để chia sẻ (bên trong là pak\pc9500_mobile_ios.*)
```
**Quy tắc đặt tên `--name`:**
- Dạng `pc` + 4 chữ số, **không trùng gói có sẵn** trong `pak/` hay `livedata/`. Nên dùng `pc9500` đến `pc9899`.
- Mỗi mod một số khác nhau. Hai mod cùng tên sẽ ghi đè nhau.
- Một gói có thể chứa nhiều cầu thủ.

Modkit tự đọc lại toàn bộ gói vừa đóng để kiểm tra. Nếu có gì sai, nó báo **LOI** và dừng.

---

## 10. Cài mod và thử

1. **Tắt hẳn game** trên iPhone.
2. Giải nén `pc9500-mod.zip`, chép **cả 3 file** vào `Efootxi-China-Data/pak/` bằng 3uTools hoặc ứng dụng Tệp.
3. Mở game, rồi xem thẻ hoặc cầu thủ vừa mod.
4. Gỡ mod: tắt game, xóa 3 file `pc9500_mobile_ios.*`, rồi mở lại.

> **Lưu ý (thử nghiệm):** game nạp thêm gói trong `pak/`, nhưng thứ tự ưu tiên giữa gói mod và gói gốc chưa được kiểm chứng cho mọi loại ảnh. Nếu hình vẫn như cũ, nghĩa là gói gốc đang được ưu tiên. Khi đó hãy gửi gói mod cho người làm bản cài để đưa vào `livedata` của IPA; cách này chắc chắn chạy. Ảnh cho những package **chưa có** trong game, như ảnh thẻ của một thẻ đang bị đen, thì không bị gói gốc che.

Hướng dẫn cài chi tiết, cách gỡ và bảng lỗi khi cài nằm trong file **HUONG-DAN-MOD.md**.

---

## 11. Đóng gói sân đấu để chia sẻ

Sân đấu là một gói `pc30xx_mobile_ios` hoàn chỉnh. Modkit **không tạo sân mới**, nhưng giúp kiểm tra và đóng gói sân iOS sẵn có.

**Kiểm tra sân là iOS hay Android:**
```
modkit check D:\San\pc3002_mobile_ios.utoc
```
- `KET LUAN: khong thay dau hieu Android` → dùng được.
- `CO DAU HIEU ANDROID` → lên iPhone sẽ bị khán đài trắng hoặc lỗi. Đừng chia sẻ bản này.

**Đóng gói** (thư mục chứa đủ bộ 3 file của một hoặc nhiều sân):
```
modkit zip-stadium D:\San D:\San\san-pc3002.zip
```
Người nhận giải nén, rồi chép 3 file vào thư mục game. Game tự cài sân lúc mở (xem HUONG-DAN-MOD.md, phần 1). Không đóng gói `pc3001` và `pc3011`, vì đây là sân gốc.

---

## 12. Những gì không làm được

| Muốn làm | Vì sao không được | Thay thế |
|---|---|---|
| Sửa chỉ số, tên, vị trí, kỹ năng | Nằm trong dữ liệu `dt870` có kiểm tra mã băm | Gửi yêu cầu cho người làm bản cài |
| Thêm cầu thủ, thẻ hay gói thẻ mới | Cần dữ liệu thẻ và cấu hình gói trong IPA | Như trên. Bạn có thể làm sẵn **ảnh thẻ** theo mục 5 và gửi kèm |
| Đổi model 3D (mặt, giày, áo 3D) | Model phải khớp khung xương và vật liệu | Chỉ đổi texture màu `_D` |
| Chuyển sân Android sang iOS | Shader Android không chạy trên Metal | Dùng sân bản iOS |
| Sửa file trong `livedata/` | Game kiểm tra và ghi đè lại | Dùng gói mới trong `pak/` |

---

## 13. Lỗi thường gặp

| Thông báo / hiện tượng | Cách xử lý |
|---|---|
| `LOI: ... khong phai file .utoc IoStore` | Chọn đúng file `.utoc` (không phải `.pak`/`.ucas`). |
| `extract` báo lỗi đọc | Thiếu file `.ucas` cùng tên cạnh `.utoc`. |
| `texture co mip nam trong file .ubulk` | Giải nén thêm file `.ubulk` cùng tên, để cạnh file `.uasset` hoặc dùng `--ubulk`. |
| `chua ho tro dinh dang ...` | Định dạng ảnh hiếm, chưa hỗ trợ. Chọn texture khác hoặc báo lại. |
| `package ... khong nam trong /Game/Assets/` | File không phải tài nguyên của game. Bỏ ra khỏi thư mục pack. |
| `CANH BAO: ... dang PF_ETC2` khi pack | Chạy `to-ios` cho file đó trước. |
| Vào game mặt/ảnh bị **trắng** | Texture còn dạng Android. Chạy `to-ios` hoặc `replace-image` rồi pack lại. |
| Ảnh thẻ lớn bị **méo/bẹp** | Làm ảnh 512×720 và dùng `--fit stretch`. |
| Hình không đổi | Xem lưu ý ở mục 10 (thứ tự ưu tiên gói). |
| Game văng sau khi cài mod | Gỡ mod (xóa 3 file), mở lại game, rồi kiểm tra lại từng file đã sửa. |

---

*Efootxi Modkit chỉ đọc và ghi file trên máy tính, không kết nối mạng, không đụng vào dữ liệu tài khoản. Hãy ghi nguồn khi chia sẻ ảnh hay mod của người khác.*
