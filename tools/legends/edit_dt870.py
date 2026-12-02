#!/usr/bin/env python3
"""Standalone inspector and editor for iOS dt870_mobile_ios.cpk databases.

Unpacks WESYS-compressed .bin tables, inspects/edits player ratings, stats, age,
position, playstyle, boosters, skills, and subtitle labels in Player.bin /
PlayerVariationDetail.bin, repacks preserving the encrypted iOS CPK header/TOC,
and optionally creates an Efootxi-Import folder with import.json.

Examples:
  python tools/legends/edit_dt870.py list dt870_mobile_ios.cpk
  python tools/legends/edit_dt870.py unpack dt870_mobile_ios.cpk dt870_unpacked
  python tools/legends/edit_dt870.py pack dt870_mobile_ios.cpk dt870_unpacked new_dt870.cpk --import-dir Efootxi-Import
  python tools/legends/edit_dt870.py find-player dt870_mobile_ios.cpk Messi
  python tools/legends/edit_dt870.py get-player dt870_mobile_ios.cpk 105568417094999
  python tools/legends/edit_dt870.py set-player dt870_mobile_ios.cpk new_dt870.cpk 105568417094999 --stat finishing=95 --age 25 --import-dir Efootxi-Import
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import struct
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
MK_DIR = REPO / 'tools' / 'import181' / 'mk'
GW_TOOLS = REPO / 'efootxi' / 'gateway-release' / 'work' / 'tools'
sys.path[:0] = [str(MK_DIR), str(GW_TOOLS)]

import cpk_like_base  # noqa: E402
from cpk_toc import utf_table  # noqa: E402
from dt870_merge import _same_container  # noqa: E402
from dt870_ziru import wes  # noqa: E402
from merge_cpk import read_cpk  # noqa: E402
from wes import unpack_wesys  # noqa: E402
import native_overall  # noqa: E402
import player_skills  # noqa: E402

POSITIONS = ('GK', 'CB', 'LB', 'RB', 'DMF', 'CMF', 'LMF', 'RMF', 'AMF', 'LWF', 'RWF', 'SS', 'CF')
STATS = {
    'offensive awareness': 14, 'ball control': 18, 'dribbling': 17, 'tight possession': 19,
    'low pass': 21, 'lofted pass': 22, 'finishing': 20, 'heading': 23,
    'place kicking': 27, 'curl': 28, 'speed': 34, 'acceleration': 38,
    'kicking power': 37, 'jump': 39, 'physical contact': 35, 'balance': 36, 'stamina': 40,
    'defensive awareness': 15, 'ball winning': 24, 'aggression': 25, 'defensive engagement': 26,
    'gk awareness': 16, 'gk catching': 29, 'gk parrying': 30, 'gk reflexes': 31, 'gk reach': 32,
}
OUTFIELD_STATS = [i for i in STATS.values() if i not in (16, 29, 30, 31, 32)]
STYLES = {
    'none': 0, 'goal poacher': 1, 'dummy runner': 2, 'fox in the box': 3, 'prolific winger': 4,
    'classic no. 10': 5, 'classic no 10': 5, 'hole player': 6, 'box-to-box': 7, 'anchor man': 8,
    'the destroyer': 9, 'destroyer': 9, 'extra frontman': 10, 'offensive full-back': 11,
    'defensive full-back': 12, 'target man': 13, 'creative playmaker': 14, 'build up': 15,
    'offensive goalkeeper': 16, 'defensive goalkeeper': 17, 'roaming flank': 18,
    'cross specialist': 19, 'orchestrator': 20, 'full-back finisher': 21, 'deep-lying forward': 22,
}
STYLE_BY_ID = {v: k for k, v in STYLES.items() if k not in ('classic no 10', 'destroyer')}
STRIDES = {
    'Player.bin': (400, 8),
    'PlayerAppearance.bin': (64, 0),
    'PlayerVariationDetail.bin': (168, 0),
    'PlayerVariationPrSkill.bin': (16, 0),
    'BootsList.bin': (16, 0),
    'GloveList.bin': (16, 0),
    'Coach.bin': (176, 0),
    'Team.bin': (652, 0),
}
SKILL_ID = {n.replace('_', ' ').lower(): i for i, n in enumerate(player_skills.SKILL_NAMES)}

_CODEC_RAW = json.loads((HERE / 'player_codec.json').read_text(encoding='utf-8'))
DEC = {int(k): v for k, v in _CODEC_RAW['decoder'].items()}


def _load_names() -> dict[str, str]:
    p = REPO / 'efootxi' / 'player_names_latin.json.gz'
    if not p.is_file():
        return {}
    return json.loads(gzip.decompress(p.read_bytes()).decode('utf-8'))


def is_wesys(blob: bytes) -> bool:
    return len(blob) >= 16 and blob[3:8] == b'WESYS'


def decode_row(row: bytes) -> list[int]:
    v = int.from_bytes(row, 'little')
    out = []
    for i in range(147):
        d = DEC[i]
        out.append(d[1] if d[0] == 'c' else ((v >> d[0]) & ((1 << d[1]) - 1)) + d[2])
    return out


def set_param(row: bytes, idx: int, value: int) -> bytes:
    d = DEC[idx]
    if d[0] == 'c':
        raise ValueError(f'Parameter {idx} is constant in Player.bin layout')
    o, w, c = d
    raw_val = value - c
    if not (0 <= raw_val < (1 << w)):
        raise ValueError(f'Param {idx} value {value} out of range [{c}, {c + (1 << w) - 1}]')
    v = int.from_bytes(row, 'little')
    v = (v & ~(((1 << w) - 1) << o)) | (raw_val << o)
    return v.to_bytes(len(row), 'little')


def get_age(row: bytes) -> int:
    v = int.from_bytes(row, 'little')
    return ((v >> 536) & 63) + 10


def set_age(row: bytes, age: int) -> bytes:
    enc = age - 10
    if not (0 <= enc <= 63):
        raise ValueError(f'Age {age} out of range [10, 73]')
    v = int.from_bytes(row, 'little')
    v = (v & ~(63 << 536)) | (enc << 536)
    return v.to_bytes(len(row), 'little')


def _find_table(files: dict, filename: str):
    for (d, fn), (row, payload) in files.items():
        if fn == filename:
            raw = unpack_wesys(payload) if is_wesys(payload) else payload
            return (d, fn), raw, is_wesys(payload)
    raise KeyError(f'{filename} not found in CPK')


def _pvd_label(row: bytes) -> str:
    return row[12:168].split(b'\0', 1)[0].decode('utf-8', 'replace')


def _parse_id(text: str) -> int:
    s = text.strip()
    return int(s, 16) if s.lower().startswith('0x') else int(s)


def _write_import_dir(import_dir: Path, cpk_path: Path, import_id: str | None = None):
    import_dir.mkdir(parents=True, exist_ok=True)
    target = import_dir / 'dt870_mobile_ios.cpk'
    data = cpk_path.read_bytes()
    if cpk_path.resolve() != target.resolve():
        target.write_bytes(data)
    manifest = {
        'schema': 1,
        'id': import_id or time.strftime('edit-dt870-%Y%m%d-%H%M%S'),
        'files': [{
            'name': 'dt870_mobile_ios.cpk',
            'size': len(data),
            'sha256': hashlib.sha256(data).hexdigest(),
        }],
    }
    (import_dir / 'import.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'Import package ready: {import_dir} (sha256={manifest["files"][0]["sha256"][:16]}...)')


def _verify_and_write(base_bytes: bytes, replace: dict, out_path: Path, import_dir: str | None):
    fixed = cpk_like_base.rebuild(base_bytes, replace)
    _same_container(base_bytes, fixed)
    _, _, _, verified = read_cpk(fixed)
    for key, new_payload in replace.items():
        got = verified[key][1]
        if is_wesys(new_payload):
            assert unpack_wesys(got) == unpack_wesys(new_payload), key
        else:
            assert got == new_payload, key
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_suffix(out_path.suffix + '.building')
    tmp.write_bytes(fixed)
    os.replace(tmp, out_path)
    print(f'OK: {out_path} ({len(fixed):,} bytes, sha256={hashlib.sha256(fixed).hexdigest()[:16]}...)')
    if import_dir:
        _write_import_dir(Path(import_dir), out_path)


def cmd_list(a):
    _, _, _, files = read_cpk(Path(a.cpk).read_bytes())
    filt = a.find.lower() if a.find else None
    for (d, fn), (_, payload) in sorted(files.items()):
        full = f'{d}/{fn}'.lstrip('/')
        if filt and filt not in full.lower():
            continue
        wes_flag = is_wesys(payload)
        unpacked_len = len(unpack_wesys(payload)) if wes_flag else len(payload)
        stride_info = ''
        if fn in STRIDES:
            stride = STRIDES[fn][0]
            if stride and unpacked_len % stride == 0:
                stride_info = f' rows={unpacked_len // stride} (x{stride}B)'
        kind = 'WESYS' if wes_flag else 'RAW  '
        print(f'{kind} {len(payload):8d}B -> {unpacked_len:9d}B{stride_info:22s} | {full}')


def cmd_unpack(a):
    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    _, _, _, files = read_cpk(Path(a.cpk).read_bytes())
    manifest = {}
    for (d, fn), (_, payload) in sorted(files.items()):
        rel = Path(d) / fn if d else Path(fn)
        dst = out_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        wes_flag = is_wesys(payload)
        raw = unpack_wesys(payload) if wes_flag else payload
        dst.write_bytes(raw)
        manifest[rel.as_posix()] = {
            'dir': d,
            'name': fn,
            'wesys': wes_flag,
            'sha256_unpacked': hashlib.sha256(raw).hexdigest(),
        }
    (out_dir / '_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(f'Unpacked {len(manifest)} files into {out_dir}')


def cmd_pack(a):
    base_bytes = Path(a.base_cpk).read_bytes()
    _, _, _, files = read_cpk(base_bytes)
    in_dir = Path(a.unpacked_dir)
    mpath = in_dir / '_manifest.json'
    manifest = json.loads(mpath.read_text(encoding='utf-8')) if mpath.is_file() else {}

    replace = {}
    for (d, fn), (_, payload) in files.items():
        rel = (Path(d) / fn if d else Path(fn)).as_posix()
        candidate = in_dir / rel
        if not candidate.is_file():
            continue
        new_raw = candidate.read_bytes()
        wes_flag = manifest[rel]['wesys'] if rel in manifest else is_wesys(payload)
        orig_raw = unpack_wesys(payload) if is_wesys(payload) else payload
        if new_raw != orig_raw:
            replace[(d, fn)] = wes(new_raw) if wes_flag else new_raw
            print(f'Changed: {rel} ({len(orig_raw):,}B -> {len(new_raw):,}B unpacked)')

    if not replace:
        print('No modified files detected compared to base CPK; writing identical copy.')
    _verify_and_write(base_bytes, replace, Path(a.out_cpk), a.import_dir)


def _player_maps(cpk_path: Path):
    base_bytes = cpk_path.read_bytes()
    _, _, _, files = read_cpk(base_bytes)
    pkey, p_raw, p_wes = _find_table(files, 'Player.bin')
    vkey, v_raw, v_wes = _find_table(files, 'PlayerVariationDetail.bin')
    prows = {struct.unpack_from('<Q', p_raw, i + 8)[0]: p_raw[i:i + 400] for i in range(0, len(p_raw), 400)}
    vrows = {struct.unpack_from('<Q', v_raw, i)[0]: v_raw[i:i + 168] for i in range(0, len(v_raw), 168)}
    return base_bytes, pkey, p_wes, prows, vkey, v_wes, vrows


def cmd_find_player(a):
    _, _, _, prows, _, _, vrows = _player_maps(Path(a.cpk))
    names = _load_names()
    q = a.query.strip().lower()
    qid = None
    if q.isdigit() or q.startswith('0x'):
        try:
            qid = _parse_id(q)
        except ValueError:
            qid = None

    hits = []
    for cid, r in prows.items():
        pid = cid & 0xFFFFFFF
        nm = names.get(str(cid)) or names.get(str(pid)) or ''
        lbl = _pvd_label(vrows[cid]) if cid in vrows else ''
        if qid is not None:
            matched = (cid == qid or pid == qid or str(cid) == q or str(pid) == q)
        else:
            matched = (q in nm.lower() or q in lbl.lower())
        if matched:
            p = decode_row(r)
            pos = POSITIONS[p[0]] if 0 <= p[0] < len(POSITIONS) else str(p[0])
            ov = native_overall.rating(p)
            hits.append((cid, pid, nm, pos, ov, get_age(r), lbl))

    hits.sort(key=lambda x: (-x[4], x[0]))
    for cid, pid, nm, pos, ov, age, lbl in hits[:a.limit]:
        print(f'{cid:16d} (0x{cid:012x}) pid={pid:8d} {pos:3s} OVR={ov:2d} age={age:2d} | {nm or "?"} | {lbl}')
    print(f'Matches: {len(hits)} (showing {min(len(hits), a.limit)})')


def cmd_get_player(a):
    _, _, _, prows, _, _, vrows = _player_maps(Path(a.cpk))
    cid = _parse_id(a.card_id)
    if cid not in prows:
        raise KeyError(f'Card ID {cid} (0x{cid:x}) not found in Player.bin')
    r = prows[cid]
    p = decode_row(r)
    names = _load_names()
    nm = names.get(str(cid)) or names.get(str(cid & 0xFFFFFFF)) or '?'
    pos = POSITIONS[p[0]] if 0 <= p[0] < len(POSITIONS) else str(p[0])
    style = STYLE_BY_ID.get(p[61], str(p[61]))
    lbl = _pvd_label(vrows[cid]) if cid in vrows else ''
    print(f'Card ID : {cid} (0x{cid:x}) | PID: {cid & 0xFFFFFFF}')
    print(f'Name    : {nm}')
    print(f'Label   : {lbl!r}')
    print(f'Pos/Age : {pos} | Age {get_age(r)} | Height {p[47]}cm | Weight {p[48]}kg')
    print(f'Overall : {native_overall.rating(p)} | Style: {style} ({p[61]}) | Boosters: {p[144]}, {p[145]}')
    print('Stats   :')
    for k, idx in sorted(STATS.items(), key=lambda x: x[1]):
        print(f'  {idx:2d} {k:22s}: {p[idx]}')
    active_skills = []
    for sid, sname in enumerate(player_skills.SKILL_NAMES):
        idx = player_skills.PARAMETER_BY_SKILL.get(sid)
        if idx is not None and DEC.get(idx, ['c'])[0] != 'c' and p[idx]:
            active_skills.append(f'{sname} ({sid})')
    print('Skills  :', ', '.join(active_skills) if active_skills else '(none)')


def _stat_idx(key: str) -> int:
    k = key.strip().lower().replace('_', ' ')
    if k.isdigit() and int(k) in STATS.values():
        return int(k)
    if k in STATS:
        return STATS[k]
    raise KeyError(f'Unknown stat {key!r}. Valid keys: {", ".join(sorted(STATS))}')


def _skill_param(skill_text: str) -> tuple[str, int]:
    s = skill_text.strip()
    if s.isdigit():
        sid = int(s)
        name = player_skills.SKILL_NAMES[sid] if 0 <= sid < len(player_skills.SKILL_NAMES) else s
    else:
        key = s.lower().replace('_', ' ')
        if key not in SKILL_ID:
            raise KeyError(f'Unknown skill {skill_text!r}')
        sid = SKILL_ID[key]
        name = player_skills.SKILL_NAMES[sid]
    idx = player_skills.PARAMETER_BY_SKILL.get(sid)
    if idx is None or DEC.get(idx, ['c'])[0] == 'c':
        raise ValueError(f'Skill {name} (id={sid}) is not writable in Player.bin layout')
    return name, idx


def cmd_set_player(a):
    cpk_path = Path(a.cpk)
    base_bytes, pkey, p_wes, prows, vkey, v_wes, vrows = _player_maps(cpk_path)
    cid = _parse_id(a.card_id)
    if cid not in prows:
        raise KeyError(f'Card ID {cid} (0x{cid:x}) not found in Player.bin')

    row = prows[cid]
    old_ov = native_overall.rating(decode_row(row))

    if a.pos:
        pos_u = a.pos.upper()
        if pos_u not in POSITIONS:
            raise ValueError(f'Invalid position {a.pos}; choose from {" ".join(POSITIONS)}')
        row = set_param(row, 0, POSITIONS.index(pos_u))
    if a.age is not None:
        row = set_age(row, a.age)
    if a.height is not None:
        row = set_param(row, 47, a.height)
    if a.weight is not None:
        row = set_param(row, 48, a.weight)
    if a.style is not None:
        st_l = a.style.strip().lower().replace('_', ' ')
        st_id = int(st_l) if st_l.isdigit() else STYLES.get(st_l)
        if st_id is None:
            raise KeyError(f'Unknown style {a.style!r}. Valid: {", ".join(sorted(STYLES))}')
        row = set_param(row, 61, st_id)
    for kv in a.stat or []:
        if '=' not in kv:
            raise ValueError(f'Expected KEY=VAL, got {kv!r}')
        k, v_str = kv.split('=', 1)
        idx = _stat_idx(k)
        row = set_param(row, idx, int(v_str))
    if a.overall is not None:
        cur = decode_row(row)
        stat_ids = [16, 29, 30, 31, 32, 34, 38, 37, 39, 35, 36, 40] if cur[0] == 0 else OUTFIELD_STATS
        diff_dir = 1 if native_overall.rating(cur) < a.overall else -1
        while (diff_dir > 0 and native_overall.rating(cur) < a.overall) or (diff_dir < 0 and native_overall.rating(cur) > a.overall):
            changed = False
            for idx in stat_ids:
                nxt = max(40, min(103, cur[idx] + diff_dir))
                if nxt != cur[idx]:
                    cur[idx] = nxt
                    changed = True
            if not changed:
                break
        for idx in stat_ids:
            row = set_param(row, idx, cur[idx])
    if a.booster1 is not None:
        row = set_param(row, 144, a.booster1)
    if a.booster2 is not None:
        row = set_param(row, 145, a.booster2)
    for sk in a.add_skill or []:
        _, idx = _skill_param(sk)
        row = set_param(row, idx, 1)
    for sk in a.remove_skill or []:
        _, idx = _skill_param(sk)
        row = set_param(row, idx, 0)

    replace = {}
    if row != prows[cid]:
        prows[cid] = row
        new_p_raw = b''.join(prows[k] for k in sorted(prows))
        replace[pkey] = wes(new_p_raw) if p_wes else new_p_raw

    if a.label is not None:
        if cid not in vrows:
            raise KeyError(f'Card ID {cid} missing from PlayerVariationDetail.bin')
        b = bytearray(vrows[cid])
        enc = a.label.encode('utf-8')
        if len(enc) >= 156:
            raise ValueError('Subtitle label must be shorter than 156 UTF-8 bytes')
        b[12:168] = enc + bytes(156 - len(enc))
        if bytes(b) != vrows[cid]:
            vrows[cid] = bytes(b)
            new_v_raw = b''.join(vrows[k] for k in sorted(vrows))
            replace[vkey] = wes(new_v_raw) if v_wes else new_v_raw

    new_ov = native_overall.rating(decode_row(prows[cid]))
    print(f'Card {cid}: native OVR {old_ov} -> {new_ov}')
    _verify_and_write(base_bytes, replace, Path(a.out_cpk), a.import_dir)


def main():
    ap = argparse.ArgumentParser(description='Inspect and edit dt870_mobile_ios.cpk while preserving encrypted iOS header/TOC')
    sp = ap.add_subparsers(dest='cmd', required=True)

    p = sp.add_parser('list', help='List internal files inside dt870 CPK')
    p.add_argument('cpk')
    p.add_argument('--find', help='Filter by filename')
    p.set_defaults(fn=cmd_list)

    p = sp.add_parser('unpack', help='Extract and decrypt WESYS tables into a directory')
    p.add_argument('cpk')
    p.add_argument('out_dir')
    p.set_defaults(fn=cmd_unpack)

    p = sp.add_parser('pack', help='Repack modified unpacked files back into dt870 CPK')
    p.add_argument('base_cpk')
    p.add_argument('unpacked_dir')
    p.add_argument('out_cpk')
    p.add_argument('--import-dir', help='Also emit Efootxi-Import folder (cpk + import.json)')
    p.set_defaults(fn=cmd_pack)

    p = sp.add_parser('find-player', help='Search cards by name, player id, card id, or subtitle')
    p.add_argument('cpk')
    p.add_argument('query')
    p.add_argument('--limit', type=int, default=30)
    p.set_defaults(fn=cmd_find_player)

    p = sp.add_parser('get-player', help='Print decoded stats, skills, age, style, and label for one card')
    p.add_argument('cpk')
    p.add_argument('card_id')
    p.set_defaults(fn=cmd_get_player)

    p = sp.add_parser('set-player', help='Edit a card in Player.bin / PlayerVariationDetail.bin and repack')
    p.add_argument('cpk')
    p.add_argument('out_cpk')
    p.add_argument('card_id')
    p.add_argument('--pos', help='Position: GK, CB, LB, ..., CF')
    p.add_argument('--age', type=int)
    p.add_argument('--height', type=int)
    p.add_argument('--weight', type=int)
    p.add_argument('--style', help='Playing style name or numeric id')
    p.add_argument('--stat', action='append', help='Set stat, e.g. --stat finishing=96 or --stat 20=96')
    p.add_argument('--overall', type=int, help='Evenly scale abilities to hit target native overall')
    p.add_argument('--booster1', type=int)
    p.add_argument('--booster2', type=int)
    p.add_argument('--label', help='Card subtitle in PlayerVariationDetail.bin')
    p.add_argument('--add-skill', action='append')
    p.add_argument('--remove-skill', action='append')
    p.add_argument('--import-dir', help='Also emit Efootxi-Import folder (cpk + import.json)')
    p.set_defaults(fn=cmd_set_player)

    args = ap.parse_args()
    args.fn(args)


if __name__ == '__main__':
    main()
