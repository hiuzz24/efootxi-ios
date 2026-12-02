"""pc9291 (R9/Zidane 3D faces, BGRA8) without the Zidane head: that head (9901397) was another player's;
pc9297 now carries V16's Zidane head. R9's head (37576) is kept as it was."""
import re, shutil, subprocess, sys
from paths import *
sys.path.insert(0, str(EF / 'modkit'))
import efootxi_modkit as mk
T = mk.Toc(str(LX / 'pc9291_mobile_ios.utoc'))
src = EF / 'review' / 'pc9291-src'; shutil.rmtree(src, ignore_errors=True)
kept = 0
for rel, ud in T.files.items():
    if '9901397' in rel:
        continue
    d = T.read(ud); pkg = mk.package_name(d)
    p = src / (pkg[len('/Game/Assets/'):] + '.uasset'); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(d); kept += 1
assert kept == 6, kept
subprocess.run([sys.executable, str(EF / 'modkit' / 'efootxi_modkit.py'), 'pack', str(src), str(LX), '--name', 'pc9291'], check=True)
print('pc9291: %d package (R9 37576)' % kept)
