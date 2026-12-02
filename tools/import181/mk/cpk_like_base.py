"""Rebuild a CPK from a base CPK keeping its header/TOC packets byte-identical except the
numbers that must change (sizes/offsets). Same file set, same TOC order, same encryption."""
import struct
from cpk_toc import decrypt_utf
SZ={0:1,1:1,2:2,3:2,4:4,5:4,6:8,7:8,8:4,9:8,10:4,11:8}
FMT={0:'>B',1:'>b',2:'>H',3:'>h',4:'>I',5:'>i',6:'>Q',7:'>q',10:'>I'}
def _layout(p):
    t=p[8:]; rows_off,str_off,data_off,name_off,ncol,rowlen,nrows=struct.unpack_from('>IIIIHHI',t,0)
    so=str_off; s=lambda o:t[so+o:t.index(b'\0',so+o)].decode()
    pos=24; cols=[]; rpos=0
    for _ in range(ncol):
        fl=t[pos]; nm=s(struct.unpack_from('>I',t,pos+1)[0]); pos+=5; ty=fl&15
        if fl&0xf0==0x30: pos+=SZ[ty]
        if fl&0xf0==0x50: cols.append((nm,ty,rpos)); rpos+=SZ[ty]
    assert rpos==rowlen
    return rows_off,rowlen,nrows,{nm:(ty,o) for nm,ty,o in cols},s,t
def _get(t,base,ty,o): return struct.unpack_from(FMT[ty],t,base+o)[0]
def _set(t,base,ty,o,v): struct.pack_into(FMT[ty],t,base+o,v)
def _packet(data,off):
    n=struct.unpack_from('<Q',data,off+8)[0]; raw=data[off+16:off+16+n]
    enc=raw[:4]!=b'@UTF'; return enc,n,bytearray(decrypt_utf(raw) if enc else raw)
def rebuild(base, replace):
    """replace: {(dir,name): new_payload}. Returns new CPK bytes."""
    henc,hn,hp=_packet(base,0)
    hro,hrl,_,hcols,_,ht=_layout(bytes(hp)); ht=bytearray(ht)
    H=lambda k:_get(ht,hro,*hcols[k])
    toc_off=H('TocOffset'); content_off=H('ContentOffset'); align=H('Align')
    tenc,tn,tp=_packet(base,toc_off)
    ro,rl,nrows,cols,s,tt=_layout(bytes(tp)); tt=bytearray(tt)
    rows=[]
    for i in range(nrows):
        b=ro+i*rl
        d=s(_get(tt,b,*cols['DirName'])) if 'DirName' in cols else ''
        f=s(_get(tt,b,*cols['FileName']))
        rows.append(dict(i=i,b=b,key=(d,f),size=_get(tt,b,*cols['FileSize']),ext=_get(tt,b,*cols['ExtractSize']),off=_get(tt,b,*cols['FileOffset'])))
    rel=min(toc_off,content_off)
    assert set(replace)<= {r['key'] for r in rows}, 'unknown file'
    payloads={r['key']:base[rel+r['off']:rel+r['off']+r['size']] for r in rows}
    payloads.update(replace)
    A=lambda n:(n+align-1)//align*align
    order=sorted(rows,key=lambda r:r['off'])
    # Unchanged files keep their exact offsets; a replaced file stays in place when it
    # fits before the next file, otherwise it moves to the end of the content.
    nxt={r['key']:(order[j+1]['off'] if j+1<len(order) else None) for j,r in enumerate(order)}
    out_end=len(base)
    out=bytearray(base)
    for r in order:
        p=payloads[r['key']]
        if r['key'] not in replace: continue
        limit=nxt[r['key']]
        if limit is not None and r['off']+len(p)<=limit:
            at=rel+r['off']; out[at:at+r['size']]=b'\0'*r['size']; out[at:at+len(p)]=p
        else:
            at=rel+r['off']; out[at:at+r['size']]=b'\0'*r['size']
            new=A(len(out)); out+=b'\0'*(new-len(out)); out+=p; r['off']=new-rel
        _set(tt,r['b'],*cols['FileOffset'],r['off']); _set(tt,r['b'],*cols['FileSize'],len(p)); _set(tt,r['b'],*cols['ExtractSize'],len(p))
    end=len(out)
    sizes=[len(payloads[r['key']]) for r in rows]
    for k,v in (('ContentSize',end-content_off),('EnabledPackedSize',sum(sizes)),('EnabledDataSize',sum(sizes))):
        if k in hcols: _set(ht,hro,*hcols[k],v)
    hp[8:]=ht; tp[8:]=tt
    hraw=decrypt_utf(bytes(hp)) if henc else bytes(hp); traw=decrypt_utf(bytes(tp)) if tenc else bytes(tp)
    assert len(hraw)==hn and len(traw)==tn
    out[16:16+hn]=hraw; out[toc_off+16:toc_off+16+tn]=traw
    return bytes(out)
