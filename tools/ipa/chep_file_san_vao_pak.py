import asyncio
import sys
import time
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)

BUNDLE_ID = 'jp.konami.pesactionmobile'
SRC_DIR = '/Documents/Efootxi-China-Data/Download'
DST_DIR = '/Documents/pak'

STADIUM_FILES = [
    'pc3002_mobile_ios.pak',
    'pc3002_mobile_ios.utoc',
    'pc3002_mobile_ios.ucas',
    'pc3012_mobile_ios.pak',
    'pc3012_mobile_ios.utoc',
    'pc3012_mobile_ios.ucas',
]

def human_size(n):
    if n >= 1024 * 1024 * 1024:
        return f"{n / (1024**3):.2f} GB"
    elif n >= 1024 * 1024:
        return f"{n / (1024**2):.1f} MB"
    elif n >= 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n} B"

async def main():
    print("=" * 70)
    print("  CHÉP 6 FILE SÂN iOS VÀO THƯ MỤC GAME (Documents/pak/) TRÊN IPHONE")
    print("=" * 70)

    lockdown = await create_using_usbmux(connection_type='USB')
    dev_name = lockdown.all_values.get('DeviceName', 'iPhone')
    print(f"[+] Kết nối iPhone thành công: {dev_name} (iOS {lockdown.product_version})")

    async with await HouseArrestService.create(lockdown, BUNDLE_ID, documents_only=True) as afc:
        if not await afc.exists(DST_DIR):
            await afc.mkdir(DST_DIR)
            print(f"[+] Đã tạo thư mục đích: {DST_DIR}")

        # Kiểm tra file nguồn
        src_entries = await afc.listdir(SRC_DIR)
        dst_entries = await afc.listdir(DST_DIR)

        for fn in STADIUM_FILES:
            src_path = f"{SRC_DIR}/{fn}"
            dst_path = f"{DST_DIR}/{fn}"

            if fn not in src_entries:
                # Kiểm tra nếu nguồn nằm ở Documents/Download
                alt_src = f"/Documents/Download/{fn}"
                if await afc.exists(alt_src):
                    src_path = alt_src
                else:
                    print(f"[-] Không tìm thấy file nguồn cho: {fn}")
                    continue

            src_stat = await afc.stat(src_path)
            src_sz = int(src_stat.get('st_size', 0))

            if fn in dst_entries:
                dst_stat = await afc.stat(dst_path)
                dst_sz = int(dst_stat.get('st_size', 0))
                if dst_sz == src_sz:
                    print(f"  [ĐÃ CÓ] {fn:<25} ({human_size(src_sz)}) -> Bỏ qua")
                    continue
                else:
                    print(f"  [CẬP NHẬT] {fn:<25} (máy có {human_size(dst_sz)}, nguồn {human_size(src_sz)})...")
            else:
                print(f"  [CHÉP]   {fn:<25} ({human_size(src_sz)})...", flush=True)

            t0 = time.time()
            h_src = await afc.fopen(src_path, 'r')
            h_dst = await afc.fopen(dst_path, 'w')
            chunk_size = 4 * 1024 * 1024
            transferred = 0

            try:
                while True:
                    chunk = await afc.fread(h_src, chunk_size)
                    if not chunk:
                        break
                    await afc.fwrite(h_dst, chunk)
                    transferred += len(chunk)
                    if src_sz > 20 * 1024 * 1024:
                        pct = (transferred / src_sz) * 100
                        print(f"\r           Đang chép: {pct:5.1f}% ({human_size(transferred)} / {human_size(src_sz)})", end="", flush=True)
            finally:
                await afc.fclose(h_src)
                await afc.fclose(h_dst)

            dur = max(0.1, time.time() - t0)
            speed = (transferred / (1024 * 1024)) / dur
            print(f"\r  [CHÉP]   ✓ {fn:<25} hoàn tất ({human_size(transferred)}, {dur:.1f}s, {speed:.1f} MB/s)")

            # Xác minh
            check_st = await afc.stat(dst_path)
            check_sz = int(check_st.get('st_size', 0))
            if check_sz == src_sz:
                print(f"           [Xác nhận] Khớp kích thước {check_sz:,} bytes")
            else:
                print(f"           [CẢNH BÁO] Sai lệch kích thước: {check_sz} vs {src_sz}")

    print("\n" + "=" * 70)
    print("  HOÀN THÀNH CHÉP 6 FILE SÂN VÀO THƯ MỤC GAME (Documents/pak/)!")
    print("=" * 70)

if __name__ == '__main__':
    asyncio.run(main())
