import os
import shutil
import struct
import sys
import zlib
from pathlib import Path
from PIL import Image

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, r"D:\Efootxi2027-iOS\modkit")
import efootxi_modkit as mk

PC7000_DIR = Path(r"D:\Efootxi2027-iOS\review\bet365\phone-scan\files\Documents\pak")
UTOC_FILE = PC7000_DIR / "pc7000_mobile_ios.utoc"
UCAS_FILE = PC7000_DIR / "pc7000_mobile_ios.ucas"
BACKUP_DIR = Path(r"D:\Efootxi2027-iOS\review\bet365\backup_pc7000")

IMG_SLOT07 = Path(r"D:\Efootxi2027-iOS\review\bet365\bill_efootball_256.png")
IMG_SLOT08 = Path(r"D:\Efootxi2027-iOS\review\bet365\phone-scan\changed-banners\images\db32d86a93\Assets\bg\common\bill\konami\Meshes\T_bill_face_konami_01_00_bsm.png")

def build_replacement_texture(orig_uasset, orig_ubulk, img_path):
    t = mk.tex_parse(orig_uasset, orig_ubulk)
    assert t["fmt"] == "PF_B8G8R8A8"
    new_uasset = bytearray(orig_uasset)
    new_ubulk = bytearray(orig_ubulk)
    
    img = Image.open(img_path).convert("RGBA")
    for m in t["mips"]:
        px = img.resize((m["x"], m["y"]), Image.LANCZOS).tobytes("raw", "BGRA")
        if m["flags"] & 0x100:  # in ubulk
            ds = m["ds"]
            new_ubulk[ds:ds+len(px)] = px
        else:  # inline in uasset
            ds = m["ds"]
            new_uasset[ds:ds+len(px)] = px
            
    assert len(new_uasset) == len(orig_uasset)
    assert len(new_ubulk) == len(orig_ubulk)
    return bytes(new_uasset), bytes(new_ubulk)

def compress_chunks(data, cbs=65536):
    chunks = []
    for i in range(0, len(data), cbs):
        raw = data[i:i+cbs]
        comp = zlib.compress(raw, level=9)
        chunks.append((comp, len(comp), len(raw), 1))
    return chunks

def main():
    print("[*] Sao lưu pc7000...")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    if not (BACKUP_DIR / "pc7000_mobile_ios.utoc").exists():
        shutil.copy2(UTOC_FILE, BACKUP_DIR / "pc7000_mobile_ios.utoc")
        print("  Đã sao lưu UTOC")
    if not (BACKUP_DIR / "pc7000_mobile_ios.ucas").exists():
        shutil.copy2(UCAS_FILE, BACKUP_DIR / "pc7000_mobile_ios.ucas")
        print("  Đã sao lưu UCAS")

    # Load Toc
    t = mk.Toc(str(UTOC_FILE))
    hs = t.hs
    ec = len(t.ids)
    cbs = t.cbs
    blocks_offset_in_utoc = hs + 22 * ec

    # Read original textures
    uasset_07 = t.read(t.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_07_msk_alp_bsm.uasset"])
    ubulk_07 = t.read(t.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_07_msk_alp_bsm.ubulk"])
    
    uasset_08 = t.read(t.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_08_msk_alp_bsm.uasset"])
    ubulk_08 = t.read(t.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_08_msk_alp_bsm.ubulk"])

    uasset_0001_07 = t.read(t.files["IDSPUCL27/Content/Assets/bg/common/bill/custom_00001/T_90sysAd_face_00001_07_msk_alp_bsm.uasset"])
    ubulk_0001_07 = t.read(t.files["IDSPUCL27/Content/Assets/bg/common/bill/custom_00001/T_90sysAd_face_00001_07_msk_alp_bsm.ubulk"])

    uasset_0001_08 = t.read(t.files["IDSPUCL27/Content/Assets/bg/common/bill/custom_00001/T_90sysAd_face_00001_08_msk_alp_bsm.uasset"])
    ubulk_0001_08 = t.read(t.files["IDSPUCL27/Content/Assets/bg/common/bill/custom_00001/T_90sysAd_face_00001_08_msk_alp_bsm.ubulk"])

    print("[*] Tạo texture thay thế...")
    nu_07, nb_07 = build_replacement_texture(uasset_07, ubulk_07, IMG_SLOT07)
    nu_08, nb_08 = build_replacement_texture(uasset_08, ubulk_08, IMG_SLOT08)
    
    nu_0001_07, nb_0001_07 = build_replacement_texture(uasset_0001_07, ubulk_0001_07, IMG_SLOT07)
    nu_0001_08, nb_0001_08 = build_replacement_texture(uasset_0001_08, ubulk_0001_08, IMG_SLOT08)

    targets = [
        # (asset_name, start_block, [data_uasset, data_ubulk])
        ("T_90sysAd_face_07", 88777, nu_07, nb_07),
        ("T_90sysAd_face_08", 88783, nu_08, nb_08),
        ("T_90sysAd_face_00001_07", 88869, nu_0001_07, nb_0001_07),
        ("T_90sysAd_face_00001_08", 88875, nu_0001_08, nb_0001_08),
    ]

    utoc_bytes = bytearray(UTOC_FILE.read_bytes())
    ucas_size = UCAS_FILE.stat().st_size
    print(f"[*] UCAS ban đầu: {ucas_size:,} bytes")

    with open(UCAS_FILE, "r+b") as ucas_f:
        ucas_f.seek(0, os.SEEK_END)
        current_offset = ucas_f.tell()

        for name, start_block, nu, nb in targets:
            # Compress uasset (1 block)
            u_chunks = compress_chunks(nu, cbs)
            assert len(u_chunks) == 1
            # Compress ubulk (5 blocks)
            b_chunks = compress_chunks(nb, cbs)
            assert len(b_chunks) == 5
            all_chunks = u_chunks + b_chunks
            assert len(all_chunks) == 6

            for idx, (comp_bytes, cs, us, comp_m) in enumerate(all_chunks):
                bi = start_block + idx
                # Write to UCAS
                ucas_f.seek(current_offset)
                ucas_f.write(comp_bytes)
                
                # Update UTOC block entry (12 bytes: 5 offset, 3 cs, 3 us, 1 method)
                entry = (
                    current_offset.to_bytes(5, "little")
                    + cs.to_bytes(3, "little")
                    + us.to_bytes(3, "little")
                    + bytes([comp_m])
                )
                pos = blocks_offset_in_utoc + 12 * bi
                utoc_bytes[pos:pos+12] = entry

                current_offset += cs

    UTOC_FILE.write_bytes(utoc_bytes)
    print(f"[*] Đã cập nhật UTOC và UCAS mới (offset: {current_offset:,} bytes)")

    # Verify by reading back
    print("[*] Kiểm tra đọc lại bằng Toc...")
    t2 = mk.Toc(str(UTOC_FILE))
    read_u7 = t2.read(t2.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_07_msk_alp_bsm.uasset"])
    read_b7 = t2.read(t2.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_07_msk_alp_bsm.ubulk"])
    assert read_u7 == nu_07, "uasset 07 khong khop"
    assert read_b7 == nb_07, "ubulk 07 khong khop"

    read_u8 = t2.read(t2.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_08_msk_alp_bsm.uasset"])
    read_b8 = t2.read(t2.files["IDSPUCL27/Content/Assets/MaterialLibrary/BG_Bill/CommonTextures/T_90sysAd_face_08_msk_alp_bsm.ubulk"])
    assert read_u8 == nu_08, "uasset 08 khong khop"
    assert read_b8 == nb_08, "ubulk 08 khong khop"

    # Export preview to verify
    mip0_07 = read_b7[:262144]
    im_07 = Image.frombytes("RGBA", (256, 256), mip0_07, "raw", "BGRA")
    im_07.save(r"D:\Efootxi2027-iOS\review\bet365\verify_slot07_replaced.png")

    mip0_08 = read_b8[:262144]
    im_08 = Image.frombytes("RGBA", (256, 256), mip0_08, "raw", "BGRA")
    im_08.save(r"D:\Efootxi2027-iOS\review\bet365\verify_slot08_replaced.png")

    print("[THÀNH CÔNG] Đã thay trực tiếp bet365 và crypto.com trong pc7000!")
    print("  Slot 07: eFootball (bill_efootball_256.png)")
    print("  Slot 08: Konami (T_bill_face_konami_01_00_bsm.png)")
    print("  File xác thực đã lưu tại:")
    print(r"    D:\Efootxi2027-iOS\review\bet365\verify_slot07_replaced.png")
    print(r"    D:\Efootxi2027-iOS\review\bet365\verify_slot08_replaced.png")

if __name__ == "__main__":
    main()
