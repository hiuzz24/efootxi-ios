"""Trich cac chuoi lien quan toi ket noi tran (NTL/P2P/TURN/session) tu libUE4.so cua APK WiFi (cung engine voi iOS,
chuoi khong ma hoa) va tu PESmobile trong IPA offline. Chi doc, khong sua gi. Ket qua: review/strings-*.txt"""
import re, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [
    (Path(r"D:\Telegram\eFootball- Friendly Match - Should Connect to Same WiFi .apk"), "lib/arm64-v8a/libUE4.so", "strings-libUE4.txt"),
    (Path(r"D:\Efootxi2027-iOS\out\Efootxi-China.ipa"), "Payload/PESmobile.app/PESmobile", "strings-PESmobile.txt"),
]
KEYS = re.compile(rb"(?i)(sycom|check_res|session_check|game_session|ntl|p2p|turn|stun|align_progress|"
                  rb"gamerelay|relay|hole_?punch|datasync|go_match|connecting_|nat_type|reflexive|host_address|"
                  rb"multiplay|sessionstrategy|fullmesh|is_check_finished|error_code|entry_user)")
STR = re.compile(rb"[\x20-\x7e]{4,200}")


def one(archive, member, name):
    if not archive.is_file():
        print("bo qua (khong co):", archive); return
    with zipfile.ZipFile(archive) as z:
        data = z.read(member)
    seen, out = set(), []
    for m in STR.finditer(data):
        s = m.group(0)
        if KEYS.search(s) and s not in seen:
            seen.add(s); out.append("%08x %s" % (m.start(), s.decode("latin-1")))
    OUT = ROOT / "review" / name
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(out), encoding="utf-8")
    print("XONG: %d chuoi -> %s" % (len(out), OUT))


for a, m, n in SOURCES:
    one(a, m, n)
