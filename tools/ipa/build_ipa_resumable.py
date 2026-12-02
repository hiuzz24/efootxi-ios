"""Rebuild out/Efootxi-China.ipa from stage/Payload + livedata-extra + china/ (base.zip, installer.json).
Writes in slices so it survives a time limit: run it repeatedly until it prints DONE
(on Windows set BUDGET=100000 to finish in one run).
Large/compressed files are STORED, small ones DEFLATED. State: out/.ipa-build-state.json"""
import os, sys, json, time, zlib, struct
from pathlib import Path
EF = Path(os.environ.get('EF', Path(__file__).resolve().parents[1]))
STAGE = EF / 'stage'
WORK = Path(os.environ.get('IPA_WORK', EF / 'out'))   # where the archive is assembled (a fast local disk if available)
OUT = WORK / 'Efootxi-China.ipa'; PART = OUT.with_suffix('.ipa.partial')
STATE = WORK / '.ipa-build-state.json'; BUDGET = float(os.environ.get('BUDGET', '140'))
APP = 'Payload/PESmobile.app/efootxi/'
MACHO = (b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca')
STORE_EXT = ('.zip', '.ucas', '.cpk', '.pak', '.png', '.jpg', '.jpeg', '.mp4', '.ufont', '.pyc', '.bin', '.car', '.gz')
def plan():
    files = {}
    for root, dirs, names in os.walk(STAGE / 'Payload'):
        dirs[:] = sorted(d for d in dirs if d != '__pycache__')
        for n in sorted(names):
            p = Path(root) / n; files[p.relative_to(STAGE).as_posix()] = str(p)
    for p in sorted((EF / 'livedata-extra').iterdir()):
        if p.is_file(): files[APP + 'livedata/' + p.name] = str(p)
    for n in ('base.zip', 'installer.json'):
        files[APP + 'china/' + n] = str(EF / 'china' / n)
    out = []
    for arc in sorted(files):
        src = files[arc]; size = os.path.getsize(src)
        method = 0 if (arc.lower().endswith(STORE_EXT) or size > 32 << 20) else 8
        with open(src, 'rb') as fh:
            magic = fh.read(4)
        exe = magic in MACHO   # executables/dylibs keep the exec bit (0755) in the IPA
        out.append(dict(arc=arc, src=src, size=size, method=method, exe=exe))
    return out
def dostime(t):
    t = time.localtime(t); return ((t.tm_hour << 11) | (t.tm_min << 5) | (t.tm_sec // 2), ((t.tm_year - 1980) << 9) | (t.tm_mon << 5) | t.tm_mday)
def main():
    t0 = time.time()
    if STATE.exists(): st = json.loads(STATE.read_text())
    else:
        st = dict(entries=plan(), i=0, pos=0, crc=0, hdr=None, written=0, done=[])
        open(PART, 'wb').close()
    E = st['entries']
    with open(PART, 'r+b') as f:
        f.seek(0, 2)
        while st['i'] < len(E):
            e = E[st['i']]; name = e['arc'].encode()
            if st['hdr'] is None:  # start a new member: local header with placeholders
                st['hdr'] = f.tell(); tm, dt = dostime(os.path.getmtime(e['src']))
                f.write(struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, 0x800, e['method'], tm, dt, 0, 0, 0, len(name), 0) + name)
                st['pos'] = 0; st['crc'] = 0; st['csize'] = 0; st['tm'] = [tm, dt]
            if e['method'] == 8:   # small file: one shot
                raw = open(e['src'], 'rb').read(); c = zlib.compressobj(6, zlib.DEFLATED, -15)
                data = c.compress(raw) + c.flush(); f.write(data)
                st['crc'] = zlib.crc32(raw); st['csize'] = len(data); st['pos'] = len(raw)
            else:
                with open(e['src'], 'rb') as s:
                    s.seek(st['pos'])
                    while st['pos'] < e['size']:
                        chunk = s.read(8 << 20)
                        f.write(chunk); st['crc'] = zlib.crc32(chunk, st['crc']); st['pos'] += len(chunk)
                        st['csize'] = st['pos']
                        if time.time() - t0 > BUDGET: break
            if st['pos'] < e['size']:
                f.flush(); break
            end = f.tell(); f.seek(st['hdr'] + 14); f.write(struct.pack('<III', st['crc'], st['csize'], e['size'])); f.seek(end)
            st['done'].append([e['arc'], e['method'], st['crc'], st['csize'], e['size'], st['hdr'], st['tm'], e.get('exe', False)])
            st['i'] += 1; st['hdr'] = None
            if time.time() - t0 > BUDGET: break
        if st['i'] == len(E):  # central directory
            cd = f.tell(); n = 0
            for arc, method, crc, csize, usize, hdr, (tm, dt), exe in st['done']:
                name = arc.encode(); attr = ((0o100755 if exe else 0o100644) << 16)
                f.write(struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 0x0314, 20, 0x800, method, tm, dt, crc, csize, usize,
                                    len(name), 0, 0, 0, 0, attr, hdr) + name); n += 1
            size = f.tell() - cd
            assert cd < 2**32 and n < 65535
            f.write(struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, n, n, size, cd, 0)); f.truncate()
    STATE.write_text(json.dumps(st))
    if st['i'] == len(E):
        os.replace(PART, OUT); STATE.unlink(); print('DONE', OUT, os.path.getsize(OUT))
    else:
        tot = sum(e['size'] for e in E); dn = sum(e['size'] for e in E[:st['i']]) + st['pos']
        print('PROGRESS %d/%d files, %.0f/%.0f MB' % (st['i'], len(E), dn / 1e6, tot / 1e6))
main()
