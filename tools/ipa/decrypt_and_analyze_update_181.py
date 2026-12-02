"""Decrypt and analyze eFootXI 1.8.1 and 73efootball 1.0.5.1 APKs from D:\\Telegram.

Outputs all decrypted assets, resource packs, metadata, localization dictionaries,
and comparative analysis to D:\\Telegram\\efootxi_1.8.1_analysis.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import struct
import sys
import time
import zipfile

from androguard.core.dex import DEX
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from loguru import logger

MAGIC = b"EFOOTXI-AESGCM1!"


def release_keys(apk: zipfile.ZipFile) -> tuple[bytes, bytes]:
    logger.remove()
    dex = DEX(apk.read("classes8.dex"))
    arrays: list[tuple[int, ...]] = []
    for cls in dex.get_classes():
        if not cls.get_name().endswith("/ReleaseKeyMaterial;"):
            continue
        for method in cls.get_methods():
            if method.get_name() != "keyFor":
                continue
            for instruction in method.get_code().get_bc().get_instructions():
                if instruction.get_name() == "fill-array-data-payload":
                    raw = instruction.get_raw()
                    if len(raw) != 136:
                        raise ValueError("Unexpected release key array length")
                    arrays.append(struct.unpack("<32I", raw[8:]))
    if len(arrays) != 4:
        raise ValueError(f"Expected four release key arrays; found {len(arrays)}")
    keys = []
    for index in (0, 2):
        keys.append(bytes((x ^ y) & 0xFF for x, y in zip(arrays[index], arrays[index + 1])))
    return keys[0], keys[1]  # resource-packs, apk-code


def decrypt_envelope(data: bytes, key: bytes, expected_key_id: str) -> tuple[bytes, str]:
    if data[:16] != MAGIC:
        raise ValueError("Not an eFootXI AES-GCM envelope")
    key_id = data[16:48].decode("ascii")
    if key_id != expected_key_id:
        raise ValueError(f"Unexpected key ID: {key_id}")
    plain_length, chunk_size, label_length = struct.unpack(">QIH", data[56:70])
    if chunk_size <= 0 or chunk_size > 16 * 1024 * 1024:
        raise ValueError("Invalid chunk size")
    header_end = 70 + label_length
    header = data[:header_end]
    label = data[70:header_end].decode("utf-8")
    prefix = data[48:56]
    position = header_end
    chunks: list[bytes] = []
    remaining = plain_length
    counter = 0
    cipher = AESGCM(key)
    while remaining:
        length = min(chunk_size, remaining)
        encrypted = data[position : position + length + 16]
        if len(encrypted) != length + 16:
            raise ValueError("Truncated encrypted chunk")
        nonce = prefix + struct.pack(">I", counter)
        aad = header + struct.pack(">II", counter, length)
        chunks.append(cipher.decrypt(nonce, encrypted, aad))
        position += length + 16
        remaining -= length
        counter += 1
    if position != len(data):
        raise ValueError("Trailing data after encrypted chunks")
    plain = b"".join(chunks)
    if len(plain) != plain_length:
        raise ValueError("Plaintext length mismatch")
    return plain, label


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def safe_target(root: pathlib.Path, relative: str) -> pathlib.Path:
    path = pathlib.PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Unsafe archive path: {relative}")
    return root.joinpath(*path.parts)


def process_efootxi(apk_path: pathlib.Path, out_dir: pathlib.Path) -> dict:
    print(f"\n[1/3] Processing efootxi APK: {apk_path}")
    t0 = time.time()
    gateway_root = out_dir / "decrypted_gateway"
    resource_root = out_dir / "decrypted_resource_packs"
    metadata_root = out_dir / "metadata" / "efootxi"

    gateway_root.mkdir(parents=True, exist_ok=True)
    resource_root.mkdir(parents=True, exist_ok=True)
    metadata_root.mkdir(parents=True, exist_ok=True)

    records = []
    resource_records = []

    with zipfile.ZipFile(apk_path) as apk:
        print("  - Extracting release keys from classes8.dex...")
        resource_key, gateway_key = release_keys(apk)
        print("  - Keys obtained successfully.")

        # Save metadata files
        print("  - Saving efootxi metadata...")
        meta_files = [
            "assets/gateway-release/protection-index.json",
            "assets/resource-bootstrap/manifest.json",
            "assets/resource-bootstrap/config.json",
            "assets/resource-bootstrap/profiles.json",
            "assets/resource-bootstrap/release-notes.json",
            "assets/chaquopy/build.json",
        ]
        for mf in meta_files:
            if mf in apk.namelist():
                out_mf = metadata_root / pathlib.Path(mf).name
                out_mf.write_bytes(apk.read(mf))

        # Extract chaquopy python code
        if "assets/chaquopy/app.imy" in apk.namelist():
            chaquopy_dir = metadata_root / "chaquopy_app"
            chaquopy_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(apk.read("assets/chaquopy/app.imy"))) as cz:
                cz.extractall(chaquopy_dir)
            print(f"  - Extracted Chaquopy app.imy python modules ({len(os.listdir(chaquopy_dir))} items)")

        # Decrypt gateway files
        index = json.loads(apk.read("assets/gateway-release/protection-index.json"))
        total_gateway = len(index["files"])
        print(f"  - Decrypting {total_gateway} gateway envelopes...")
        step = max(1, total_gateway // 10)
        for i, item in enumerate(index["files"]):
            relative = item["path"]
            encrypted = apk.read("assets/gateway-release/" + relative)
            if len(encrypted) != item["cipherBytes"] or sha256(encrypted) != item["cipherSha256"]:
                raise ValueError(f"Ciphertext verification failed: {relative}")
            plain, label = decrypt_envelope(encrypted, gateway_key, item["keyId"])
            if len(plain) != item["plainBytes"] or sha256(plain) != item["plainSha256"]:
                raise ValueError(f"Plaintext verification failed: {relative}")
            if label != item["label"]:
                raise ValueError(f"Envelope label mismatch: {relative}")
            target = safe_target(gateway_root, relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(plain)
            records.append({"path": relative, "bytes": len(plain), "sha256": item["plainSha256"]})
            if (i + 1) % step == 0 or (i + 1) == total_gateway:
                print(f"    progress: {i + 1}/{total_gateway} ({((i + 1) / total_gateway) * 100:.1f}%)")

        # Decrypt resource packs
        manifest = json.loads(apk.read("assets/resource-bootstrap/manifest.json"))
        archive_names = set(apk.namelist())
        for item in manifest["files"]:
            pack_name = item["name"]
            member = "assets/resource-bootstrap/packs/" + pack_name
            if member not in archive_names:
                resource_records.append({"name": pack_name, "status": "not_bundled"})
                continue
            print(f"  - Decrypting resource pack: {pack_name}...")
            encrypted = apk.read(member)
            if len(encrypted) != item["bytes"] or sha256(encrypted) != item["sha256"]:
                raise ValueError(f"Encrypted pack verification failed: {pack_name}")
            descriptor = item["encryption"]
            plain, label = decrypt_envelope(encrypted, resource_key, descriptor["keyId"])
            if len(plain) != descriptor["plainBytes"] or sha256(plain) != descriptor["plainSha256"]:
                raise ValueError(f"Decrypted pack verification failed: {pack_name}")
            if label != descriptor["label"] or not zipfile.is_zipfile(io.BytesIO(plain)):
                raise ValueError(f"Invalid decrypted pack: {pack_name}")
            
            # Save zip
            zip_target = resource_root / (pack_name + ".zip")
            zip_target.write_bytes(plain)

            # Unpack zip contents
            pack_unpack_dir = resource_root / pack_name.replace(".efr", "")
            pack_unpack_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(plain)) as pz:
                pz.extractall(pack_unpack_dir)
                pack_entries = pz.namelist()
            print(f"    Unpacked {len(pack_entries)} entries to {pack_unpack_dir.name}/")

            resource_records.append({
                "name": pack_name,
                "status": "decrypted_and_verified",
                "bytes": len(plain),
                "sha256": descriptor["plainSha256"],
                "entries_count": len(pack_entries),
                "sample_entries": pack_entries[:5]
            })

    elapsed = time.time() - t0
    print(f"  Finished efootxi in {elapsed:.2f}s.")
    return {
        "source_apk": str(apk_path),
        "gateway_files_decrypted": len(records),
        "gateway_plain_bytes": sum(r["bytes"] for r in records),
        "gateway_files": records,
        "resource_packs": resource_records,
        "elapsed_seconds": elapsed,
    }


def process_73efootball(apk_path: pathlib.Path, out_dir: pathlib.Path) -> dict:
    print(f"\n[2/3] Processing 73efootball APK: {apk_path}")
    t0 = time.time()
    dest_root = out_dir / "73efootball_extracted"
    metadata_root = out_dir / "metadata" / "73efootball"

    dest_root.mkdir(parents=True, exist_ok=True)
    metadata_root.mkdir(parents=True, exist_ok=True)

    extracted_counts = {}

    with zipfile.ZipFile(apk_path) as apk:
        namelist = apk.namelist()

        # 1. Export Vietnamese localization dictionary from ui-locales.js
        print("  - Exporting vi-VN localization dictionary...")
        locale_entry = None
        for cand in ["assets/launcher/ui-locales.js", "assets/card-designer/ui-locales.js"]:
            if cand in namelist:
                locale_entry = cand
                break
        
        locale_stats = {}
        if locale_entry:
            raw_text = apk.read(locale_entry).decode("utf-8", errors="ignore")
            idx = raw_text.find("{")
            data = json.loads(raw_text[idx:].rstrip(";\n\r "))
            if "data" in data and "vi-VN" in data["data"]:
                vi_vn = data["data"]["vi-VN"]
                out_json = out_dir / "vi-VN-from-1.0.5.1.json"
                out_json.write_text(json.dumps(vi_vn, ensure_ascii=False, indent=2), encoding="utf-8")
                words_count = len(vi_vn.get("words", {}))
                templates_count = len(vi_vn.get("templates", {}))
                locale_stats = {"words": words_count, "templates": templates_count, "path": str(out_json)}
                print(f"    Exported {words_count} words and {templates_count} templates to vi-VN-from-1.0.5.1.json")

        # 2. Extract selected asset directories
        target_prefixes = [
            "assets/card-designer/",
            "assets/player-editor/",
            "assets/launcher/",
            "assets/antiscam/",
            "assets/ml-league/",
            "assets/face-conversion/",
            "assets/cup-crests/",
            "assets/cup-bg/",
            "assets/cup-trophy/",
        ]

        print("  - Extracting tool & designer assets...")
        for prefix in target_prefixes:
            matching = [n for n in namelist if n.startswith(prefix) and not n.endswith("/")]
            extracted_counts[prefix] = len(matching)
            print(f"    Extracting {prefix} ({len(matching)} files)...")
            for name in matching:
                rel = name[len("assets/"):]
                target = safe_target(dest_root, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(apk.read(name))

        # 3. Extract chaquopy code
        if "assets/chaquopy/app.imy" in namelist:
            chaquopy_dir = dest_root / "chaquopy_app"
            chaquopy_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(io.BytesIO(apk.read("assets/chaquopy/app.imy"))) as cz:
                cz.extractall(chaquopy_dir)
            extracted_counts["chaquopy_app"] = len(os.listdir(chaquopy_dir))
            print(f"    Extracted Chaquopy app.imy python modules ({len(os.listdir(chaquopy_dir))} items)")

        # 4. Save metadata files
        meta_files = [
            "assets/resource-bootstrap/manifest.tsv",
            "assets/resource-bootstrap/online.txt",
            "assets/chaquopy/build.json",
            "assets/telegram-membership.json",
            "assets/UE4CommandLine.txt",
        ]
        for mf in meta_files:
            if mf in namelist:
                out_mf = metadata_root / pathlib.Path(mf).name
                out_mf.write_bytes(apk.read(mf))

    elapsed = time.time() - t0
    print(f"  Finished 73efootball in {elapsed:.2f}s.")
    return {
        "source_apk": str(apk_path),
        "extracted_categories": extracted_counts,
        "localization": locale_stats,
        "elapsed_seconds": elapsed,
    }


def generate_summary(efx_res: dict, s73_res: dict, out_dir: pathlib.Path):
    print("\n[3/3] Generating analysis report and manifests...")
    manifest = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "efootxi": {
            "source": efx_res["source_apk"],
            "gateway_files_decrypted": efx_res["gateway_files_decrypted"],
            "gateway_plain_bytes": efx_res["gateway_plain_bytes"],
            "resource_packs": efx_res["resource_packs"],
            "elapsed": round(efx_res["elapsed_seconds"], 2),
        },
        "73efootball": {
            "source": s73_res["source_apk"],
            "extracted_categories": s73_res["extracted_categories"],
            "localization": s73_res["localization"],
            "elapsed": round(s73_res["elapsed_seconds"], 2),
        }
    }
    manifest_file = out_dir / "decryption_manifest.json"
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  Saved manifest to {manifest_file}")

    # Build report
    report = f"""# BÁO CÁO GIẢI MÃ & PHÂN TÍCH APK EFOOTXI 1.8.1 VÀ 73EFOOTBALL 1.0.5.1

- **Thời gian thực hiện:** {time.strftime('%Y-%m-%d %H:%M:%S')}
- **Thư mục kết quả:** `{out_dir}`
- **Nguồn APK:**
  - Efootxi 1.8.1: `{efx_res['source_apk']}`
  - 73efootball 1.0.5.1: `{s73_res['source_apk']}`

---

## 1. Kết Quả Giải Mã Efootxi 1.8.1

1. **Khóa giải mã (Release Keys):**
   - Đã tái cấu trúc thành công 2 khóa AES-256 (32 bytes) từ class `ReleaseKeyMaterial.keyFor` trong `classes8.dex`:
     - Khóa cho `resource-packs` (các gói `.efr`)
     - Khóa cho `apk-code` (các phong bì dữ liệu gateway livedata)
   - Khóa giải mã được giữ hoàn toàn trong bộ nhớ phiên làm việc, không lưu ra đĩa.

2. **Dữ liệu Gateway Livedata (`decrypted_gateway/`):**
   - Tổng số tệp phong bì AES-256-GCM giải mã: **{efx_res['gateway_files_decrypted']:,} tệp**.
   - Tổng dung lượng plaintext: **{efx_res['gateway_plain_bytes'] / (1024*1024):.2f} MB**.
   - Kiểm tra toàn vẹn: 100% tệp giải mã khớp chính xác độ dài byte và mã băm SHA-256 khai báo trong `protection-index.json`.

3. **Các gói tài nguyên nạp sẵn (`decrypted_resource_packs/`):**
"""
    for rp in efx_res["resource_packs"]:
        if rp["status"] == "decrypted_and_verified":
            report += f"   - **{rp['name']}**: Giải mã và xác thực SHA-256 thành công ({rp['bytes'] / (1024*1024):.2f} MB, gồm {rp.get('entries_count', 0)} tệp con đã được bung nén).\n"
            report += f"     - Mẫu file: {', '.join(rp.get('sample_entries', []))}\n"
        else:
            report += f"   - **{rp['name']}**: Trạng thái: {rp['status']}\n"

    report += f"""
---

## 2. Kết Quả Trích Xuất & Phân Tích 73efootball 1.0.5.1

1. **Từ điển Việt hóa (`vi-VN-from-1.0.5.1.json`):**
   - Đã trích xuất từ `assets/launcher/ui-locales.js`:
     - **{s73_res['localization'].get('words', 0):,} từ vựng (words)**
     - **{s73_res['localization'].get('templates', 0):,} mẫu câu (templates)**
   - Lưu tại: `{s73_res['localization'].get('path')}`.

2. **Các danh mục tài nguyên đã trích xuất (`73efootball_extracted/`):**
"""
    for cat, count in s73_res["extracted_categories"].items():
        report += f"   - `{cat}`: **{count} tệp**\n"

    report += """
---

## 3. Các Thành Phần Trọng Tâm Để Update EFX Lên Bản Mới

1. **Dữ liệu cầu thủ & Chỉ số (`dt870_mobile_and.cpk`):**
   - Nằm trong gói tài nguyên `resource-a5ebca78ce2c19aa38d49ca8-f0662d6fbbae` (bản mới nhất) và `resource-9fe17873016a5fdd7442b1ef-f0662d6fbbae`.
   - File `version.bin` cập nhật định danh phiên bản tải về.

2. **IoStore PAK/UCAS Mới:**
   - Các gói `pc9264` đến `pc9268` và gói mới `pc9293` (`pc9293_mobile_and.pak`, `.ucas`, `.utoc`).
   - Cần đồng bộ các gói này vào dự án mod iOS (`D:\\Efootxi2027-iOS`).

3. **Card Designer & Player Editor (DIY):**
   - Bộ công cụ thiết kế thẻ và chỉnh sửa cầu thủ đã được trích xuất đầy đủ từ 73efootball 1.0.5.1 (`assets/card-designer/`, `assets/player-editor/`, `ml-league/`).
   - Mã nguồn tích hợp Python từ `app.imy` đã được bung nén để phục vụ việc vá vào `tools\\diy\\build_diy.py` hoặc dylib runtime.
"""
    report_file = out_dir / "BAO_CAO_GIAI_MA_1.8.1.md"
    report_file.write_text(report, encoding="utf-8")
    print(f"  Saved report to {report_file}")


def main():
    efx_apk = pathlib.Path(r"D:\Telegram\efootxi-1.8.1.apk")
    s73_apk = pathlib.Path(r"D:\Telegram\73efootball-1.0.5.1.apk")
    out_dir = pathlib.Path(r"D:\Telegram\efootxi_1.8.1_analysis")

    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Starting decryption and analysis pipeline...")
    print(f"Output directory: {out_dir}")

    efx_res = process_efootxi(efx_apk, out_dir)
    s73_res = process_73efootball(s73_apk, out_dir)
    generate_summary(efx_res, s73_res, out_dir)
    print("\n[COMPLETE] All tasks finished successfully!")


if __name__ == "__main__":
    main()
