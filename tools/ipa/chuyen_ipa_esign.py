import asyncio
import os
import sys
import time
from pathlib import Path
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

CHUNK_SIZE = 8 * 1024 * 1024
ESIGN_BUNDLE_ID = "p3.xyz.yyyue.esign"

IPA_FILES = [
    Path(r"D:\Telegram\BLV-Theo-Tran\Efootxi-China-V17-BLV-Theo-Tran-Buff.ipa"),
    Path(r"D:\Telegram\BLV-Theo-Tran\Efootxi-China-V17-BLV-Theo-Tran-Goc.ipa"),
]


async def transfer_file(afc, src: Path, dest_dir: str):
    size = src.stat().st_size
    dest_path = f"{dest_dir}/{src.name}"
    temp_path = f"{dest_path}.uploading"

    print(f"\n[+] Bắt đầu truyền: {src.name} ({size / (1024*1024):.1f} MB) -> {dest_path}", flush=True)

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
    print("[*] Kết nối iPhone cho ESign...", flush=True)
    ld = await create_using_usbmux(connection_type="USB")
    print(f"[+] Thiết bị: {ld.all_values.get('DeviceName')}", flush=True)

    async with await HouseArrestService.create(ld, ESIGN_BUNDLE_ID) as afc:
        dest_dir = "/Documents/Downloads"
        if not await afc.exists(dest_dir):
            await afc.mkdir(dest_dir)

        for ipa in IPA_FILES:
            if not ipa.exists():
                print(f"[!] File không tồn tại: {ipa}", flush=True)
                continue
            await transfer_file(afc, ipa, dest_dir)

        print("\n[+] Hoàn tất! Danh sách file trong ESign Downloads:", flush=True)
        print(await afc.listdir(dest_dir), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
