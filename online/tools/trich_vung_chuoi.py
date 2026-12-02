"""Trich TAT CA chuoi trong cac vung offset cua PESmobile (vung chua ten truong lenh online va multiplay).
Chi doc IPA. Ket qua: review/strings-region.txt"""
import re, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
IPA = Path(r"D:\Efootxi2027-iOS\out\Efootxi-China.ipa")
RANGES = [(0x05950000, 0x05975000), (0x059e0000, 0x059fa000)]
with zipfile.ZipFile(IPA) as z:
    data = z.read("Payload/PESmobile.app/PESmobile")
out = []
for a, b in RANGES:
    for m in re.finditer(rb"[\x20-\x7e]{2,200}", data[a:b]):
        out.append("%08x %s" % (a + m.start(), m.group(0).decode("latin-1")))
p = ROOT / "review" / "strings-region.txt"
p.write_text("\n".join(out), encoding="utf-8")
print("XONG: %d chuoi -> %s" % (len(out), p))
