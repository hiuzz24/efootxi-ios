"""Read literal CPython constants and decrypt payloads; never execute donor code."""
import dis, hashlib, json, marshal, re, sys, types, zipfile
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

EF=Path(r'D:\Efootxi2027-iOS')
WORK=EF/'review/v18-port-20261028'
sys.dont_write_bytecode=True

def literal_payloads(code):
    ops=list(dis.get_instructions(code))
    start=next(i for i,x in enumerate(ops) if x.opname=='STORE_NAME' and x.argval=='_AAD')-1
    stack=[];values={}
    for op in ops[start:]:
        if op.opname=='LOAD_CONST':stack.append(op.argval)
        elif op.opname=='BUILD_MAP':
            pairs=stack[-2*op.arg:] if op.arg else []
            if op.arg:del stack[-2*op.arg:]
            stack.append(dict(zip(pairs[::2],pairs[1::2])))
        elif op.opname=='MAP_ADD':
            v=stack.pop();k=stack.pop();stack[-op.arg][k]=v
        elif op.opname=='DICT_UPDATE':
            d=stack.pop();stack[-op.arg].update(d)
        elif op.opname=='BUILD_CONST_KEY_MAP':
            keys=stack.pop();vs=stack[-op.arg:];del stack[-op.arg:]
            stack.append(dict(zip(keys,vs)))
        elif op.opname=='STORE_NAME':
            values[op.argval]=stack.pop()
            if op.argval=='_PAYLOADS':return values
        else:raise ValueError('Not a literal opcode: '+op.opname)
    raise ValueError('No payload map')

def extract(path,out):
    with zipfile.ZipFile(path) as z:
        code=marshal.loads(z.read('_protected_runtime.pyc')[16:])
    values=literal_payloads(code)
    a,b=values['_PARTS'];cipher=AESGCM(bytes(x^y for x,y in zip(a,b)))
    result={}
    out.mkdir(parents=True,exist_ok=True)
    for name,raw in values['_PAYLOADS'].items():
        data=cipher.decrypt(raw[:12],raw[12:],values['_AAD']+name.encode()+values['_MAGIC'])
        assert data[:4]==values['_MAGIC']
        (out/(name+'.pyc')).write_bytes(data)
        result[name]=hashlib.sha256(data).hexdigest()
    return result

def inspect(path):
    code=marshal.loads(path.read_bytes()[16:]);hits=[]
    def walk(value,trail):
        if isinstance(value,types.CodeType):
            for n in value.co_names:
                if re.search(r'ballon|golden.?ball|金球|金球奖',n,re.I):hits.append({'function':trail,'text':n})
            for v in value.co_consts:walk(v,trail+'/'+value.co_name)
        elif isinstance(value,(tuple,list,set,frozenset)):
            for v in value:walk(v,trail)
        elif isinstance(value,dict):
            for k,v in value.items():walk(k,trail);walk(v,trail)
        elif isinstance(value,str) and re.search(r'ballon|golden.?ball|金球|金球奖',value,re.I):
            hits.append({'function':trail,'text':value})
        elif isinstance(value,bytes) and len(value)>32 and value[:1] in (b'\xe3',b'c'):
            try:nested=marshal.loads(value)
            except (ValueError,EOFError,TypeError):return
            if isinstance(nested,types.CodeType):walk(nested,trail+'/embedded')
    walk(code,path.stem)
    return hits

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    old=extract(EF/'review/v17-1-audit-20261025/app.imy',WORK/'static-decrypted-v17-1')
    new=extract(EF/'review/v18-audit-20261028/extracted/assets/chaquopy/app.imy',WORK/'static-decrypted-v18')
    diff={'added':[n for n in new if n not in old],'changed':[n for n in new if n in old and new[n]!=old[n]],
          'removed':[n for n in old if n not in new]}
    hits={f.stem:inspect(f) for f in (WORK/'static-decrypted-v18').glob('*.pyc')}
    hits={k:v for k,v in hits.items() if v}
    doc={'modules_old':len(old),'modules_new':len(new),'diff':diff,'ballon_matches':hits,
         'method':'AES-GCM authenticated decryption from literal constants; marshal/dis inspection only, no donor execution'}
    (WORK/'protected-module-audit.json').write_text(json.dumps(doc,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(doc,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
