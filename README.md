# efootxi-ios

[![License: GPL-3.0](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-iOS%2015.0%2B-black.svg)]()
[![Architecture](https://img.shields.io/badge/Architecture-ARM64-orange.svg)]()

Mã nguồn mở bản mod eFootball / Efootxi cho iOS (`efootxi-1.8.1-r1812+ios` / `x37j`): gồm nhân server offline C++17, dylib hook Objective-C++ `ZiruOffline.dylib` (120 FPS ProMotion, I/O redirect, Python bridge, STUN redirect), gateway & panel EFX Python, server Friend Match tự host, Modkit, bộ tool add thẻ DIY / sửa `dt870` và eFootbase Editor.

- **Chủ bản iOS:** **iOSVN** ([GitHub @iOSVNNews](https://github.com/iOSVNNews))
- **Tải data game & IPA:** [https://t.me/ioscrackvn](https://t.me/ioscrackvn)
- **Giấy phép:** GNU General Public License v3.0 ([LICENSE](LICENSE))

---

## Cấu trúc mã nguồn

| Thư mục | Vai trò |
|---|---|
| `core/` | Nhân server offline C++17, mã hóa `AES-256-CBC + zlib/gzip + msgpack`, đọc ZIP/CPK/IoStore |
| `ios/` | Mã nguồn `ZiruOffline.dylib` (Metal 120 FPS, `CADisplayLink`, `NSURLProtocol`, `EfootxiPython.inc`, `PnpStun.inc`) |
| `efootxi/` | Runtime Python x37j (`bridge/`), giao diện panel EFX (`panel/`), gateway (`gateway-release/work/tools/`) |
| `online/` | Server Friend Match tự host (`server/`), client (`client/`), file mẫu `online.example.json` |
| `modkit/` | Efootxi Modkit: tìm, trích xuất và đóng gói `.utoc`/`.ucas`/`.pak` cho iOS |
| `tools/` | Tool làm thẻ DIY (`diy/`), legends (`legends/`), merge `dt870` (`import181/mk/`), build IPA (`v18/`, `v18_efx/`, `x37/`, `ipa/`), Master League, âm thanh |
| `docs/` | eFootbase Editor web (`index.html`, `run_efootbase_server.py`) và ghi chú kỹ thuật (`guides/`) |
| `fonts_vn/` | Font tiếng Việt `.ufont` cho Unreal Engine Slate |

---

## Build & Tự host Server Online

1. **Build `ZiruOffline.dylib`:** Workflow [`.github/workflows/efx-v17-dylib.yml`](.github/workflows/efx-v17-dylib.yml) build 2 bản `offline` (`-DEFOOTXI_IOS`) và `online` (`-DEFOOTXI_IOS -DPES_NO_PUBLIC`) trên macOS runner.
2. **Chơi với bạn (LAN / Online):** Mặc định ở x37 chế độ **LAN** chạy thẳng không cần server. Muốn đá Online qua Internet thì cài lên VPS Ubuntu 24.04 (mở `TCP 8443`, `TCP/UDP 3478`, `TCP 5349`, `UDP 49160-49259`):
   ```bash
   sudo bash online/server/setup_ec2.sh <YOUR_SERVER_IP>
   ```
   Sau đó lấy `/etc/pes-no-public/client.json` trên VPS (hoặc điền theo [`online/online.example.json`](online/online.example.json)) đặt vào `Payload/PESmobile.app/efootxi/online.json` khi đóng IPA hoặc `Documents/PES2027-online.json` trên máy.
3. **eFootbase Editor:**
   ```bash
   python docs/run_efootbase_server.py 8080
   ```

---

## Tác dụng các thư mục dữ liệu game (iPhone)

Trên iPhone (truy cập qua **Tệp / Files** hoặc **3uTools** → Tài liệu của game), dữ liệu tách khỏi IPA và nằm trong `Documents/`:

### Bên trong `Documents/Efootxi-China-Data/`
| Thư mục | Tác dụng | Lưu ý khi thao tác |
|---|---|---|
| `pak/` | Chứa các gói đồ hoạ IoStore (`.pak` + `.ucas` + `.utoc`): gói nền game (`pc0000`, `pc0100`), skin/thẻ/mặt/áo mod thêm (`pc9500`–`pc9899`) | Chép mod ảnh/thẻ/áo tự đóng vào đây; không xoá gói nền gốc |
| `cpk/` | Chứa file dữ liệu bảng và âm thanh `.cpk` (`dt500` nhạc/hiệu ứng, symlink `dt870_mobile_ios.cpk`) | Không tự chép đè lẻ `dt870` vào đây vì lệch hash với `version.bin` |
| `Download/` | Chứa sân vận động tải thêm (`pc30xx_mobile_ios.*`), file cấu hình mã hoá `version.bin`, danh sách sân `version_stadium.bin` và symlink gói bình luận đang dùng | Chép đủ 3 file sân vào thư mục game hoặc vào thẳng đây, game tự nhận và ghi `version_stadium.bin` |
| `livedata/` | Kho chuẩn lưu các gói cập nhật của bản mod và `dt870` (được kiểm tra SHA-256 theo `native-manifest.json` / `efx-import.json` rồi tự link ra `pak/`, `cpk/`, `Download/`) | **Không chép đè tay vào đây** — game tự kiểm tra mã băm và khôi phục khi khởi động |

### Các thư mục khác trong Sandbox
| Vị trí | Tác dụng |
|---|---|
| `Documents/SaveData/` | Lưu cài đặt game và sơ đồ đội hình đã xếp (`SYSTEM/SYSTEM000`) |
| `Documents/BinhLuan/` | Chứa nhiều file bình luận `.cpk`; mỗi lần mở game sẽ tự chọn ngẫu nhiên 1 bộ để link vào `Download/dt510_eng_mobile_all.cpk` |
| `Documents/Efootxi-Import/` | Thư mục nạp gói data/`dt870` mới kèm `import.json`; mở game sẽ tự kiểm tra SHA-256, cài vào `livedata/` rồi đổi tên thành `Efootxi-Import.da-cai-...` |
| `Documents/Efootxi-China-logs/` | Log chạy Python, mạng, Live Update và crash stack trace để kiểm tra lỗi |
| `Library/Application Support/Efootxi2027-China/.../local-club.sqlite3` | Database tài khoản myClub offline (cầu thủ đang sở hữu, HLV, điểm luyện, giải đấu) |

---

## Hướng dẫn add mod thẻ vào bản iOS

Tuỳ bạn muốn **thay ảnh thẻ có sẵn** hay **tạo hẳn thẻ mới** mà làm theo một trong hai cách dưới đây:

### Cách 1: Thay ảnh thẻ / mặt / áo có sẵn bằng `modkit`
Dùng khi cầu thủ hoặc thẻ đã tồn tại trong game, bạn chỉ muốn thay hình:
```bash
# 1. Tìm file chứa cầu thủ hoặc thẻ trong thư mục pak/ hoặc livedata/ lấy từ iPhone
python modkit/efootxi_modkit.py find <thu_muc_data_ios> <ma_cau_thu>

# 2. Trích xuất .uasset gốc (chỉ lấy đúng file cần sửa)
python modkit/efootxi_modkit.py extract <file.utoc> goc --find <ma_the>

# 3. Thay ảnh PNG nền trong suốt (ảnh lớn _l làm 512x720 và thêm --fit stretch để game kéo không méo)
python modkit/efootxi_modkit.py replace-image goc/.../<ma_the>_l.uasset anh_512x720.png moi/<ma_the>_l.uasset --fit stretch
python modkit/efootxi_modkit.py replace-image goc/.../<ma_the>_.uasset anh_nho.png moi/<ma_the>_.uasset

# 4. Đóng thành bộ 3 file iOS (.pak / .ucas / .utoc)
python modkit/efootxi_modkit.py pack moi out_mod --name pc9500 --zip
```
Tắt hẳn game trên iPhone, chép 3 file `pc9500_mobile_ios.pak`, `.ucas`, `.utoc` vào `Documents/Efootxi-China-Data/pak/` (qua Tệp hoặc 3uTools) rồi mở lại game.

### Cách 2: Thêm thẻ mod mới hoàn toàn (DIY) bằng `tools/diy/build_diy.py`
Dùng khi muốn thêm thẻ mới có ID, chỉ số, vị trí, skill, booster và ảnh riêng (chi tiết trong [`tools/diy/HUONG-DAN-DIY.md`](tools/diy/HUONG-DAN-DIY.md)):
1. Chuẩn bị ảnh PNG nền trong suốt trong `tools/diy/anh/` theo tên `<key>`:
   - `<key>_head.png`: ảnh chân dung `512×512`.
   - `<key>_full.png`: ảnh thẻ lớn `1024×1024`.
   - `<key>_nen.png`: ảnh nền riêng (không có thì tự dùng nền Big Time).
2. Khai báo thẻ trong `tools/diy/diy_cards.json` (xem mẫu [`tools/diy/diy_cards.example.json`](tools/diy/diy_cards.example.json)): `key`, `player` / `pid` / `donor_card`, `kind` (`bigtime` / `epic` / `legendary`), `stats`, `position`, `style`, `skills`, `team` / `national`, `level_cap`, `label`.
3. Kiểm tra ID, mặt 3D và rating trước khi build:
   ```bash
   python tools/diy/build_diy.py --kiem-tra
   ```
4. Dựng dữ liệu thẻ:
   ```bash
   python tools/diy/build_diy.py
   ```
   Script sẽ tự ghi thêm cầu thủ vào `dt870_mobile_ios.cpk`, đóng gói ảnh vào `pc9320_mobile_ios.*`, cập nhật `legend_cards.json`, `legend_cards_buffed.json` và `native-manifest.json` để đóng lại IPA (hoặc nạp qua `Efootxi-Import`).

---

## Cách mở & sửa chi tiết `pc7000`, `dt500`, `dt510` và `dt870`

### 1. Giao diện UCL / biển quảng cáo / scoreboard (`pc7000_mobile_ios.*`)
Gói `pc7000_mobile_ios.pak/.ucas/.utoc` (mount `IDSPUCL27/Content/Assets/...`) chứa giao diện UCL (menu, scoreboard, emblem, biển quảng cáo sân, kit) **đồng thời giữ bảng Package Store** (~4.967 package nối tới 124 video nền thẻ `/Content/Movies/PlayerCard`). Nếu đóng mới lại toàn bộ `pc7000` bằng tool đóng gói thường mà mất Package Store, thẻ Epic/Big Time sẽ bị **đen nền**.

**Cấu trúc bên trong `pc7000_mobile_ios.*`:**
- `.utoc`: Mục lục IoStore (UE4.27), danh sách file (`DirectoryIndex`), bảng `ChunkOffsetLengths`, bảng `CompressionBlocks` (block 64 KB Zlib, có thể mã hóa AES trên bản gốc), SHA-1 metadata và chunk **Package Store** (type `10`).
- `.ucas`: Dữ liệu nén của từng `.uasset` (header texture / UI layout / material) và `.ubulk` (pixel mipmap độ phân giải cao).
- `.pak`: Gói phim nền/tài nguyên bổ sung đi kèm.

**Cách mở xem, trích PNG và thay ảnh/asset trực tiếp mà giữ nguyên Package Store:**
```bash
# 1. Xem danh sách asset bên trong pc7000 (lọc theo từ khóa như ui, ucl, T_90sysAd, Emblem...)
python tools/ipa/edit_pc7000.py list pc7000_mobile_ios.utoc --find T_90sysAd

# 2. Trích xuất asset (.uasset/.ubulk) và xuất sẵn ảnh .png để chỉnh trong Photoshop
python tools/ipa/edit_pc7000.py extract pc7000_mobile_ios.utoc pc7000_raw --find T_90sysAd --png

# 3. Đưa ảnh PNG mới vào lại đúng asset trong pc7000 (xuất bản sạch sang thư mục pc7000_patched/)
python tools/ipa/edit_pc7000.py replace-png pc7000_mobile_ios.utoc T_90sysAd_face_07_msk_alp_bsm banner_moi.png --out-dir pc7000_patched --fit cover
```
- Nếu asset nguồn là định dạng Android/PC (`ASTC`/`DXT`), thêm `--to-bgra8` để tự chuyển sang `PF_B8G8R8A8` chuẩn Metal của iPhone.
- Nếu sửa file UI nhị phân khác (không phải texture), dùng `replace-raw`:
  ```bash
  python tools/ipa/edit_pc7000.py replace-raw pc7000_mobile_ios.utoc <duong_dan_asset.uasset> <file_da_sua.uasset> --out-dir pc7000_patched
  ```
- Sau khi kiểm tra xong, tắt hẳn game và chép cả 3 file `.pak`, `.ucas`, `.utoc` trong `pc7000_patched/` vào `Documents/Efootxi-China-Data/pak/` (và `Documents/pak/` nếu máy dùng thư mục song song).
- **Nếu chỉ thêm vài màn/logo rời không đụng tới `pc7000`:** đóng thành gói mod riêng đặt tên trong dải `pc9500`–`pc9899` bằng `modkit`: `find` → `extract` → `replace-image` → `pack --name pc9500` (xem [`docs/guides/PC7000-VA-DONG-BO-SAVE.md`](docs/guides/PC7000-VA-DONG-BO-SAVE.md) để đối chiếu cấu trúc Package Store chuẩn).

### 2. Nhạc nền menu (`dt500_mobile_all.cpk`) — thay từng bài hát
File `dt500_mobile_all.cpk` là gói **CRI CPK**, bên trong chứa cặp bank chính `BGM_AM.acb` (bảng điều khiển cue, sequence, `WaveformTable` ghi sample rate / số sample / loop) và `BGM_AM.awb` (thùng chứa `AFS2` ghép 34 bài nhạc nền định dạng `.hca`).

**Cách mở `dt500`, nghe thử và thay riêng 1 bài nhạc:**
```bash
# 1. Xem các bank âm thanh trong dt500
python tools/music/edit_cpk_audio.py banks dt500_mobile_all.cpk

# 2. Liệt kê toàn bộ 34 track nhạc kèm StreamAwbId, thời lượng (giây), Hz và tên Cue
python tools/music/edit_cpk_audio.py list dt500_mobile_all.cpk --bank BGM_AM

# 3. Trích 1 bài (ví dụ id 0) hoặc cả 34 bài ra file .hca để nghe thử / kiểm tra độ dài
python tools/music/edit_cpk_audio.py extract dt500_mobile_all.cpk out_bgm --bank BGM_AM --id 0
```
4. Chuẩn bị file nhạc mới: đổi `.mp3` / `.wav` của bạn sang `.hca` 48000 Hz stereo bằng **VGAudioCli** / **CRI Atom Craft** (ví dụ: `VGAudioCli nhac_moi.wav nhac_moi.hca`).
5. Thay đúng track `id 0` trong `dt500` (script [`tools/music/edit_cpk_audio.py`](tools/music/edit_cpk_audio.py) tự đọc chunk `fmt ` trong `.hca` mới để cập nhật `NumChannels`, `SamplingRate`, `NumSamples` trong `WaveformTable`, `CueTable.Length`, `StreamAwbAfs2Header` và `StreamAwbHash` — tránh lỗi bài mới bị cắt cụt theo độ dài bài cũ):
   ```bash
   python tools/music/edit_cpk_audio.py replace-hca dt500_mobile_all.cpk dt500_moi.cpk --bank BGM_AM --id 0 --hca nhac_moi.hca
   ```
6. Đổi tên thành `dt500_mobile_all.cpk` và chép vào `Documents/Efootxi-China-Data/cpk/`.
- **Gộp nhiều gói `dt500` có sẵn thành playlist phát ngẫu nhiên (CRI Shuffle):**
  ```bash
  python tools/music/merge_dt500.py dt500_mobile_all.cpk GOI_GOC.cpk MOD1.cpk [MOD2.cpk ...]
  ```

### 3. Bình luận viên (`dt510_eng_mobile_all.cpk`) — thay câu thoại & trộn giọng
`dt510_eng_mobile_all.cpk` cũng là **CRI CPK**, nhưng chia thành **nhiều cặp bank `.acb`/`.awb`** theo ngữ cảnh (như `00_TEAM` gọi tên CLB, `10_PLAYER` gọi tên cầu thủ, các bank còn lại là câu bình luận bàn thắng, thẻ phạt, sút xa…). Mỗi câu bình luận được gắn với một `CueName` và `StreamAwbId`.

**Cách mở `dt510` và thay riêng 1 câu bình luận:**
```bash
# 1. Xem tất cả các bank .acb/.awb có trong dt510
python tools/music/edit_cpk_audio.py banks dt510_eng_mobile_all.cpk

# 2. Tìm kiếm tên Cue hoặc liệt kê câu thoại trong 1 bank cụ thể
python tools/music/edit_cpk_audio.py list dt510_eng_mobile_all.cpk --bank <TEN_BANK> --find GOAL

# 3. Trích câu bình luận cần nghe thử ra .hca
python tools/music/edit_cpk_audio.py extract dt510_eng_mobile_all.cpk out_blv --bank <TEN_BANK> --cue <TEN_CUE>

# 4. Thay câu bình luận đó bằng file .hca mới (thu âm / TTS đã chuyển sang .hca 48000 Hz)
python tools/music/edit_cpk_audio.py replace-hca dt510_eng_mobile_all.cpk dt510_moi.cpk --bank <TEN_BANK> --cue <TEN_CUE> --hca cau_noi_moi.hca
```
- **Xoay vòng nhiều bộ BLV khi mở game:** Chép nhiều file `.cpk` BLV vào `Documents/BinhLuan/` — mỗi lần mở game `efootxi_ios.py` tự chọn ngẫu nhiên 1 bộ khác lần trước và link ra `Download/dt510_eng_mobile_all.cpk`.
- **Trộn 2 giọng BLV nói xen kẽ trong cùng 1 file `.cpk`:**
  ```bash
  python tools/music/merge_dt510.py OUT.cpk MAIN.cpk OTHER.cpk --share=0.5
  ```
  Script giữ `00_TEAM` và `10_PLAYER` theo bộ chính để khớp ngữ pháp gọi tên, còn các câu tình huống chia theo tỉ lệ `--share`. Nếu binary `PESmobile` đã vá qua [`tools/ipa/apply_blv_theo_tran.py`](tools/ipa/apply_blv_theo_tran.py), [`efootxi_commentary.py`](efootxi/gateway-release/work/tools/efootxi_commentary.py) tự đảo giọng A/B sau mỗi trận.

### 4. Database game (`dt870_mobile_ios.cpk`) — mở bảng `.bin`, sửa chỉ số, tuổi & tên phụ thẻ
Khác với `dt500`/`dt510`, `dt870_mobile_ios.cpk` có **header/TOC CPK được mã hóa riêng cho iOS** và các bảng bên trong nén/XOR bằng header **`WESYS`**.

**Các bảng quan trọng bên trong `dt870_mobile_ios.cpk`:**
- `common/etc/pesdb/Player.bin`: mỗi cầu thủ là bản ghi nhị phân **400 byte** (147 tham số bit-packed: 26 chỉ số 40–103, vị trí, chân thuận, chiều cao, cân nặng, tuổi tại bit `536`, play style tại param `61`, booster `144`/`145`, các bit kỹ năng).
- `common/etc/appearance/PlayerAppearance.bin`: bản ghi **64 byte** liên kết ID mặt 3D, dáng người, kiểu tóc, màu da.
- `common/etc/pesdb/PlayerVariationDetail.bin`: bản ghi **168 byte** chứa dòng chữ phụ của thẻ (từ byte `12` đến `168`, ví dụ `Big Time ...` hoặc `POTW ...`).
- `common/etc/pesdb/PlayerBooster.bin`, `PlayerVariationPrSkill.bin`, `BootsList.bin`, `GloveList.bin`, `Coach.bin`, `Team.bin`, `common/etc/playercard/filenameConvTable.csv` (bảng ánh xạ ID ảnh thẻ/mini-face).

**Cách 1 — Xem và sửa nhanh 1 cầu thủ bằng [`tools/legends/edit_dt870.py`](tools/legends/edit_dt870.py):**
```bash
# 1. Tìm Card ID của cầu thủ muốn sửa
python tools/legends/edit_dt870.py find-player dt870_mobile_ios.cpk Messi

# 2. Xem toàn bộ chỉ số, tuổi, vị trí, skill và dòng label hiện tại của thẻ đó
python tools/legends/edit_dt870.py get-player dt870_mobile_ios.cpk 105568417094999

# 3. Sửa chỉ số / tuổi / style / skill / label và tự tạo sẵn gói Efootxi-Import để chép vào iPhone
python tools/legends/edit_dt870.py set-player dt870_mobile_ios.cpk dt870_moi.cpk 105568417094999 --stat finishing=97 --stat speed=90 --age 24 --label "Barca 2011" --add-skill "double touch" --import-dir Efootxi-Import
```

**Cách 2 — Giải nén toàn bộ `.bin` trong `dt870` để tự chỉnh sửa sâu rồi đóng gói lại:**
```bash
# 1. Giải mã WESYS tất cả 101 file ra thư mục dt870_unpacked/ (lưu _manifest.json)
python tools/legends/edit_dt870.py unpack dt870_mobile_ios.cpk dt870_unpacked

# (Chỉnh sửa các file .bin / filenameConvTable.csv trong dt870_unpacked/)

# 2. Nén lại WESYS, đóng CPK giữ nguyên header/TOC mã hóa iOS gốc + xuất thư mục Efootxi-Import
python tools/legends/edit_dt870.py pack dt870_mobile_ios.cpk dt870_unpacked dt870_moi.cpk --import-dir Efootxi-Import
```
Chép cả thư mục `Efootxi-Import/` (gồm `dt870_mobile_ios.cpk` + `import.json`) vào `Documents/` trên iPhone qua 3uTools/Tệp rồi mở lại game để máy tự kiểm tra SHA-256 và cập nhật `version.bin`.

---

## Lỗi trùng tên CPK / PAK và mod nào phải sửa `dt870`

### 1. Lỗi do lặp / trùng tên file `.cpk`, `.pak` (`.pak/.ucas/.utoc`)
- **Đè gói & đen nền thẻ:** Các gói đồ họa iOS đều đọc theo tên `pcXXXX_mobile_ios.*`. Nếu hai bản mod dùng trùng số gói, bản cài sau sẽ ghi đè bản trước (hoặc bị `efootxi_resources.py` / `efx_import.py` đẩy thành `*.previous-*`). Đè nhầm gói chứa Package Store làm game mất liên kết tới hiệu ứng nền thẻ → **đen nền thẻ cầu thủ**.
- **Trùng tên trong manifest:** Nếu hai file giải nén ra cùng tên trong `pak/` hoặc `cpk/`, `efootxi_resources.py` sẽ dừng và báo `Duplicate resource name`.
- **Trùng với dải tên có sẵn trong game/mod:**
  - Không đặt trùng các dải đã dùng: `pc0000`, `pc0100`, `pc3001`, `pc3011` (sân gốc), `pc7000`, `pc92xx`, `pc9301` (gói bỏ quảng cáo LED của `go_quang_cao.py`), `pc9302` (V18), `pc9320` (ảnh thẻ DIY), `pc9340`–`pc9346` (gói import).
  - Mod tự đóng thêm chỉ nên đặt trong dải **`pc9500`–`pc9899`**, mỗi mod một số riêng.
- **Không đổi tên thô `_mobile_and` sang `_mobile_ios`:** Nếu để cạnh nhau hai file `_mobile_and` và `_mobile_ios` cùng kích thước, `user_override()` sẽ coi là file chưa convert và thay thế; texture chưa convert sang `PF_B8G8R8A8` khi vào trận sẽ bị **trắng mặt / trắng sân**.

### 2. Mod nào phải sửa `dt870` (`dt870_mobile_ios.cpk`)?

| Loại mod | Có cần sửa `dt870`? | Lý do |
|---|---|---|
| Thay ảnh thẻ có sẵn, mặt 3D có sẵn, logo, áo, giày | **Không** | Chỉ thay texture trong gói `.pak/.ucas/.utoc` (`pc9500+`), không đổi ID hay chỉ số |
| Thêm sân vận động (`pc30xx`), nhạc/bình luận (`dt500`/`dt510`) | **Không** | Game nạp trực tiếp từ `Download/` hoặc `cpk/` riêng |
| **Thêm thẻ / cầu thủ / HLV mới hoàn toàn** | **Bắt buộc** | Cần thêm dòng ID vào `Player.bin`, `PlayerAppearance.bin`, `PlayerVariationDetail.bin` trong `dt870` |
| **Sửa chỉ số gốc, tên, vị trí, kỹ năng gốc, booster mới** | **Bắt buộc** | Các bảng thông số và `PlayerBooster.bin` nằm trong `dt870` |

### 3. Lỗi thường gặp khi add riêng `dt870` trên iOS & cách xử lý
Không thể chép đè lẻ một file `dt870_mobile_ios.cpk` sửa tay vào `Documents/cpk/` hoặc `livedata/` vì:
1. **Lệch SHA-256 trong `version.bin`:** Game iOS kiểm tra `dt870Hash` và `dt870FileSize` đối chiếu với `native-manifest.json` / `efx-import.json` qua `efootxi_livedata.py` trước khi ghi `Download/version.bin`. Chép đè file lẻ sẽ bị game trả về bản cũ.
2. **Treo màn hình chờ nếu rebuild sai cấu trúc CPK:** Nếu đóng lại `dt870_mobile_ios.cpk` làm mất mã hóa header/TOC hoặc chèn thêm file `.bin` mới làm đổi danh sách file so với container iOS gốc, game mở `dt870` xong sẽ **treo cứng ở màn hình tiêu đề sau `CMD_SET_TRACKRECORD`**. Khi sửa `dt870`, dùng [`tools/import181/mk/dt870_merge.py`](tools/import181/mk/dt870_merge.py) để giữ nguyên container và TOC mã hóa gốc, chỉ nối thêm dòng vào các bảng `.bin` sẵn có.
3. **Lệch hash khi vào My League:** Bản `dt870` đã merge trên iOS có hash khác bản gốc, từng gây lỗi `weekly_live_conditions_version_mismatch` (đã xử lý nhánh iOS trong `official_weekly.py`).
4. **Cách nạp riêng `dt870` đúng chuẩn vào máy đã cài game:** Đặt `dt870_mobile_ios.cpk` cùng file `import.json` (khai báo đúng `size` và `sha256`) vào thư mục `Efootxi-Import` rồi chép vào `Documents/` (xem [`efootxi/bridge/efx_import.py`](efootxi/bridge/efx_import.py) và [`tools/ipa/switch_iphone_dt870.py`](tools/ipa/switch_iphone_dt870.py)) để game tự kiểm tra hash, tạo symlink đồng bộ và cập nhật `version.bin`.

---

## Thông tin & Lời cảm ơn

- **Chủ dự án iOS:** **iOSVN** ([GitHub @iOSVNNews](https://github.com/iOSVNNews))
- **Tải data game:** [https://t.me/ioscrackvn](https://t.me/ioscrackvn)
- **Lời cảm ơn:** Cảm ơn **73efootball**, **efootxi**, **ziru** và **efootball Indo** vì bản mod Android của các bạn.
- **Giấy phép:** GNU General Public License v3.0 ([LICENSE](LICENSE)). Tài nguyên và thương hiệu eFootball thuộc Konami Digital Entertainment; mã nguồn chia sẻ cho mục đích nghiên cứu kỹ thuật và phi thương mại.
