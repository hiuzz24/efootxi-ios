"""Mix two dt510 commentary packs (25 Oct): one file whose lines come from both voices ("xen ke").

Commentary banks are flat: every cue (one line, named by its situation code, e.g. EN_A1_01_0071) plays one waveform,
and the game looks cues up by NAME (the CueName table is sorted for a binary search; cue ids differ between packs).
For every bank the tool takes the union of the cue names:
  * a line both packs have: one of the two, chosen at random (fixed per line), MAIN_SHARE of them from the main pack;
  * a line only one pack has: that one (so the mix also covers more player and team names);
  * name banks (00_TEAM, 10_PLAYER): the main pack's recording when it has one, the other pack only fills gaps,
    so a sentence and the name in it usually keep the same voice.
Usage: python merge_dt510.py OUT.cpk MAIN.cpk OTHER.cpk [--step=BANK|cpk] [--share=0.5]"""
import hashlib, json, os, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import utf_read as U
from merge_dt500 import Cpk, Awb, tables, patch, ALIGN

NAME_BANKS = ('00_TEAM', '10_PLAYER')


def bank_names(cpk):
    return sorted(r['FileName'][:-4] for r in cpk.toc['rows'] if r['FileName'].endswith('.acb'))


def mix_bank(bank, main, other, work, share):
    src = []
    for p in (main, other):
        if any(r['FileName'] == bank + '.acb' for r in p.toc['rows']):
            top, T = tables(p.read(bank + '.acb')); awb = Awb(p, bank + '.awb')
            cues = T['CueTable']['rows']; wf = T['WaveformTable']['rows']
            by_name = {r['CueName']: r['CueIndex'] for r in T['CueNameTable']['rows']}
            for c in cues:
                assert c['ReferenceType'] == 1, bank + ': cue khong tro thang toi waveform'
            src.append(dict(top=top, T=T, awb=awb, cues=cues, wf=wf, names=by_name))
        else:
            src.append(None)
    base = src[0] or src[1]
    names = sorted(set(src[0]['names'] if src[0] else ()) | set(src[1]['names'] if src[1] else ()))
    pick = []
    stats = [0, 0]
    for n in names:
        have = [s is not None and n in s['names'] for s in src]
        if all(have):
            if bank in NAME_BANKS:
                k = 0
            else:
                u = int(hashlib.sha1(('mix|' + bank + '|' + n).encode()).hexdigest()[:8], 16) / 2 ** 32
                k = 0 if u < share else 1
        else:
            k = 0 if have[0] else 1
        stats[k] += 1
        pick.append((n, k))
    T = base['T']; top = base['top']
    cue_rows, wf_rows, name_rows, entries = [], [], [], []
    for i, (n, k) in enumerate(pick):
        s = src[k]; ci = s['names'][n]; c = dict(s['cues'][ci]); w = dict(s['wf'][c['ReferenceIndex']])
        entries.append((k, s['awb'].index_of(w['StreamAwbId'])))
        c['CueId'] = i; c['ReferenceIndex'] = i; w['StreamAwbId'] = i
        cue_rows.append(c); wf_rows.append(w); name_rows.append(dict(CueName=n, CueIndex=i))
    T['CueTable']['rows'] = cue_rows; T['WaveformTable']['rows'] = wf_rows; T['CueNameTable']['rows'] = name_rows
    # AWB
    al = base['awb'].align; n = len(entries)
    hsize = 16 + 2 * n + 4 * (n + 1)
    offs, pos = [], hsize
    for k, i in entries:
        a = src[k]['awb']; size = a.offs[i + 1] - (a.offs[i] + a.align - 1) // a.align * a.align
        offs.append(pos); pos = (pos + al - 1) // al * al + size
    offs.append(pos)
    header = b'AFS2' + bytes([1, 4, 2, 0]) + struct.pack('<IHH', n, al, base['awb'].subkey) + \
        b''.join(struct.pack('<H', x & 0xffff) for x in range(n)) + b''.join(struct.pack('<I', x) for x in offs)
    assert n < 65536
    with open(work / (bank + '.awb'), 'wb') as f:
        f.write(header)
        for (k, i), o in zip(entries, offs):
            pad = (o + al - 1) // al * al - f.tell()
            if pad: f.write(b'\0' * pad)
            f.write(src[k]['awb'].entry(i))
        assert f.tell() == offs[-1]
    h = top['rows'][0]
    for key in ('CueTable', 'WaveformTable', 'CueNameTable'):
        h[key] = U.write(T[key])
    hd = T['StreamAwbAfs2Header']; hd['rows'][0]['Header'] = header; h['StreamAwbAfs2Header'] = U.write(hd)
    (work / (bank + '.acb')).write_bytes(U.write(top))
    print(bank, 'lines', n, 'main', stats[0], 'other', stats[1], 'awb', offs[-1])


def build_cpk(out, main, work):
    toc = main.toc; hdr = main.header['rows'][0]
    order = sorted(range(len(toc['rows'])), key=lambda i: toc['rows'][i]['FileOffset'])
    orig = {i: (toc['rows'][i]['FileOffset'], toc['rows'][i]['FileSize']) for i in order}
    tmp = Path(str(out) + '.building')
    with open(tmp, 'wb') as f:
        f.write(b'\0' * main.content)
        for i in order:
            r = toc['rows'][i]
            pad = (ALIGN - (f.tell() - main.content) % ALIGN) % ALIGN
            if pad: f.write(b'\0' * pad)
            r['FileOffset'] = f.tell() - main.content
            w = work / r['FileName']
            if w.exists():
                with open(w, 'rb') as s:
                    while True:
                        b = s.read(1 << 24)
                        if not b: break
                        f.write(b)
                r['FileSize'] = r['ExtractSize'] = w.stat().st_size
            else:
                o, n = orig[i]; main.fh.seek(main.base + o); f.write(main.fh.read(n))
        pad = (ALIGN - f.tell() % ALIGN) % ALIGN
        if pad: f.write(b'\0' * pad)
        toc_off = f.tell()
        toc_raw = patch(main.toc_raw, toc, [(i, k) for i in range(len(toc['rows'])) for k in ('FileOffset', 'FileSize', 'ExtractSize')])
        f.write(main.toc_chunk[:8] + struct.pack('<Q', len(toc_raw)) + toc_raw)
        pad = (ALIGN - f.tell() % ALIGN) % ALIGN
        if pad: f.write(b'\0' * pad)
        etoc_off = f.tell(); f.write(main.etoc_chunk)
        hdr['ContentSize'] = toc_off - main.content; hdr['TocOffset'] = toc_off; hdr['EtocOffset'] = etoc_off
        hdr['EnabledPackedSize'] = sum(r['ExtractSize'] for r in toc['rows'])
        hdr['EnabledDataSize'] = sum(r['FileSize'] for r in toc['rows'])
        head_raw = patch(main.head_raw, main.header, [(0, k) for k in ('ContentSize', 'TocOffset', 'EtocOffset',
                                                                       'EnabledPackedSize', 'EnabledDataSize')])
        f.seek(16); f.write(head_raw)
        with open(main.path, 'rb') as s:
            s.seek(16 + len(head_raw)); f.write(s.read(main.content - 16 - len(head_raw)))
        f.seek(0)
        with open(main.path, 'rb') as s:
            f.write(s.read(16))
    os.replace(tmp, out)
    print('cpk', out, out.stat().st_size)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    opt = dict(a[2:].split('=', 1) for a in sys.argv[1:] if a.startswith('--') and '=' in a)
    out = Path(args[0]); mainp, otherp = Cpk(args[1]), Cpk(args[2])
    work = Path(str(out) + '.work'); work.mkdir(exist_ok=True)
    share = float(opt.get('share', 0.5))
    step = opt.get('step', 'all')
    banks = bank_names(mainp)
    for b in bank_names(otherp):
        assert b in banks, 'goi phu co bank la: ' + b
    for b in banks:
        if step in ('all', b):
            mix_bank(b, mainp, otherp, work, share)
    if step in ('all', 'cpk'):
        build_cpk(out, mainp, work)


if __name__ == '__main__':
    main()
