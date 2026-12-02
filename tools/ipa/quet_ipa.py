"""Quet out/Efootxi-China.ipa: liet ke file, doc load command cua PESmobile, trich cac dylib/ framework khong phai Python
va Info.plist ra review/ipa-scan/. Chi doc IPA, khong sua gi."""
import zipfile, struct, re, hashlib
from pathlib import Path
EF = Path(__file__).resolve().parents[1]
IPA = EF / 'out' / 'Efootxi-China.ipa'
OUT = EF / 'review' / 'ipa-scan'; OUT.mkdir(parents=True, exist_ok=True)
z = zipfile.ZipFile(IPA)
APP = 'Payload/PESmobile.app/'
with open(OUT / 'ipa_listing.txt', 'w', encoding='utf-8') as f:
    for i in z.infolist():
        if '/efootxi/gateway-release/' in i.filename or '/python/' in i.filename: continue
        f.write('%12d %06o %s\n' % (i.file_size, i.external_attr >> 16, i.filename))
def macho(b):
    if b[:4] == b'\xca\xfe\xba\xbe':  # fat: lay lat arm64
        n = struct.unpack('>I', b[4:8])[0]
        for k in range(n):
            cpu, sub, off, size, al = struct.unpack('>5I', b[8 + 20 * k: 28 + 20 * k])
            if cpu == 0x0100000c: return macho(b[off:off + size])
    if b[:4] != b'\xcf\xfa\xed\xfe': return []
    ncmds = struct.unpack('<I', b[16:20])[0]; p = 32; out = []
    for _ in range(ncmds):
        cmd, size = struct.unpack('<II', b[p:p + 8])
        if cmd in (0xc, 0x80000018, 0xd, 0x8000001f, 0x80000023):
            o = struct.unpack('<I', b[p + 8:p + 12])[0]
            out.append('%x %s' % (cmd, b[p + o:p + size].split(b'\0')[0].decode()))
        elif cmd == 0x2c: out.append('rpath')
        p += size
    return out
PAT = re.compile(rb'[\x20-\x7e]{0,40}(stun|STUN|konami|getaddrinfo|gethostbyname|sendto|recvfrom|127\.0\.0\.|fishhook|rebind|_dyld_|efootxi|Efootxi|iOSVN|8085|18086)[\x20-\x7e]{0,60}')
rep = open(OUT / 'report.txt', 'w', encoding='utf-8')
for i in z.infolist():
    n = i.filename
    if not n.startswith(APP) or n.endswith('/') or '/efootxi/' in n or '/python/' in n: continue
    rel = n[len(APP):]
    pyfw = rel.startswith('Frameworks/') and (rel.split('/')[1].startswith('_') or rel.split('/')[1] in (
        'Python.framework', 'array.framework', 'audioop.framework', 'binascii.framework', 'cmath.framework', 'fcntl.framework',
        'math.framework', 'mmap.framework', 'pyexpat.framework', 'resource.framework', 'select.framework', 'termios.framework',
        'unicodedata.framework', 'xxsubtype.framework', 'zlib.framework'))
    with z.open(i) as fh: head = fh.read(4)
    is_bin = head in (b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe')
    if not is_bin and rel not in ('Info.plist',) and not rel.endswith('.plist'): continue
    if pyfw: continue
    b = z.read(i)
    rep.write('\n===== %s  %d byte  sha256 %s\n' % (rel, len(b), hashlib.sha256(b).hexdigest()))
    if is_bin:
        for l in macho(b): rep.write('  LC ' + l + '\n')
        seen = set()
        for m in PAT.finditer(b):
            s = m.group(0).decode('latin-1').strip()
            if s not in seen and len(seen) < 400: seen.add(s); rep.write('  S ' + s + '\n')
    if rel != 'PESmobile' and len(b) < 60 << 20:
        p = OUT / 'files' / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(b)
rep.close()
print('XONG ->', OUT)
