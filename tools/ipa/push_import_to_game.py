import asyncio
import os
import sys
import time
from pathlib import Path
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

CHUNK_SIZE = 4 * 1024 * 1024
IMPORT_DIR = Path(r"D:\Efootxi2027-iOS\update-181\Efootxi-Import")

GAME_BUNDLE_IDS = [
    "jp.konami.pesactionmobile",
    "jp.konami.pesactionmobile.zero",
]

async def push_file(afc, local_path: Path, remote_path: str):
    size = local_path.stat().st_size
    temp_path = f"{remote_path}.uploading"
    try:
        if await afc.exists(temp_path):
            await afc.rm(temp_path)
    except Exception:
        pass

    h = await afc.fopen(temp_path, "w")
    done = 0
    t0 = time.time()
    try:
        with open(local_path, "rb") as f:
            while chunk := f.read(CHUNK_SIZE):
                await afc.fwrite(h, chunk)
                done += len(chunk)
    finally:
        await afc.fclose(h)

    if await afc.exists(remote_path):
        await afc.rm(remote_path)
    await afc.rename(temp_path, remote_path)
    elapsed = max(0.01, time.time() - t0)
    print(f"  [OK] {local_path.name} ({size / (1024*1024):.2f} MB, {size / (1024*1024)/elapsed:.1f} MB/s)", flush=True)

async def push_import_to_bundle(bundle_id):
    print(f"\n=======================================================")
    print(f"[*] Nạp Efootxi-Import vào game: {bundle_id}")
    print(f"=======================================================")
    try:
        ld = await create_using_usbmux()
        async with await HouseArrestService.create(ld, bundle_id) as afc:
            target_dir = "/Documents/Efootxi-Import"
            await afc.makedirs(target_dir)

            total_files = list(IMPORT_DIR.iterdir())
            print(f"[*] Đang truyền {len(total_files)} file vào {target_dir}...")
            for f in sorted(total_files, key=lambda x: x.stat().st_size):
                if f.is_file():
                    remote_file = f"{target_dir}/{f.name}"
                    await push_file(afc, f, remote_file)

            print(f"\n[THÀNH CÔNG] Toàn bộ file đã được nạp vào {target_dir} của {bundle_id}!")
            print("[*] Danh sách file trong remote Efootxi-Import:")
            print(await afc.listdir(target_dir))
    except Exception as e:
        print(f"[!] Lỗi khi nạp vào {bundle_id}: {type(e).__name__}: {e}")

async def main():
    for bid in GAME_BUNDLE_IDS:
        await push_import_to_bundle(bid)

if __name__ == "__main__":
    asyncio.run(main())
