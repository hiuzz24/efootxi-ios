#!/usr/bin/env python3
"""Inspect, extract, and replace single tracks inside CRI CPK audio packs (dt500 / dt510).

Works on standard CRI CPK containers holding paired .acb / .awb banks (e.g.
dt500_mobile_all.cpk with BGM_AM.acb/.awb or dt510_eng_mobile_all.cpk with
commentary banks), and preserves the original CPK header/TOC layout.

Examples:
  python tools/music/edit_cpk_audio.py banks dt500_mobile_all.cpk
  python tools/music/edit_cpk_audio.py list dt500_mobile_all.cpk --bank BGM_AM
  python tools/music/edit_cpk_audio.py extract dt500_mobile_all.cpk out_hca --bank BGM_AM --id 0
  python tools/music/edit_cpk_audio.py replace-hca dt500_mobile_all.cpk out_dt500.cpk --bank BGM_AM --id 0 --hca my_song.hca
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

import merge_dt500 as M500  # noqa: E402
import utf_read as U  # noqa: E402

ALIGN = 512


class AudioCpk:
    """Read-only view of a CRI CPK archive supporting optional ETOC."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.fh = open(self.path, 'rb')
        head = self.fh.read(0x800)
        if head[:4] != b'CPK ':
            raise ValueError(f'{self.path} is not a CRI CPK file')
        n = struct.unpack_from('<Q', head, 8)[0]
        self.head_raw = head[16:16 + n]
        self.header = U.parse(self.head_raw)
        h = self.header['rows'][0]
        self.content = h['ContentOffset']
        self.toc_offset = h['TocOffset']
        self.fh.seek(self.toc_offset)
        tb = self.fh.read(16)
        tn = struct.unpack_from('<Q', tb, 8)[0]
        self.toc_chunk = tb
        self.toc_raw = self.fh.read(tn)
        self.toc = U.parse(self.toc_raw)
        self.etoc_offset = h.get('EtocOffset')
        self.etoc_chunk = b''
        if self.etoc_offset is not None:
            self.fh.seek(self.etoc_offset)
            eb = self.fh.read(16)
            en = struct.unpack_from('<Q', eb, 8)[0]
            self.etoc_chunk = eb + self.fh.read(en)
        self.base = min(self.toc_offset, self.content)

    def close(self):
        self.fh.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def row(self, name: str) -> dict:
        target = name.lstrip('/').lower()
        for r in self.toc['rows']:
            d = (r.get('DirName') or '').strip('/')
            full = f'{d}/{r["FileName"]}'.lower() if d else r['FileName'].lower()
            if full == target or r['FileName'].lower() == target:
                return r
        raise KeyError(f'File not found in CPK: {name}')

    def read(self, name: str, start: int = 0, size: int | None = None) -> bytes:
        r = self.row(name)
        self.fh.seek(self.base + r['FileOffset'] + start)
        return self.fh.read(r['FileSize'] - start if size is None else size)

    def banks(self) -> list[tuple[str, str]]:
        """Return [(acb_name, awb_name), ...] for every paired sound bank."""
        by_stem = {}
        for r in self.toc['rows']:
            fn = r['FileName']
            stem = Path(fn).stem.lower()
            ext = Path(fn).suffix.lower()
            if ext in ('.acb', '.awb'):
                by_stem.setdefault(stem, {})[ext] = fn
        pairs = []
        for stem in sorted(by_stem):
            entry = by_stem[stem]
            if '.acb' in entry and '.awb' in entry:
                pairs.append((entry['.acb'], entry['.awb']))
        return pairs


def _pick_bank(cpk: AudioCpk, bank: str | None) -> tuple[str, str]:
    pairs = cpk.banks()
    if not pairs:
        raise ValueError('No .acb/.awb pairs found in CPK')
    if bank is None:
        if len(pairs) == 1:
            return pairs[0]
        names = ', '.join(Path(a).stem for a, _ in pairs)
        raise ValueError(f'Multiple banks in CPK ({names}); specify --bank')
    want = bank.lower()
    if want.endswith(('.acb', '.awb')):
        want = Path(want).stem
    for acb_fn, awb_fn in pairs:
        if Path(acb_fn).stem.lower() == want:
            return acb_fn, awb_fn
    names = ', '.join(Path(a).stem for a, _ in pairs)
    raise KeyError(f'Bank {bank!r} not found. Available: {names}')


def parse_hca_info(data: bytes) -> tuple[int, int, int] | None:
    """Parse CRI HCA fmt chunk -> (channels, sample_rate, num_samples), or None."""
    if len(data) < 24:
        return None
    magic = bytes(b & 0x7F for b in data[:4])
    if magic != b'HCA\x00':
        return None
    header_size = struct.unpack_from('>H', data, 6)[0]
    pos = 8
    limit = min(len(data) - 16, max(header_size, 24))
    while pos <= limit:
        tag = bytes(b & 0x7F for b in data[pos:pos + 4])
        if tag == b'fmt\x00':
            channels = data[pos + 4]
            sample_rate = int.from_bytes(data[pos + 5:pos + 8], 'big')
            blocks, mute_head, mute_tail = struct.unpack_from('>IHH', data, pos + 8)
            samples = max(0, blocks * 1024 - mute_head - mute_tail)
            return channels, sample_rate, samples
        if tag == b'pad\x00':
            break
        pos += 4
    return None


def _cue_waveforms(T: dict, cue_row: dict) -> list[int]:
    rtype = cue_row['ReferenceType']
    ridx = cue_row['ReferenceIndex']
    if rtype == 1:
        return [ridx]
    if rtype == 2 and 'SynthTable' in T:
        ref = T['SynthTable']['rows'][ridx]['ReferenceItems']
        return [int.from_bytes(ref[i + 2:i + 4], 'big') for i in range(0, len(ref) - 3, 4) if ref[i:i + 2] == b'\x00\x01']
    if rtype == 3 and 'SequenceTable' in T:
        seq = T['SequenceTable']['rows'][ridx]
        tr_idx = seq['TrackIndex']
        out = []
        for i in range(seq['NumTracks']):
            t = int.from_bytes(tr_idx[2 * i:2 * i + 2], 'big')
            ev = T['TrackEventTable']['rows'][T['TrackTable']['rows'][t]['EventIndex']]['Command']
            if len(ev) >= 7 and ev[:5] == b'\x07\xd0\x04\x00\x02':
                sy = int.from_bytes(ev[5:7], 'big')
                ref = T['SynthTable']['rows'][sy]['ReferenceItems']
                if len(ref) == 4 and ref[:2] == b'\x00\x01':
                    out.append(int.from_bytes(ref[2:4], 'big'))
        return out
    return []


def _bank_tracks(cpk: AudioCpk, acb_fn: str, awb_fn: str):
    acb_bytes = cpk.read(acb_fn)
    top, T = M500.tables(acb_bytes)
    awb = M500.Awb(cpk, awb_fn)
    wf_rows = T['WaveformTable']['rows']
    cues = T.get('CueTable', {}).get('rows', [])
    cnames = T.get('CueNameTable', {}).get('rows', [])

    wf_cues = {}
    for cn in cnames:
        ci = cn['CueIndex']
        if ci < len(cues):
            for wf_i in _cue_waveforms(T, cues[ci]):
                wf_cues.setdefault(wf_i, []).append((ci, cn['CueName']))

    items = []
    for wf_i, row in enumerate(wf_rows):
        sid = row['StreamAwbId']
        awb_i = awb.index_of(sid) if sid in awb.ids else None
        size = (awb.offs[awb_i + 1] - (awb.offs[awb_i] + awb.align - 1) // awb.align * awb.align) if awb_i is not None else 0
        sr = row.get('SamplingRate') or 0
        ns = row.get('NumSamples') or 0
        dur = (ns / sr) if sr else 0.0
        items.append(dict(
            wf_idx=wf_i,
            awb_id=sid,
            awb_idx=awb_i,
            channels=row.get('NumChannels'),
            sample_rate=sr,
            num_samples=ns,
            duration=dur,
            size=size,
            cues=wf_cues.get(wf_i, []),
        ))
    return top, T, awb, items


def _rebuild_awb(awb: M500.Awb, replace_awb_idx: int, new_hca: bytes) -> tuple[bytes, bytes]:
    n = awb.count
    al = awb.align
    hsize = 16 + awb.isz * n + awb.osz * (n + 1)
    entries = []
    offs = []
    pos = hsize
    for i in range(n):
        data = new_hca if i == replace_awb_idx else awb.entry(i)
        entries.append(data)
        offs.append(pos)
        pos = (pos + al - 1) // al * al + len(data)
    offs.append(pos)

    header = (
        b'AFS2'
        + bytes([awb.ver, awb.osz, awb.isz, 0])
        + struct.pack('<IHH', n, al, awb.subkey)
        + b''.join(int(x).to_bytes(awb.isz, 'little') for x in awb.ids)
        + b''.join(int(o).to_bytes(awb.osz, 'little') for o in offs)
    )
    out = bytearray(header)
    for data, o in zip(entries, offs):
        aligned = (o + al - 1) // al * al
        if len(out) < aligned:
            out.extend(b'\0' * (aligned - len(out)))
        out.extend(data)
    assert len(out) == offs[-1]
    return bytes(out), header


def _rebuild_cpk(cpk: AudioCpk, out_path: Path, repl_bytes: dict[str, bytes]):
    toc = cpk.toc
    hdr = cpk.header['rows'][0]
    if any(hdr.get(k) for k in ('HtocOffset', 'ItocOffset', 'GtocOffset', 'HgtocOffset', 'EnableTocCrc', 'EnableFileCrc')):
        raise ValueError('CPK uses unsupported auxiliary TOC/CRC flags')
    order = sorted(range(len(toc['rows'])), key=lambda i: toc['rows'][i]['FileOffset'])
    orig = {i: (toc['rows'][i]['FileOffset'], toc['rows'][i]['FileSize']) for i in order}
    tmp = out_path.with_suffix(out_path.suffix + '.building')
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(tmp, 'wb') as f:
        f.write(b'\0' * cpk.content)
        for i in order:
            r = toc['rows'][i]
            while (f.tell() - cpk.content) % ALIGN:
                f.write(b'\0')
            r['FileOffset'] = f.tell() - cpk.content
            fn = r['FileName']
            if fn in repl_bytes:
                payload = repl_bytes[fn]
                f.write(payload)
                r['FileSize'] = r['ExtractSize'] = len(payload)
            else:
                o, n = orig[i]
                cpk.fh.seek(cpk.base + o)
                left = n
                while left > 0:
                    chunk = cpk.fh.read(min(left, 1 << 24))
                    if not chunk:
                        raise EOFError(f'Truncated CPK payload for {fn}')
                    f.write(chunk)
                    left -= len(chunk)
        while f.tell() % ALIGN:
            f.write(b'\0')
        toc_off = f.tell()
        toc_raw = M500.patch(cpk.toc_raw, toc, [(i, k) for i in range(len(toc['rows'])) for k in ('FileOffset', 'FileSize', 'ExtractSize')])
        f.write(cpk.toc_chunk[:8] + struct.pack('<Q', len(toc_raw)) + toc_raw)
        etoc_off = None
        if cpk.etoc_chunk:
            while f.tell() % ALIGN:
                f.write(b'\0')
            etoc_off = f.tell()
            f.write(cpk.etoc_chunk)

        hdr['ContentSize'] = toc_off - cpk.content
        hdr['TocOffset'] = toc_off
        fields = ['ContentSize', 'TocOffset', 'EnabledPackedSize', 'EnabledDataSize']
        if 'TocSize' in hdr:
            hdr['TocSize'] = 16 + len(toc_raw)
            fields.append('TocSize')
        if etoc_off is not None:
            hdr['EtocOffset'] = etoc_off
            fields.append('EtocOffset')
        hdr['EnabledPackedSize'] = sum(r['ExtractSize'] for r in toc['rows'])
        hdr['EnabledDataSize'] = sum(r['FileSize'] for r in toc['rows'])
        head_raw = M500.patch(cpk.head_raw, cpk.header, [(0, k) for k in fields])
        assert len(head_raw) == len(cpk.head_raw), 'CPK header layout changed'
        f.seek(0)
        with open(cpk.path, 'rb') as src:
            f.write(src.read(16))
            f.write(head_raw)
            rest = cpk.content - 16 - len(head_raw)
            src.seek(16 + len(head_raw))
            f.write(src.read(rest))
    os.replace(tmp, out_path)


def cmd_banks(a):
    with AudioCpk(a.cpk) as cpk:
        for acb_fn, awb_fn in cpk.banks():
            awb = M500.Awb(cpk, awb_fn)
            sz_acb = cpk.row(acb_fn)['FileSize']
            sz_awb = cpk.row(awb_fn)['FileSize']
            print(f'{Path(acb_fn).stem:16s} tracks={awb.count:4d} acb={sz_acb:8d}B awb={sz_awb:10d}B align={awb.align}')


def cmd_list(a):
    with AudioCpk(a.cpk) as cpk:
        acb_fn, awb_fn = _pick_bank(cpk, a.bank)
        _, _, _, items = _bank_tracks(cpk, acb_fn, awb_fn)
        filt = a.find.lower() if a.find else None
        shown = 0
        for it in items:
            cue_str = ', '.join(name for _, name in it['cues']) or '(no cue name)'
            if filt and filt not in cue_str.lower() and filt != str(it['awb_id']):
                continue
            print(
                f"wf={it['wf_idx']:4d} id={it['awb_id']:4d} "
                f"{it['duration']:6.2f}s {it['sample_rate']}Hz {it['channels']}ch "
                f"{it['size']:9d}B | {cue_str}"
            )
            shown += 1
        print(f'Total shown: {shown} / {len(items)} waveforms in {Path(acb_fn).stem}')


def _safe_name(s: str) -> str:
    return re.sub(r'[^A-Za-z0-9._-]+', '_', s).strip('_') or 'track'


def cmd_extract(a):
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with AudioCpk(a.cpk) as cpk:
        acb_fn, awb_fn = _pick_bank(cpk, a.bank)
        _, _, awb, items = _bank_tracks(cpk, acb_fn, awb_fn)
        written = 0
        for it in items:
            if a.id is not None and it['awb_id'] != a.id:
                continue
            if a.cue and not any(a.cue.lower() in n.lower() for _, n in it['cues']):
                continue
            if it['awb_idx'] is None:
                continue
            label = _safe_name(it['cues'][0][1]) if it['cues'] else 'track'
            dst = out_dir / f"{it['awb_id']:04d}_{label}.hca"
            dst.write_bytes(awb.entry(it['awb_idx']))
            written += 1
        print(f'Extracted {written} .hca file(s) to {out_dir}')


def _resolve_target(items: list[dict], awb_id: int | None, cue: str | None) -> dict:
    if awb_id is not None:
        matches = [it for it in items if it['awb_id'] == awb_id]
        if not matches:
            raise KeyError(f'StreamAwbId {awb_id} not found')
        return matches[0]
    low = cue.lower()
    exact = [it for it in items if any(n.lower() == low for _, n in it['cues'])]
    matches = exact or [it for it in items if any(low in n.lower() for _, n in it['cues'])]
    if not matches:
        raise KeyError(f'No cue matching {cue!r}')
    if len(matches) > 1:
        preview = ', '.join(f"id={m['awb_id']}({m['cues'][0][1]})" for m in matches[:8])
        raise ValueError(f'Multiple matches for {cue!r}: {preview}. Use --id instead.')
    return matches[0]


def cmd_replace_hca(a):
    hca_path = Path(a.hca)
    if hca_path.suffix.lower() != '.hca':
        raise ValueError(f'{hca_path.name} is not an .hca file. Convert WAV/MP3 to CRI .hca (e.g. with VGAudioCli) first.')
    new_hca = hca_path.read_bytes()
    hca_info = parse_hca_info(new_hca)

    with AudioCpk(a.cpk) as cpk:
        acb_fn, awb_fn = _pick_bank(cpk, a.bank)
        top, T, awb, items = _bank_tracks(cpk, acb_fn, awb_fn)
        target = _resolve_target(items, a.id, a.cue)
        awb_idx = target['awb_idx']
        wf_idx = target['wf_idx']
        if awb_idx is None:
            raise ValueError(f'Waveform {wf_idx} has no AWB entry')

        new_awb, afs_hdr = _rebuild_awb(awb, awb_idx, new_hca)
        wf_row = T['WaveformTable']['rows'][wf_idx]
        if hca_info:
            ch, sr, ns = hca_info
            wf_row['NumChannels'] = ch
            wf_row['SamplingRate'] = sr
            wf_row['NumSamples'] = ns
            if 'CueTable' in T:
                dur_ms = max(1, round(ns * 1000 / sr)) if sr else wf_row.get('Length', 0)
                for cue_idx, _ in target['cues']:
                    T['CueTable']['rows'][cue_idx]['Length'] = dur_ms

        h = top['rows'][0]
        h['WaveformTable'] = U.write(T['WaveformTable'])
        if 'CueTable' in T and hca_info:
            h['CueTable'] = U.write(T['CueTable'])
        if 'StreamAwbAfs2Header' in T:
            hd = T['StreamAwbAfs2Header']
            hd['rows'][0]['Header'] = afs_hdr
            h['StreamAwbAfs2Header'] = U.write(hd)
        if 'StreamAwbHash' in T and T['StreamAwbHash']['rows']:
            sh = T['StreamAwbHash']
            if len(sh['rows'][0].get('Hash') or b'') == 16:
                sh['rows'][0]['Hash'] = hashlib.md5(new_awb).digest()
                h['StreamAwbHash'] = U.write(sh)

        new_acb = U.write(top)
        out_path = Path(a.out_cpk)
        _rebuild_cpk(cpk, out_path, {acb_fn: new_acb, awb_fn: new_awb})

    info_msg = f'{hca_info[0]}ch {hca_info[1]}Hz {hca_info[2]} samples' if hca_info else 'raw HCA header kept'
    cue_str = target['cues'][0][1] if target['cues'] else f'wf={wf_idx}'
    print(f"OK: {out_path} | replaced {Path(acb_fn).stem} id={target['awb_id']} ({cue_str}) -> {len(new_hca)}B ({info_msg})")


def main():
    ap = argparse.ArgumentParser(description='Inspect and edit individual tracks in CRI dt500 / dt510 CPK archives')
    sp = ap.add_subparsers(dest='cmd', required=True)

    p = sp.add_parser('banks', help='List .acb/.awb sound banks inside CPK')
    p.add_argument('cpk')
    p.set_defaults(fn=cmd_banks)

    p = sp.add_parser('list', help='List tracks and cues in a sound bank')
    p.add_argument('cpk')
    p.add_argument('--bank', help='Bank name (e.g. BGM_AM, 00_TEAM, 10_PLAYER)')
    p.add_argument('--find', help='Filter by cue name substring or StreamAwbId')
    p.set_defaults(fn=cmd_list)

    p = sp.add_parser('extract', help='Extract .hca track(s) from a sound bank')
    p.add_argument('cpk')
    p.add_argument('out_dir')
    p.add_argument('--bank', help='Bank name')
    p.add_argument('--id', type=int, help='Only extract this StreamAwbId')
    p.add_argument('--cue', help='Only extract cues containing this text')
    p.set_defaults(fn=cmd_extract)

    p = sp.add_parser('replace-hca', help='Replace one .hca track inside CPK and update ACB metadata')
    p.add_argument('cpk')
    p.add_argument('out_cpk')
    p.add_argument('--bank', help='Bank name (optional if CPK has a single bank)')
    grp = p.add_mutually_exclusive_group(required=True)
    grp.add_argument('--id', type=int, help='Target StreamAwbId')
    grp.add_argument('--cue', help='Target cue name (or unique substring)')
    p.add_argument('--hca', required=True, help='Replacement .hca file')
    p.set_defaults(fn=cmd_replace_hca)

    args = ap.parse_args()
    args.fn(args)


if __name__ == '__main__':
    main()
