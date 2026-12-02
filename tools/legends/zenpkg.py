import struct
from cityhash import CityHash64
def names_parse(b,off,size):
    out=[];p=off
    while p<off+size:
        h0,h1=b[p],b[p+1];wide=h0&0x80;n=((h0&0x7f)<<8)|h1;p+=2
        if wide: s=b[p:p+2*n].decode('utf-16-le');p+=2*n
        else: s=b[p:p+n].decode('latin1');p+=n
        out.append(s)
    return out
def summary(b):
    f=struct.unpack_from('<QQIIiiiiiiiiii',b,0)
    keys='Name SourceName Flags CookedHeaderSize NamesOff NamesSize HashesOff HashesSize ImportOff ExportOff BundlesOff GraphOff GraphSize Pad'.split()
    return dict(zip(keys,f))
def exports(b,s):
    out=[]
    for p in range(s['ExportOff'],s['BundlesOff'],72):
        v=struct.unpack_from('<QQIIQQQQQIB',b,p)
        out.append(dict(pos=p,off=v[0],size=v[1],name=v[2],num=v[3],outer=v[4],cls=v[5],sup=v[6],tmpl=v[7],gii=v[8],flags=v[9],filt=v[10]))
    return out
def hname(s): return CityHash64(s.lower().encode('latin1'))
def pkgid(path): return CityHash64(path.lower().encode('utf-16-le'))
def objhash(path):
    p=path.replace('.','/').replace(':','/').lower()
    return CityHash64(p.encode('utf-16-le'))&~(3<<62)
def info(b):
    s=summary(b); n=names_parse(b,s['NamesOff'],s['NamesSize'])
    hs=[struct.unpack_from('<Q',b,s['HashesOff']+8*i)[0] for i in range(s['HashesSize']//8)]
    return s,n,hs,exports(b,s)
