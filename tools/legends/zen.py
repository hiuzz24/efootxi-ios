import struct
def store_from_pkg(d):
    f=struct.unpack_from('<QQIIIIIIIIIIII',d,0)
    no,ns,ho,hs,imo,exo,ebo,go,gs=f[4:13]
    ec=(ebo-exo)//72
    entries=2*ec
    bc=(go-ebo-8*entries)//8
    p=go; n=struct.unpack_from('<i',d,p)[0]; p+=4; imps=[]
    for _ in range(n):
        pid,arcs=struct.unpack_from('<Qi',d,p); p+=12+8*arcs; imps.append(pid)
    return ec,bc,imps
