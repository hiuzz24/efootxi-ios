"""Common paths. Windows: D:\\Efootxi2027-iOS, D:\\PES2027\\pes2027-mod, D:\\Telegram."""
import os, sys
from pathlib import Path
if os.name == 'nt':
    EF, MOD, TG = Path(r'D:\Efootxi2027-iOS'), Path(r'D:\PES2027\pes2027-mod'), Path(r'D:\Telegram')
else:
    M = Path.home() / 'mnt'
    EF, MOD, TG = M / 'Efootxi2027-iOS', (M / 'PES2027' / 'pes2027-mod' if (M / 'PES2027').is_dir() else M / 'pes2027-mod'), M / 'Telegram'
LX = Path(os.environ.get('EFX_OUT', EF / 'livedata-extra'))          # output livedata folder
CODEX = Path(os.environ.get('EFX_CODEX', EF / 'review' / 'codex-cards'))  # Codex PNGs
SOURCES = Path(__file__).parent / 'sources'
GEM9294 = SOURCES / 'pc9294_mobile_ios.utoc'          # Gemini BGRA8 card-art packages (templates)
HENRY = SOURCES / 'henry'                           # Android legends-v10 Henry face + art packages (V14 APK)
BASE_DT870 = EF / 'ios-livedata' / 'dt870_mobile_ios.cpk'
IPA = EF / 'out' / 'Efootxi-China.ipa'
sys.path.insert(0, str(MOD / 'tools'))
sys.path.insert(0, str(Path(__file__).parent))
# Codex art: card id -> (head png, full png)
CODEX_CARDS = {'89136409088426': ('cr7_head.png', 'cr7_full.png'),
               '89136409128927': ('pogba_head.png', 'pogba_full.png')}
def codex_ready(cid):
    h, f = CODEX_CARDS[cid]
    return (CODEX / h).is_file() and (CODEX / f).is_file()
