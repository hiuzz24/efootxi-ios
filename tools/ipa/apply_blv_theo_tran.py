"""Merge the per-match commentary (Codex, D:\\Telegram\\BLV-Theo-Tran) into the normal V17 build (26 Oct).

What it does (idempotent, backups in review\\commentary-match-20261025\\merge-backup\\):
  1. efootxi_commentary.py -> source + stage gateway tools
  2. gate_logic.py (source + stage): call efootxi_commentary.on_reply after a successful CMD_START_GAME
  3. native-v17\\PESmobile = patched executable (checked: source sha 436c19..., patched sha bad2e2...)
  4. dong_ipa_v17.py: ship efootxi_commentary.py and the patched PESmobile in all 3 IPAs
     (only when the source IPA's PESmobile is the exact unpatched one)
Run AFTER Gemini has finished editing gate_logic.py / dong_ipa_v17.py:
  python tools\\apply_blv_theo_tran.py            (then dong_ipa_v17.bat as usual)
  python tools\\apply_blv_theo_tran.py --kiem-tra (only report what would change)"""
import hashlib, shutil, sys
from pathlib import Path

EF = Path(__file__).resolve().parents[1]
REV = EF / 'review' / 'commentary-match-20261025'
BACK = REV / 'merge-backup'
TOOLS = [EF / 'source' / 'gateway-release' / 'work' / 'tools',
         EF / 'stage' / 'Payload' / 'PESmobile.app' / 'efootxi' / 'gateway-release' / 'work' / 'tools']
SRC_SHA = '436c19b4fd07ffe59cc153d4e5c771b4fae2ccbf4123391831c31973f263db02'
PATCHED_SHA = 'bad2e28444519254347fb186ebcef790a29253fd84bdc36b82078472e7566cdf'
CHECK = '--kiem-tra' in sys.argv

ANCHOR = "        resp = home_carousel.apply(self.conn, mid, resp)\n"
HOOK = ANCHOR + """        # EFX commentary: choose once after a successful, fully processed match start.
        if mid == 'CMD_START_GAME' and resp.get('result') == 'NOERR':
            try:
                import efootxi_commentary
                efootxi_commentary.on_reply(self.conn, mid, req, resp)
            except Exception:
                import logging
                logging.getLogger(__name__).exception('BLV match selection failed')
"""

DONG_OLD = "    return manifest, files, (SRC / 'legend_cards_buffed.json').read_bytes()\n"
DONG_NEW = """    # BLV theo tran (Codex 25 Oct): cue lookup patch in PESmobile + per-match voice selection in the gateway.
    files[APP + 'gateway-release/work/tools/efootxi_commentary.py'] = (TOOLS / 'efootxi_commentary.py').read_bytes()
    gl = files.get(APP + 'gateway-release/work/tools/gate_logic.py') or (TOOLS / 'gate_logic.py').read_bytes()
    assert b'efootxi_commentary.on_reply' in gl, 'gate_logic.py chua goi efootxi_commentary (chay tools/apply_blv_theo_tran.py)'
    files[APP + 'gateway-release/work/tools/gate_logic.py'] = gl
    exe = (EF / 'native-v17' / 'PESmobile').read_bytes()
    assert sha(exe) == 'bad2e28444519254347fb186ebcef790a29253fd84bdc36b82078472e7566cdf', 'native-v17/PESmobile sai ban va'
    files['Payload/PESmobile.app/PESmobile'] = exe
    return manifest, files, (SRC / 'legend_cards_buffed.json').read_bytes()
"""
SRCCHK_OLD = "        before = {i.filename: (i.CRC, i.file_size) for i in z.infolist()}\n"
SRCCHK_NEW = SRCCHK_OLD + """        assert sha(z.read('Payload/PESmobile.app/PESmobile')) == '436c19b4fd07ffe59cc153d4e5c771b4fae2ccbf4123391831c31973f263db02', \\
            name + ': PESmobile trong IPA nguon khong phai ban ma ban va BLV danh cho'
"""


def sha(b):
    return hashlib.sha256(b).hexdigest()


def save(p, data):
    if CHECK:
        print('  se ghi', p); return
    BACK.mkdir(parents=True, exist_ok=True)
    b = BACK / (p.parent.name + '__' + p.name)
    if p.exists() and not b.exists():
        shutil.copy2(p, b)
    p.write_bytes(data) if isinstance(data, bytes) else p.write_text(data, encoding='utf-8')
    print('  ghi', p)


def main():
    mod = (REV / 'efootxi_commentary.py').read_bytes()
    for t in TOOLS:
        if not (t / 'efootxi_commentary.py').is_file() or (t / 'efootxi_commentary.py').read_bytes() != mod:
            save(t / 'efootxi_commentary.py', mod)
        gl = (t / 'gate_logic.py').read_text(encoding='utf-8')
        if 'efootxi_commentary.on_reply' not in gl:
            assert gl.count(ANCHOR) == 1, '%s: khong tim thay cho chen (home_carousel.apply)' % t
            gl = gl.replace(ANCHOR, HOOK, 1); compile(gl, 'gate_logic.py', 'exec'); save(t / 'gate_logic.py', gl)
        else:
            print('  da co hook', t / 'gate_logic.py')
    exe_dst = EF / 'native-v17' / 'PESmobile'
    if not exe_dst.is_file() or sha(exe_dst.read_bytes()) != PATCHED_SHA:
        src = (REV / 'PESmobile').read_bytes(); pat = (REV / 'PESmobile.match-commentary').read_bytes()
        assert sha(src) == SRC_SHA and sha(pat) == PATCHED_SHA and len(src) == len(pat), 'file PESmobile cua Codex sai'
        if not CHECK: exe_dst.parent.mkdir(exist_ok=True)
        save(exe_dst, pat)
    d = EF / 'tools' / 'dong_ipa_v17.py'; s = d.read_text(encoding='utf-8')
    if 'efootxi_commentary.py' not in s:
        assert s.count(DONG_OLD) == 1 and s.count(SRCCHK_OLD) == 1, 'dong_ipa_v17.py: khong tim thay cho chen'
        s = s.replace(DONG_OLD, DONG_NEW, 1).replace(SRCCHK_OLD, SRCCHK_NEW, 1)
        compile(s, 'dong_ipa_v17.py', 'exec'); save(d, s)
    else:
        print('  dong_ipa_v17.py da co BLV theo tran')
    print('xong' if not CHECK else 'kiem tra xong (chua ghi gi)')


if __name__ == '__main__':
    main()
