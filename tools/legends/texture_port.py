"""Port this game's inline ETC2 RGB textures to losslessly decoded BGRA.
Preserves all mip levels, texture properties, package identity and color space.
"""
import struct, re
from pathlib import Path
from cityhash import CityHash64
import texture2ddecoder
from PIL import Image

def u32(b,p):return struct.unpack_from('<I',b,p)[0]
def parse(b):
    formats=list(re.finditer(rb'PF_(?:ETC2_RGB|B8G8R8A8)\x00',b))
    assert len(formats)==2
    f=formats[-1].start();fmt=formats[-1].group()[:-1].decode()
    assert u32(b,f-4)==len(fmt)+1
    width,height,slices=struct.unpack_from('<III',b,f-16)
    p=f+len(fmt)+1
    first,count=struct.unpack_from('<II',b,p);p+=8
    assert 0<count<=16 and slices==1
    mips=[]
    for _ in range(count):
        start=p
        cooked,flags,n,size,offset=struct.unpack_from('<IIIIq',b,p);p+=24
        assert cooked==1 and flags & 0x40 and n==size
        data=b[p:p+size];p+=size
        x,y,z=struct.unpack_from('<III',b,p);p+=12
        assert z==1 and x>0 and y>0 and len(data)==size
        assert size==((x+3)//4)*((y+3)//4)*8 if fmt=='PF_ETC2_RGB' else size==x*y*4
        mips.append(dict(start=start,flags=flags,offset=offset,data=data,x=x,y=y,end=p))
    assert p+12==len(b),(p,len(b))
    assert b[p:p+4]==b'\0'*4
    return dict(format=fmt,format_offset=f,width=width,height=height,first=first,mips=mips,end=p)

def convert(b):
    t=parse(b); assert t['format']=='PF_ETC2_RGB'
    f=t['format_offset'];start=t['mips'][0]['start']
    out=bytearray(b[:start]); delta=0; decoded=[]
    for m in t['mips']:
        raw=texture2ddecoder.decode_etc2(m['data'],m['x'],m['y'])
        assert len(raw)==m['x']*m['y']*4
        decoded.append(raw)
        out+=struct.pack('<IIIIq',1,m['flags'],len(raw),len(raw),m['offset']+delta)
        out+=raw+struct.pack('<III',m['x'],m['y'],1)
        delta+=len(raw)-len(m['data'])
    out+=b[t['end']:]
    assert len(out)-len(b)==delta
    out=out.replace(b'PF_ETC2_RGB',b'PF_B8G8R8A8')
    # Per-name CityHash64 values are lowercase narrow strings in this build.
    old=struct.pack('<Q',CityHash64(b'pf_etc2_rgb'))
    new=struct.pack('<Q',CityHash64(b'pf_b8g8r8a8'))
    assert out.count(old)==1
    out=out.replace(old,new)
    em=u32(b,44)
    serial_size=struct.unpack_from('<Q',b,em+8)[0]
    assert serial_size==len(b)-(u32(b,52)+u32(b,56))
    struct.pack_into('<Q',out,em+8,serial_size+delta)
    skip=struct.unpack_from('<q',b,f-24)[0]
    struct.pack_into('<q',out,f-24,skip+delta)
    verified=parse(out)
    assert verified['format']=='PF_B8G8R8A8'
    assert [m['data'] for m in verified['mips']]==decoded
    return bytes(out),t

def preview(b,path):
    t=parse(b);m=t['mips'][0]
    raw=m['data'] if t['format']=='PF_B8G8R8A8' else texture2ddecoder.decode_etc2(m['data'],m['x'],m['y'])
    im=Image.frombytes('RGBA',(m['x'],m['y']),raw,'raw','BGRA')
    im.save(path)
    return im.size

if __name__=='__main__':
    root=Path(__file__).parent
    out=root/'previews';out.mkdir(exist_ok=True)
    for file in (root/'extracted').glob('*.uasset'):
        if b'PF_B8G8R8A8' in file.read_bytes():
            try: print(file.name,preview(file.read_bytes(),out/(file.stem+'.png')))
            except Exception as e:print(file.name,type(e).__name__,str(e))
    for file in (root/'extracted/pc7991_mobile_ios').glob('T_*.bin'):
        b,t=convert(file.read_bytes());print(file.name,'converted',len(b),len(t['mips']))
        preview(b,out/(file.name+'.png'))
