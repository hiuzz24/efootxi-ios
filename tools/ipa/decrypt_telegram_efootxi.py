"""Decrypt and verify protected eFootXI assets from a local APK.

Run with the Python environment that has androguard and cryptography installed.
The release keys are reconstructed from the APK's own ReleaseKeyMaterial class;
this script does not store them in its output.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import pathlib
import struct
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


def decrypt_apk(source: pathlib.Path, output: pathlib.Path) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    gateway_root = output / "decrypted_gateway"
    resource_root = output / "decrypted_resource_packs"
    records = []
    resource_records = []
    with zipfile.ZipFile(source) as apk:
        resource_key, gateway_key = release_keys(apk)
        index = json.loads(apk.read("assets/gateway-release/protection-index.json"))
        for item in index["files"]:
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

        manifest = json.loads(apk.read("assets/resource-bootstrap/manifest.json"))
        archive_names = set(apk.namelist())
        for item in manifest["files"]:
            member = "assets/resource-bootstrap/packs/" + item["name"]
            if member not in archive_names:
                resource_records.append({"name": item["name"], "status": "not_bundled"})
                continue
            encrypted = apk.read(member)
            if len(encrypted) != item["bytes"] or sha256(encrypted) != item["sha256"]:
                raise ValueError(f"Encrypted pack verification failed: {item['name']}")
            descriptor = item["encryption"]
            plain, label = decrypt_envelope(encrypted, resource_key, descriptor["keyId"])
            if len(plain) != descriptor["plainBytes"] or sha256(plain) != descriptor["plainSha256"]:
                raise ValueError(f"Decrypted pack verification failed: {item['name']}")
            if label != descriptor["label"] or not zipfile.is_zipfile(io.BytesIO(plain)):
                raise ValueError(f"Invalid decrypted pack: {item['name']}")
            target = safe_target(resource_root, item["name"] + ".zip")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(plain)
            resource_records.append({"name": item["name"], "status": "decrypted_and_verified", "bytes": len(plain), "sha256": descriptor["plainSha256"]})

    result = {
        "source_apk": str(source),
        "gateway_files_decrypted": len(records),
        "gateway_plain_bytes": sum(record["bytes"] for record in records),
        "gateway_files": records,
        "resource_packs": resource_records,
    }
    (output / "decryption_manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=pathlib.Path)
    parser.add_argument("output", type=pathlib.Path)
    args = parser.parse_args()
    result = decrypt_apk(args.apk, args.output)
    print(f"Decrypted {result['gateway_files_decrypted']} gateway files")
    print(f"Verified {sum(p['status'] == 'decrypted_and_verified' for p in result['resource_packs'])} bundled resource packs")
