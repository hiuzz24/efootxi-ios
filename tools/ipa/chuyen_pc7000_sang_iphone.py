import asyncio
import os
import sys
import time
from pathlib import Path
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

sys.stdout.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)

CHUNK_SIZE = 16 * 1024 * 1024
PC7000_DIR = Path(r"D:\Efootxi2027-iOS\review\bet365\phone-scan\files\Documents\pak")
FILES_TO_PUSH = [
    PC7000_DIR / "pc7000_mobile_ios.utoc",
    PC7000_DIR / "pc7000_mobile_ios.ucas",
]

async def push_file(afc, src: Path, dest_path: str):
    size = src.stat().st_size
    temp_path = dest_path + ".uploading"
    print(f"\n[+] Đang đẩy: {src.name} ({size / (1024*1024):.1f} MB) -> {dest_path}", flush=True)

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
        raise RuntimeError(f"Lỗi kích thước: local={size}, remote={remote_size}")

    if await afc.exists(dest_path):
        await afc.rm_single(dest_path)
    await afc.rename(temp_path, dest_path)
    print(f"[THÀNH CÔNG] Đã lưu: {dest_path} ({remote_size:,} bytes)", flush=True)

async def main():
    print("[*] Đang chờ kết nối iPhone qua USB (hãy cắm cáp và mở khóa màn hình)...", flush=True)
    ld = None
    t_start = time.time()
    while time.time() - t_start < 120:
        try:
            ld = await create_using_usbmux(connection_type="USB")
            if ld:
                break
        except Exception:
            pass
        await asyncio.sleep(2)
        print(".", end="", flush=True)

    if not ld:
        print("\n[!] Hết thời gian chờ: Chưa nhận diện được iPhone.")
        print("    Vui lòng kiểm tra lại dây cáp, mở khóa màn hình và chọn 'Tin cậy máy tính này'.")
        return

    name = ld.all_values.get("DeviceName")
    print(f"\n[+] ĐÃ KẾT NỐI: {name}", flush=True)

    # Thử các bundle ID của game
    candidates = ["jp.konami.pesactionmobile", "jp.konami.pesactionmobile.zero"]
    afc = None
    for b in candidates:
        try:
            afc = await HouseArrestService.create(ld, b, documents_only=True)
            print(f"[+] Tìm thấy ứng dụng: {b}", flush=True)
            break
        except Exception:
            pass

    if not afc:
        print("[!] Không thể truy cập thư mục Documents của game.")
        return

    async with afc:
        # Kiểm tra các thư mục chứa pak
        targets_dirs = ["/Documents/pak", "/Documents/Efootxi-China-Data/pak"]
        for dest_dir in targets_dirs:
            if await afc.exists(dest_dir):
                print(f"\n[*] Đẩy vào thư mục: {dest_dir}", flush=True)
                for src in FILES_TO_PUSH:
                    dest = f"{dest_dir}/{src.name}"
                    await push_file(afc, src, dest)

        print("\n[THÀNH CÔNG] ĐÃ HOÀN TẤT ĐẨY pc7000 ĐÃ LÀM SẠCH VÀO IPHONE!", flush=True)

if __name__ == "__main__":
    asyncio.run(main())
