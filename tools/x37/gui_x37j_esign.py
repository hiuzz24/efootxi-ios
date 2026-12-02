"""x37j: copy out\\x37\\Efootxi-China-181-EFX-x37j.ipa to ESign Downloads (new name, never overwrites)."""
import asyncio, os, sys, time
from pathlib import Path
from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.house_arrest import HouseArrestService

SOURCE = Path(__file__).resolve().parents[2] / 'out' / 'x37' / 'Efootxi-China-181-EFX-x37j.ipa'
DIRECTORY = '/Documents/Downloads'

async def main():
    size = SOURCE.stat().st_size
    name = 'Efootxi-x37j-' + time.strftime('%m%d-%H%M', time.localtime(SOURCE.stat().st_mtime)) + '.ipa'
    target = DIRECTORY + '/' + name
    lockdown = await create_using_usbmux(connection_type='USB')
    async with await HouseArrestService.create(lockdown, 'p3.xyz.yyyue.esign') as afc:
        if await afc.exists(target):
            print('Da co san tren iPhone:', name, '- mo ESign > Downloads de cai.'); return
        temporary = target + '.uploading'
        handle = await afc.fopen(temporary, 'w')
        done, step = 0, 128 * 1024 * 1024
        print('Dang chep', name, '(%.0f MB) sang ESign...' % (size / 1e6), flush=True)
        try:
            with SOURCE.open('rb') as source:
                while chunk := source.read(4 * 1024 * 1024):
                    await afc.fwrite(handle, chunk); done += len(chunk)
                    if done >= step:
                        print('  %d%%' % (100 * done // size), flush=True); step += 128 * 1024 * 1024
        finally:
            await afc.fclose(handle)
        if (await afc.stat(temporary))['st_size'] != size:
            sys.exit('Loi: file tren iPhone khong du dung luong, chay lai.')
        await afc.rename(temporary, target)
        print('XONG:', name, '- mo ESign > Downloads, ky va cai dat.')

asyncio.run(main())
