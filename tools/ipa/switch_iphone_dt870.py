import asyncio
import sys
import os
from pathlib import Path
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

sys.stdout.reconfigure(encoding='utf-8', errors='replace', line_buffering=True)

CHUNK = 4 * 1024 * 1024
BUNDLE_ID = 'jp.konami.pesactionmobile'

SAFE_CPK = Path(r'D:\Efootxi2027-iOS\update-181\backup_dt870\01_safe_x36_an_toan\dt870_mobile_ios.cpk')
SAFE_JSON = Path(r'D:\Efootxi2027-iOS\update-181\backup_dt870\01_safe_x36_an_toan\import.json')

AO_CPK = Path(r'D:\Efootxi2027-iOS\update-181\backup_dt870\02_thu_ao_108_5082\dt870_mobile_ios.cpk')
AO_JSON = Path(r'D:\Efootxi2027-iOS\update-181\backup_dt870\02_thu_ao_108_5082\import.json')

IMPORT_DIR = Path(r'D:\Efootxi2027-iOS\update-181\Efootxi-Import')

async def upload_file(afc, local_path: Path, remote_path: str):
    temp = f"{remote_path}.uploading"
    if await afc.exists(temp):
        await afc.rm(temp)
    h = await afc.fopen(temp, 'w')
    try:
        with open(local_path, 'rb') as f:
            while chunk := f.read(CHUNK):
                await afc.fwrite(h, chunk)
    finally:
        await afc.fclose(h)
    if await afc.exists(remote_path):
        await afc.rm(remote_path)
    await afc.rename(temp, remote_path)

async def check_status():
    print(f"\n[*] Kiểm tra trạng thái dt870 trên iPhone ({BUNDLE_ID}):")
    ld = await create_using_usbmux()
    async with await HouseArrestService.create(ld, BUNDLE_ID) as afc:
        p = '/Documents/Efootxi-China-Data/livedata/dt870_mobile_ios.cpk'
        if await afc.exists(p):
            st = await afc.stat(p)
            size = st.get('st_size', 0)
            print(f"  File hiện tại trong livedata: {size:,} bytes")
            if size == 27991866:
                print("  -> Đang dùng: BẢN AN TOÀN (Safe x36 - Không 4 áo)")
            elif size == 27998307:
                print("  -> Đang dùng: BẢN THỬ ÁO (Thu-ao - Có 4 áo đội 108/5082)")
            else:
                print(f"  -> Bản khác hoặc phiên bản cũ ({size:,} bytes)")
        else:
            print("  [!] Không tìm thấy dt870_mobile_ios.cpk trong livedata!")
        
        # Check if backup exists
        if await afc.exists('/Documents/backup_dt870'):
            print("  Thư mục backup trên iPhone: CÓ SẴN (/Documents/backup_dt870/)")

async def switch_mode(mode: str):
    is_safe = (mode.lower() == 'safe')
    src_cpk = SAFE_CPK if is_safe else AO_CPK
    src_json = SAFE_JSON if is_safe else AO_JSON
    name = "BẢN AN TOÀN (x36)" if is_safe else "BẢN THỬ ÁO (108/5082)"

    print(f"\n[*] Đang chuyển iPhone sang: {name}")
    print(f"    CPK: {src_cpk.name} ({src_cpk.stat().st_size:,} bytes)")

    ld = await create_using_usbmux()
    async with await HouseArrestService.create(ld, BUNDLE_ID) as afc:
        # We prepare /Documents/Efootxi-Import
        target_dir = '/Documents/Efootxi-Import'
        await afc.makedirs(target_dir)

        # Upload dt870 and import.json
        await upload_file(afc, src_cpk, f"{target_dir}/dt870_mobile_ios.cpk")
        await upload_file(afc, src_json, f"{target_dir}/import.json")

        # Also ensure pc9340..pc9346 exist in Efootxi-Import (if not already there)
        existing = await afc.listdir(target_dir) if await afc.exists(target_dir) else []
        for f in sorted(IMPORT_DIR.iterdir()):
            if f.name.startswith('pc934') and f.name not in existing:
                await upload_file(afc, f, f"{target_dir}/{f.name}")

        print(f"\n[THÀNH CÔNG] Đã nạp {name} vào /Documents/Efootxi-Import trên iPhone!")
        print("  -> Bạn chỉ cần vuốt tắt game và mở lại, game sẽ tự cập nhật bản này!")

if __name__ == '__main__':
    arg = sys.argv[1].lower() if len(sys.argv) > 1 else 'status'
    if arg in ('safe', 'ao'):
        asyncio.run(switch_mode(arg))
    else:
        asyncio.run(check_status())
