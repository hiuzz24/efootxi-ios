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
GAME_BUNDLE_IDS = [
    "jp.konami.pesactionmobile.zero",
    "jp.konami.pesactionmobile",
]

IPA_FILES = [
    Path(r"D:\Efootxi2027-iOS\out\x35\Efootxi-China-181-EFX-x35-Buff.ipa"),
    Path(r"D:\Efootxi2027-iOS\out\x35\Efootxi-China-181-EFX-x35-Goc.ipa"),
]

IMPORT_DIR = Path(r"D:\Efootxi2027-iOS\update-181\Efootxi-Import")


async def ensure_dir(afc, path: str):
    parts = path.strip("/").split("/")
    curr = ""
    for p in parts:
        curr += f"/{p}"
        try:
            if not await afc.exists(curr):
                await afc.mkdir(curr)
        except Exception:
            pass


async def transfer_file(afc, src: Path, dest_dir: str, dest_name: str = None):
    if dest_name is None:
        dest_name = src.name
    size = src.stat().st_size
    dest_path = f"{dest_dir}/{dest_name}"
    temp_path = f"{dest_path}.uploading"

    print(f"\n[+] Đang truyền: {src.name} ({size / (1024*1024):.1f} MB) -> {dest_path}", flush=True)

    await ensure_dir(afc, dest_dir)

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
                if pct - last_print >= 10 or done == size:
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
    print(f"[OK] Đã lưu thành công: {dest_path}", flush=True)


async def transfer_directory(afc, src_dir: Path, target_parent: str):
    target_dir = f"{target_parent}/{src_dir.name}"
    print(f"\n[*] Đang đồng bộ thư mục {src_dir.name} -> {target_dir}...")
    await ensure_dir(afc, target_dir)
    for item in src_dir.iterdir():
        if item.is_file():
            await transfer_file(afc, item, target_dir, item.name)


async def main():
    print("=" * 70, flush=True)
    print(" BẮT ĐẦU CHUYỂN BẢN UPDATE X35 & EFOOTXI-IMPORT VÀO IPHONE", flush=True)
    print("=" * 70, flush=True)

    # 1. Kết nối Usbmux
    ld = await create_using_usbmux(connection_type="USB")
    dev_name = ld.all_values.get("DeviceName", "iPhone")
    print(f"[+] ĐÃ KẾT NỐI: {dev_name} ({ld.identifier}) - iOS {ld.product_version}\n", flush=True)

    # 2. Truyền Efootxi-Import vào Game Containers
    for game_id in GAME_BUNDLE_IDS:
        print(f"\n--- XỬ LÝ CONTAINER GAME: {game_id} ---", flush=True)
        try:
            ld_game = await create_using_usbmux(connection_type="USB")
            async with await HouseArrestService.create(ld_game, game_id) as afc_game:
                # Copy Efootxi-Import vào /Documents
                await transfer_directory(afc_game, IMPORT_DIR, "/Documents")
                # Also copy Efootxi-Import into /Documents/Efootxi-China-Data just in case
                await transfer_directory(afc_game, IMPORT_DIR, "/Documents/Efootxi-China-Data")
                print(f"[+] Đã chép Efootxi-Import vào game {game_id} thành công!")
        except Exception as e:
            print(f"[!] Bỏ qua {game_id}: {e}")

    # 3. Truyền IPA x35 và Efootxi-Import vào ESign
    print(f"\n--- XỬ LÝ CONTAINER ESIGN: {ESIGN_BUNDLE_ID} ---", flush=True)
    try:
        ld_esign = await create_using_usbmux(connection_type="USB")
        async with await HouseArrestService.create(ld_esign, ESIGN_BUNDLE_ID) as afc_esign:
            esign_dl = "/Documents/Downloads"
            await ensure_dir(afc_esign, esign_dl)

            # Truyền IPA Buff & Goc
            for ipa in IPA_FILES:
                if ipa.exists():
                    await transfer_file(afc_esign, ipa, esign_dl)
                else:
                    print(f"[!] Không thấy file IPA: {ipa}")

            # Truyền cả Efootxi-Import.zip vào ESign Downloads để người dùng tiện giải nén / lưu trữ
            import_zip = Path(r"D:\Telegram\Efootxi-Import.zip")
            if import_zip.exists():
                await transfer_file(afc_esign, import_zip, esign_dl)

            print("\n[+] Hoàn tất! Danh sách file trong ESign Downloads:", flush=True)
            print(await afc_esign.listdir(esign_dl), flush=True)
    except Exception as e:
        print(f"[!] Lỗi khi truyền sang ESign: {e}")

    print("\n" + "=" * 70, flush=True)
    print(" TOÀN BỘ DỮ LIỆU ĐÃ ĐƯỢC NẠP SANG IPHONE THÀNH CÔNG!", flush=True)
    print("=" * 70, flush=True)


if __name__ == "__main__":
    asyncio.run(main())
