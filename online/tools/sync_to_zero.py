import asyncio
import os
import sys
import time
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

SRC_BUNDLE = "jp.konami.pesactionmobile"
DST_BUNDLE = "jp.konami.pesactionmobile.zero"
CHUNK_SIZE = 4 * 1024 * 1024  # 4 MB

async def ensure_dirs(afc, path):
    parts = path.strip("/").split("/")
    cur = ""
    for p in parts:
        cur += "/" + p
        try:
            await afc.makedirs(cur)
        except Exception:
            pass

async def copy_one(afc_src, afc_dst, src_file, dst_file, sz):
    try:
        st = await afc_dst.stat(dst_file)
        if st.get("st_size") == sz:
            return "skipped"
    except Exception:
        pass

    parent = "/".join(dst_file.split("/")[:-1])
    await ensure_dirs(afc_dst, parent)

    tmp = dst_file + ".uploading"
    h_src = await afc_src.fopen(src_file, "r")
    h_dst = await afc_dst.fopen(tmp, "w")
    try:
        while True:
            chunk = await afc_src.fread(h_src, CHUNK_SIZE)
            if not chunk:
                break
            await afc_dst.fwrite(h_dst, chunk)
    finally:
        await afc_src.fclose(h_src)
        await afc_dst.fclose(h_dst)

    await afc_dst.rename(tmp, dst_file)
    return "copied"

async def scan(afc, root, excludes=()):
    res = []
    async def _walk(cur):
        try:
            items = await afc.listdir(cur)
        except Exception:
            return
        for it in sorted(items):
            if it in (".", ".."): continue
            if any(it.startswith(ex) for ex in excludes): continue
            full = f"{cur}/{it}"
            try:
                st = await afc.stat(full)
            except Exception:
                continue
            if st.get("st_ifmt") == "S_IFDIR":
                await _walk(full)
            else:
                res.append((full, st.get("st_size", 0)))
    await _walk(root)
    return res

async def main():
    print("=== DANG KET NOI DEVICE (2 CONCURRENT AFC SESSIONS) ===")
    ld1 = await create_using_usbmux()
    ld2 = await create_using_usbmux()
    
    async with await HouseArrestService.create(lockdown=ld1, bundle_id=SRC_BUNDLE) as afc_src:
        async with await HouseArrestService.create(lockdown=ld2, bundle_id=DST_BUNDLE) as afc_dst:
            print("Connected to both app containers successfully.")
            
            targets = [
                ("/Documents/SaveData", ()),
                ("/Documents/Download", ()),
                ("/Documents/PES2027-data", ()),
                ("/Documents/cpk", ()),
                ("/Documents/pak", ()),
                ("/Documents/Efootxi-China-Data", ("pak.before-native", "china-data-installed.before-native", ".downloads", ".china-staging")),
            ]
            
            all_files = []
            for root, exc in targets:
                f_list = await scan(afc_src, root, exc)
                print(f"Quet {root}: {len(f_list)} file")
                all_files.extend(f_list)
            
            try:
                st = await afc_src.stat("/Documents/ue4commandline.txt")
                all_files.append(("/Documents/ue4commandline.txt", st.get("st_size", 0)))
            except:
                pass
            
            total_sz = sum(sz for _, sz in all_files)
            print(f"\nTong cong: {len(all_files)} file | {total_sz / (1024*1024):.1f} MB")
            
            copied = 0
            skipped = 0
            bytes_done = 0
            t_start = time.time()
            
            for idx, (sf, sz) in enumerate(all_files, 1):
                df = sf
                t0 = time.time()
                status = await copy_one(afc_src, afc_dst, sf, df, sz)
                if status == "copied":
                    copied += 1
                    bytes_done += sz
                    speed = (sz / (1024*1024)) / max(time.time() - t0, 0.001)
                    if sz > 20 * 1024 * 1024 or idx % 25 == 0:
                        pct = (idx / len(all_files)) * 100
                        print(f"[{pct:5.1f}%] {idx}/{len(all_files)} | {sf.split('/')[-1]} ({sz/(1024*1024):.1f} MB) - {speed:.1f} MB/s", flush=True)
                else:
                    skipped += 1
            
            elapsed = time.time() - t_start
            print(f"\n=== HOAN TAT COPY DATA SANG BAN ZERO ===")
            print(f"File copy moi: {copied} ({bytes_done / (1024*1024):.1f} MB)")
            print(f"File da co san (bo qua): {skipped}")
            print(f"Thoi gian: {elapsed:.1f}s (Toc do trung binh: {(bytes_done/(1024*1024))/max(elapsed, 0.1):.1f} MB/s)")

asyncio.run(main())