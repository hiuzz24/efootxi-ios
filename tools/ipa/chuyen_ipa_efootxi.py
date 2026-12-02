import asyncio
import os
import sys
import time
from pathlib import Path
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

CHUNK_SIZE = 16 * 1024 * 1024
ESIGN_BUNDLE_ID = "p3.xyz.yyyue.esign"

SOURCE_BUFF = Path(r"D:\Efootxi2027-iOS\out\Efootxi-China-V17-Buff.ipa")
SOURCE_GOC = Path(r"D:\Efootxi2027-iOS\out\Efootxi-China-V17-Goc.ipa")
SOURCE_ONLINE = Path(r"D:\Efootxi2027-Online\out\Efootxi-Online-PRIVATE-V17-Buff.ipa")

TARGET_FILES = [
    (SOURCE_BUFF, "efootxi buff.ipa"),
    (SOURCE_GOC, "efootxi goc.ipa"),
    (SOURCE_ONLINE, "efootxi online.ipa"),
]


async def transfer_file(afc, src: Path, dest_dir: str, dest_name: str):
    size = src.stat().st_size
    dest_path = f"{dest_dir}/{dest_name}"
    temp_path = f"{dest_path}.uploading"

    print(f"\n[+] Truyền: {src.name} ({size / (1024*1024):.1f} MB) -> {dest_name}", flush=True)

    try:
        if await afc.exists(temp_path):
            await afc.rm_single(temp_path)
    except Exception:
        pass

    handle = await afc.fopen(temp_path, "w")
    done = 0
    last_print = -5
    t0 = time.time()
    try:
        with src.open("rb") as f:
            while chunk := f.read(CHUNK_SIZE):
                await afc.fwrite(handle, chunk)
                done += len(chunk)
                pct = int(done * 100 / size)
                if pct - last_print >= 5 or done == size:
                    elapsed = max(0.1, time.time() - t0)
                    speed = (done / (1024 * 1024)) / elapsed
                    eta = (size - done) / (1024 * 1024 * max(0.1, speed))
                    print(
                        f"    --> {pct:3d}% | {done / (1024*1024):6.1f} / {size / (1024*1024):6.1f} MB | {speed:4.1f} MB/s | Còn lại: {int(eta):2d}s",
                        flush=True,
                    )
                    last_print = pct
    finally:
        await afc.fclose(handle)

    st = await afc.stat(temp_path)
    remote_size = int(st.get("st_size", 0))
    if remote_size != size:
        raise RuntimeError(f"Lỗi dung lượng không khớp cho {dest_path}: local={size}, remote={remote_size}")

    if await afc.exists(dest_path):
        await afc.rm_single(dest_path)
    await afc.rename(temp_path, dest_path)
    print(f"[THÀNH CÔNG] Đã lưu: {dest_path} ({remote_size:,} bytes)", flush=True)


async def main():
    print("[*] Kết nối iPhone...", flush=True)
    ld = await create_using_usbmux(connection_type="USB")
    print(f"[+] Thiết bị: {ld.all_values.get('DeviceName')}", flush=True)

    async with await HouseArrestService.create(ld, ESIGN_BUNDLE_ID) as afc:
        dest_dir = "/Documents/Downloads"
        if not await afc.exists(dest_dir):
            await afc.mkdir(dest_dir)

        # Xóa các file cũ dài tên nếu còn tồn tại trong Downloads
        for old_file in [
            "Efootxi-China-V17-BLV-Theo-Tran-Buff.ipa",
            "Efootxi-China-V17-BLV-Theo-Tran-Goc.ipa",
            "Efootxi-China-V17-Buff.ipa",
            "Efootxi-China-V17-Goc.ipa",
            "Efootxi-Online-PRIVATE-V17-Buff.ipa",
        ]:
            p = f"{dest_dir}/{old_file}"
            if await afc.exists(p):
                try:
                    await afc.rm_single(p)
                    print(f"[-] Đã xóa file cũ: {old_file}")
                except Exception as e:
                    print(f"[!] Không xóa được {old_file}: {e}")

        # Truyền 2 bản mới
        for src, dest_name in TARGET_FILES:
            assert src.exists(), f"File nguồn không tồn tại: {src}"
            await transfer_file(afc, src, dest_dir, dest_name)

        print("\n[+] Hoàn tất! Danh sách file trong ESign Downloads:", flush=True)
        print(await afc.listdir(dest_dir), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
