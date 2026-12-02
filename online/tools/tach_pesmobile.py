"""Chep rieng file chay PESmobile (khoang 200 MB) tu IPA offline ra review/PESmobile de Claude phan tich luong ket noi tran.
Chi doc IPA, khong sua gi. File nay KHONG gui cho ai, phan tich xong co the xoa."""
import zipfile, hashlib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
IPA = Path(r"D:\Efootxi2027-iOS\out\Efootxi-China.ipa")
out = ROOT / "review" / "PESmobile"
with zipfile.ZipFile(IPA) as z, z.open("Payload/PESmobile.app/PESmobile") as src, out.open("wb") as dst:
    h = hashlib.sha256()
    while True:
        b = src.read(8 << 20)
        if not b:
            break
        h.update(b); dst.write(b)
print("XONG:", out, out.stat().st_size, "byte, sha256", h.hexdigest())
