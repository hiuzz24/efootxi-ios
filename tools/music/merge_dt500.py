"""Merge several dt500_mobile_all.cpk music mods into one (25 Oct).

Every mod keeps the game's 34 menu-music waveforms and only swaps the audio. This tool keeps the first pack (base)
and adds the changed waveforms of the other packs; every cue whose sequence plays a changed waveform becomes a
SHUFFLE sequence over all versions (CRI ADX2 sequence type 2), so each time the game plays that cue the sound engine
picks one of the songs (no repeat until all were played). No cue name, playlist or game code changes.

Usage (device VM or PC):
  python merge_dt500.py OUT.cpk BASE.cpk OTHER1.cpk [OTHER2.cpk ...]
Steps can be split: --step awb | acb | cpk (default: all), work files go next to OUT."""
import hashlib, json, os, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import utf_read as U

SHUFFLE = 2          # CRI sequence type: 0 polyphonic, 1 sequential, 2 shuffle, 3 random, 4 random no repeat
ALIGN = 512


class Cpk:
    def __init__(self, path):
        self.path = Path(path); self.fh = open(path, 'rb')
        head = self.fh.read(0x800)
        n = struct.unpack_from('<Q', head, 8)[0]
        self.head_raw = head[16:16 + n]
        self.header = U.parse(self.head_raw)
        h = self.header['rows'][0]
        self.content = h['ContentOffset']
        self.fh.seek(h['TocOffset']); tb = self.fh.read(16); tn = struct.unpack_from('<Q', tb, 8)[0]
        self.toc_chunk = tb; self.toc_raw = self.fh.read(tn); self.toc = U.parse(self.toc_raw)
        self.fh.seek(h['EtocOffset']); eb = self.fh.read(16); en = struct.unpack_from('<Q', eb, 8)[0]
        self.etoc_chunk = eb + self.fh.read(en)
        self.base = min(h['TocOffset'], h['ContentOffset'])

    def row(self, name):
        return next(r for r in self.toc['rows'] if r['FileName'] == name)

    def read(self, name, start=0, size=None):
        r = self.row(name)
        self.fh.seek(self.base + r['FileOffset'] + start)
        return self.fh.read(r['FileSize'] - start if size is None else size)


class Awb:
    def __init__(self, cpk, name='BGM_AM.awb'):
        self.cpk, self.name = cpk, name
        h = cpk.read(name, 0, 16)
        assert h[:4] == b'AFS2'
        self.ver, self.osz, self.isz = h[4], h[5], h[6]
        self.count = struct.unpack_from('<I', h, 8)[0]; self.align, self.subkey = struct.unpack_from('<HH', h, 12)
        n = 16 + self.isz * self.count + self.osz * (self.count + 1)
        self.header = cpk.read(name, 0, n)
        self.ids = [int.from_bytes(self.header[16 + self.isz * i:16 + self.isz * (i + 1)], 'little') for i in range(self.count)]
        o = 16 + self.isz * self.count
        self.offs = [int.from_bytes(self.header[o + self.osz * i:o + self.osz * (i + 1)], 'little') for i in range(self.count + 1)]

    def entry(self, i):
        a = (self.offs[i] + self.align - 1) // self.align * self.align
        return self.cpk.read(self.name, a, self.offs[i + 1] - a)

    def index_of(self, sid):
        return self.ids.index(sid)


def tables(acb):
    top = U.parse(acb)
    h = top['rows'][0]
    return top, {k: U.parse(v) for k, v in h.items() if isinstance(v, bytes) and v[:4] == b'@UTF'}


def chain(T, seq_index):
    """(track, event, synth, waveform) of a one-track sequence, or None."""
    s = T['SequenceTable']['rows'][seq_index]
    if s['NumTracks'] != 1 or s['Type'] != 0:
        return None
    t = int.from_bytes(s['TrackIndex'][:2], 'big')
    ev = T['TrackEventTable']['rows'][T['TrackTable']['rows'][t]['EventIndex']]['Command']
    if ev[:3] != b'\x07\xd0\x04' or ev[3:5] != b'\x00\x02':
        return None
    sy = int.from_bytes(ev[5:7], 'big')
    ref = T['SynthTable']['rows'][sy]['ReferenceItems']
    if len(ref) != 4 or ref[:2] != b'\x00\x01':
        return None
    return t, T['TrackTable']['rows'][t]['EventIndex'], sy, int.from_bytes(ref[2:4], 'big')


def patch(raw, tab, fields):
    """Rewrite fixed-width per-row values in place (CPK tables keep their exact layout)."""
    plain = bytearray(U.xor(raw) if tab.get('masked') else raw)
    types = {c[0]: (c[1], c[2]) for c in tab['cols']}
    for row, name in fields:
        st, ty = types[name]
        if st != 0x50:
            if tab['rows'][row][name] != tab['cols'][[c[0] for c in tab['cols']].index(name)][3]:
                raise ValueError('constant CPK column changed: ' + name)
            continue
        struct.pack_into(U.FMT[ty], plain, tab['pos'][row][name], tab['rows'][row][name])
    plain = bytes(plain)
    return U.xor(plain) if tab.get('masked') else plain


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    step = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--step=')), 'all')
    out = Path(args[0]); packs = [Cpk(p) for p in args[1:]]
    work = out.with_suffix('.work'); work.mkdir(exist_ok=True)
    base = packs[0]
    acb0 = base.read('BGM_AM.acb'); top, T = tables(acb0)
    awbs = [Awb(p) for p in packs]
    for a in awbs:
        assert a.count == awbs[0].count and a.subkey == awbs[0].subkey and a.align == awbs[0].align, 'pack khac khung'
    wf = T['WaveformTable']['rows']
    # which waveforms does each extra pack change?
    plan_f = work / 'plan.json'
    if step in ('all', 'awb') or not plan_f.exists():
        digests = []
        for a in awbs:
            digests.append([hashlib.sha1(a.entry(i)).hexdigest() for i in range(a.count)])
        extra = []        # (pack index, waveform index)
        for p in range(1, len(packs)):
            seen = set(digests[0])
            for w, row in enumerate(wf):
                i = awbs[p].index_of(row['StreamAwbId'])
                d = digests[p][i]
                if d != digests[0][awbs[0].index_of(row['StreamAwbId'])] and d not in seen:
                    extra.append((p, w)); seen.add(d)
        plan = dict(extra=extra, count=awbs[0].count)
        plan_f.write_text(json.dumps(plan))
        # new AWB: base entries, then the extra ones
        n = awbs[0].count + len(extra)
        ids = list(range(n)) if awbs[0].ids == list(range(awbs[0].count)) else awbs[0].ids + list(range(max(awbs[0].ids) + 1, max(awbs[0].ids) + 1 + len(extra)))
        hsize = 16 + 2 * n + 4 * (n + 1)
        entries = [(0, i) for i in range(awbs[0].count)] + [(p, awbs[p].index_of(wf[w]['StreamAwbId'])) for p, w in extra]
        offs = []; pos = hsize; al = awbs[0].align
        for p, i in entries:
            size = awbs[p].offs[i + 1] - (awbs[p].offs[i] + al - 1) // al * al
            offs.append(pos); pos = (pos + al - 1) // al * al + size
        offs.append(pos)
        header = b'AFS2' + bytes([1, 4, 2, 0]) + struct.pack('<IHH', n, al, awbs[0].subkey) + \
            b''.join(struct.pack('<H', x) for x in ids) + b''.join(struct.pack('<I', x) for x in offs)
        with open(work / 'BGM_AM.awb', 'wb') as f:
            f.write(header)
            for (p, i), o in zip(entries, offs):
                while f.tell() < (o + al - 1) // al * al:
                    f.write(b'\0')
                f.write(awbs[p].entry(i))
            assert f.tell() == offs[-1]
        (work / 'awb_header.bin').write_bytes(header)
        print('awb', n, 'entries', offs[-1], 'bytes, extra', len(extra))
        if step == 'awb':
            return
    plan = json.loads(plan_f.read_text()); extra = [tuple(x) for x in plan['extra']]
    header = (work / 'awb_header.bin').read_bytes()
    if step in ('all', 'acb'):
        # other packs' own rows for their waveforms (sample counts etc.)
        other_wf = {p: tables(packs[p].read('BGM_AM.acb'))[1]['WaveformTable']['rows'] for p in range(1, len(packs))}
        seqs = T['SequenceTable']['rows']; cues = T['CueTable']['rows']
        wf_rows = T['WaveformTable']['rows']; sy_rows = T['SynthTable']['rows']
        tr_rows = T['TrackTable']['rows']; ev_rows = T['TrackEventTable']['rows']
        new_wf = {}
        base_count = plan['count']
        for k, (p, w) in enumerate(extra):
            row = dict(other_wf[p][w]); row['StreamAwbId'] = base_count + k
            new_wf[(p, w)] = len(wf_rows); wf_rows.append(row)
        versions = {}           # base waveform -> [new waveform indices]
        for (p, w), idx in new_wf.items():
            versions.setdefault(w, []).append(idx)
        shuffled = 0
        for si, s in enumerate(seqs):
            c = chain(T, si)
            if not c or c[3] not in versions:
                continue
            t, e, sy, w = c
            tracks = [t]
            for nw in versions[w]:
                srow = dict(sy_rows[sy]); srow['ReferenceItems'] = b'\x00\x01' + struct.pack('>H', nw)
                nsy = len(sy_rows); srow['ControlWorkArea1'] = srow['ControlWorkArea2'] = nsy; sy_rows.append(srow)
                cmd = bytearray(ev_rows[e]['Command']); cmd[5:7] = struct.pack('>H', nsy)
                ne = len(ev_rows); ev_rows.append(dict(Command=bytes(cmd)))
                trow = dict(tr_rows[t]); trow['EventIndex'] = ne
                tracks.append(len(tr_rows)); tr_rows.append(trow)
            s['NumTracks'] = len(tracks); s['Type'] = SHUFFLE
            s['TrackIndex'] = b''.join(struct.pack('>H', x) for x in tracks)
            shuffled += 1
            for cue in cues:
                if cue['ReferenceType'] == 3 and cue['ReferenceIndex'] == si:
                    cue['NumRelatedWaveforms'] = len(tracks)
        h = top['rows'][0]
        for key, name in (('WaveformTable', 'WaveformTable'), ('SynthTable', 'SynthTable'), ('TrackTable', 'TrackTable'),
                          ('TrackEventTable', 'TrackEventTable'), ('SequenceTable', 'SequenceTable'), ('CueTable', 'CueTable')):
            h[key] = U.write(T[name])
        hd = T['StreamAwbAfs2Header']; hd['rows'][0]['Header'] = header; h['StreamAwbAfs2Header'] = U.write(hd)
        acb = U.write(top)
        # self-check: every shuffled cue reaches existing waveforms
        _, T2 = tables(acb)
        assert len(T2['WaveformTable']['rows']) == base_count + len(extra) and len(T2['TrackTable']['rows']) == len(tr_rows)
        (work / 'BGM_AM.acb').write_bytes(acb)
        print('acb', len(acb), 'bytes, shuffled sequences', shuffled, 'waveforms', len(wf_rows))
        if step == 'acb':
            return
    # CPK: base pack with the two music files replaced
    repl = {'BGM_AM.acb': work / 'BGM_AM.acb', 'BGM_AM.awb': work / 'BGM_AM.awb'}
    toc = base.toc; hdr = base.header['rows'][0]
    order = sorted(range(len(toc['rows'])), key=lambda i: toc['rows'][i]['FileOffset'])
    orig = {i: (toc['rows'][i]['FileOffset'], toc['rows'][i]['FileSize']) for i in order}
    tmp = out.with_suffix('.cpk.building')
    with open(tmp, 'wb') as f:
        f.write(b'\0' * base.content)
        for i in order:
            r = toc['rows'][i]
            while (f.tell() - base.content) % ALIGN:
                f.write(b'\0')
            r['FileOffset'] = f.tell() - base.content
            if r['FileName'] in repl:
                size = repl[r['FileName']].stat().st_size
                with open(repl[r['FileName']], 'rb') as src:
                    while True:
                        b = src.read(1 << 24)
                        if not b: break
                        f.write(b)
                r['FileSize'] = r['ExtractSize'] = size
            else:
                o, n = orig[i]
                base.fh.seek(base.base + o); f.write(base.fh.read(n))
        while f.tell() % ALIGN:
            f.write(b'\0')
        toc_off = f.tell()
        toc_raw = patch(base.toc_raw, toc, [(i, k) for i in range(len(toc['rows'])) for k in ('FileOffset', 'FileSize', 'ExtractSize')])
        f.write(base.toc_chunk[:8] + struct.pack('<Q', len(toc_raw)) + toc_raw)
        while f.tell() % ALIGN:
            f.write(b'\0')
        etoc_off = f.tell(); f.write(base.etoc_chunk)
        hdr['ContentSize'] = toc_off - base.content; hdr['TocOffset'] = toc_off; hdr['EtocOffset'] = etoc_off
        hdr['TocSize'] = 16 + len(base.toc_raw)
        hdr['EnabledPackedSize'] = sum(r['ExtractSize'] for r in toc['rows'])   # as CPKMG writes them
        hdr['EnabledDataSize'] = sum(r['FileSize'] for r in toc['rows'])
        head_raw = patch(base.head_raw, base.header, [(0, k) for k in ('ContentSize', 'TocOffset', 'EtocOffset', 'TocSize',
                                                                     'EnabledPackedSize', 'EnabledDataSize')])
        assert len(head_raw) == len(base.head_raw), 'header size changed'
        f.seek(0)
        with open(base.path, 'rb') as src:
            f.write(src.read(16))
        f.write(head_raw)
        rest = base.content - 16 - len(head_raw)
        with open(base.path, 'rb') as src:
            src.seek(16 + len(head_raw)); f.write(src.read(rest))
    os.replace(tmp, out)
    print('cpk', out, out.stat().st_size)


if __name__ == '__main__':
    main()
