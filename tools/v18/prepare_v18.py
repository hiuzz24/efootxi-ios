"""Stage the additive V18 iOS port; inputs and existing IPAs are never changed.

Run with CPython 3.12. Dependencies are isolated in the review folder.
"""
import copy, gzip, hashlib, json, os, re, shutil, struct, sys, zlib
from pathlib import Path

EF = Path(r'D:\Efootxi2027-iOS')
MOD = Path(r'D:\PES2027\pes2027-mod')
SRC = MOD / 'ios/efootxi'
AUDIT = EF / 'review/v18-audit-20261028'
WORK = EF / 'review/v18-port-20261028'
PREP = WORK / 'prepared'
BEFORE = WORK / 'before'
sys.dont_write_bytecode = True
sys.path[:0] = [str(WORK/'deps'),str(EF/'tools/legends'),str(MOD/'tools'),str(EF/'modkit')]
import efootxi_modkit as mk
from merge_cpk import read_cpk
from wes import unpack_wesys
from cpk_like_base import rebuild
from zenclone import clone
from zenpkg import info, hname, objhash
import player_codec as pc
import mip_trim
from PIL import Image, ImageDraw
sys.path.insert(0,str(SRC))
import efootxi_catalogue as cat

CARDS = [
    # Android ID, iOS face identity, art, club, national team, clear era label.
    (89136418985316,56327,'9500020',0,12,'Mario Balotelli','Big Time Italy (V18)'),
    (89136418985317,56328,'9500022',0,50,'Claudio Caniggia','Big Time Argentina (V18)'),
    (89136418985318,56329,'9500024',100,0,'Michael Carrick','Big Time Manchester United (V18)'),
    (89136418985319,56330,'9500028',101,0,'Max Dowman','Big Time Arsenal (V18)'),
    (89136418985320,56331,'9500027',101,0,'P. E. Aubameyang','Big Time Arsenal (V18)'),
    (89136418985321,56332,'9500026',0,0,'Lev Yashin','Big Time Lev Yashin (V18)'),
    (89136418985322,41581,'9500021',0,44,'James Rodríguez','Big Time Colombia (V18)'),
    (89136418985323,3758,'9500023',121,0,'Kaká','Big Time Milan (V18)'),
    (89136418985324,40714,'9500025',0,14,'Thomas Müller','Big Time Germany (V18)'),
]
PACK = 'pc9302'
V22 = 'ui/Data/Thumbnail/Player/Variation2022/'
RF = 'character/RealFace/'
TEMPLATE = '89136409121480'

def sha(data): return hashlib.sha256(data).hexdigest()
def dump(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=1),encoding='utf-8')
def snapshot(path):
    tag = 'mod' if path.is_relative_to(MOD) else 'ef'
    relative = path.relative_to(MOD if tag=='mod' else EF)
    target = BEFORE/tag/relative
    target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists(): shutil.copy2(path,target)
    assert path.read_bytes()==target.read_bytes(), 'Baseline changed: '+str(path)
    return target.read_bytes()
def tables(data):
    return {key[1]:(unpack_wesys(v[1]) if v[1][3:8]==b'WESYS' else v[1])
            for key,v in read_cpk(data)[3].items()}
def rows(data,stride,at):
    assert len(data)%stride==0
    result={struct.unpack_from('<Q',data,i+at)[0]:data[i:i+stride] for i in range(0,len(data),stride)}
    assert len(result)*stride==len(data)
    return result
def rekey(data,at,cid):return data[:at]+struct.pack('<Q',cid)+data[at+8:]
def cap_original(data,limit=89):
    values=pc.decode(data)
    if values[0]!=0:return pc.cap_rating(data,limit)
    # The existing outfield helper does not lower GK abilities. Scale the
    # goalkeeper's profile evenly instead of destroying only his physical stats.
    indices=[i for i in range(14,40) if i!=33]
    if pc.native_overall.rating(values)<=limit:return data,0
    for delta in range(1,64):
        candidate=list(values)
        for i in indices:candidate[i]=max(40,values[i]-delta)
        if pc.native_overall.rating(candidate)<=limit:break
    for i in indices:data=pc.set_stat(data,i,candidate[i])
    assert pc.native_overall.rating(pc.decode(data))<=limit
    return data,-delta
def wes(raw):
    compressed=zlib.compress(raw,9)
    out=b'\x00\x01\x01WESYS'+struct.pack('<II',len(compressed),len(raw))+compressed
    assert unpack_wesys(out)==raw
    return out
def repixel(data,image):
    t=mk.tex_parse(data);assert t['fmt']=='PF_B8G8R8A8'
    out=bytearray(data)
    for m in t['mips']:
        raw=image.convert('RGBA').resize((m['x'],m['y']),Image.Resampling.LANCZOS).tobytes('raw','BGRA')
        assert len(raw)==len(m['data'])
        out[m['ds']:m['ds']+len(raw)]=raw
    return bytes(out)
def rename_card(data,old,new):
    data,pkg,hit=clone(data,{old:new},folder='/Game/Assets/'+V22)
    assert pkg.endswith('/'+new)
    assert old.encode() not in data
    return data

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    PREP.mkdir(parents=True,exist_ok=True)
    assert not (EF/'livedata-extra'/f'{PACK}_mobile_ios.utoc').exists(), 'pack already published; use the staged output'
    original=snapshot(EF/'livedata-extra/dt870_mobile_ios.cpk')
    base=tables(original)
    srcfile=AUDIT/'extracted/assets/gateway-release/livedata/dt870_mobile_and.cpk'
    native=tables(srcfile.read_bytes())
    B={};N={}
    layouts={'Player':('Player.bin',400,8),'Appearance':('PlayerAppearance.bin',64,0),'VariationDetail':('PlayerVariationDetail.bin',168,0)}
    for key,(name,stride,at) in layouts.items():
        B[key]=rows(base[name],stride,at);N[key]=rows(native[name],stride,at)
    cards=json.loads(snapshot(SRC/'legend_cards.json'))
    buff=json.loads(snapshot(SRC/'legend_cards_buffed.json'))
    names=json.loads(gzip.decompress(snapshot(SRC/'player_names_latin.json.gz')))
    persisted=json.loads(snapshot(EF/'tools/legends/sources/legend_rows.json'))
    manifest=json.loads(snapshot(EF/'livedata-extra/native-manifest.json'))
    snapshot(SRC/'efootxi_livedata.py')
    snapshot(SRC/'efootxi_catalogue.py')
    assert list(cards)==list(buff)
    oldcards=copy.deepcopy(cards);oldbuff=copy.deepcopy(buff)
    profiles=json.loads((WORK/'v18-runtime-card-profiles.json').read_bytes())['cards']
    mapping=[];newrows={key:{} for key in layouts}
    blob=bytes.fromhex(json.loads((AUDIT/'native-payload.json').read_bytes())['blob_hex'])
    for index,(aid,pid,art,club,nat,name,label) in enumerate(CARDS):
        # Verify face mappings against the actual Android hook's 128-byte records.
        source_id,donor,flag,model,_ = struct.unpack_from('<5Q',blob,0x2148+128*index)
        assert source_id==aid and (model & 0xfffffff)==pid
        cid=0x5111b0000000 | pid
        assert cid not in B['Player'] and str(cid) not in cards, (name,'ID clash',cid)
        profile=profiles[str(aid)]['payload']
        wire_source=list(profile['parameters'])
        # Use the established iOS style-pair convention for goalkeeper styles.
        if wire_source[61]==0 and 1<=wire_source[62]<=22:
            wire_source[61:63]=[wire_source[62],0]
        raw=rekey(N['Player'][aid],8,cid)
        # V18 corrects its static CPK through runtime profiles (level 33,
        # boosters, ten skills and revised styles). Preserve those actual
        # profiles rather than inheriting R9's level/boosters from a template.
        for i,d in pc.DEC.items():
            if d[0]!='c':raw=pc.set_stat(raw,i,wire_source[i])
        raw=pc.set_stat(raw,40,99)
        raw,capdelta=cap_original(raw,89)
        app=rekey(N['Appearance'][aid],0,cid)
        vd=bytearray(rekey(N['VariationDetail'][aid],0,cid))
        subtitle=label.encode('utf-8');assert len(subtitle)<156
        vd[12:]=subtitle+bytes(156-len(subtitle))
        for key,value in [('Player',raw),('Appearance',app),('VariationDetail',bytes(vd))]:
            newrows[key][cid]=value
            assert str(cid) not in persisted[key]
            persisted[key][str(cid)]=value.hex()
        parameters=copy.deepcopy(profile['parameters'])
        native_parameters=pc.decode(raw)
        # Special skill flags whose packed bit positions are unverified remain
        # authoritative in the 147-field wire payload; known packed fields and
        # normalized original abilities round-trip through the native row.
        for i,d in pc.DEC.items():
            if d[0]!='c':parameters[i]=native_parameters[i]
        card={'kind':'Epic','label':name+' '+label,'payload':copy.deepcopy(profile)}
        p=card['payload'];p['gameplayer_id']={'id':cid,'serial':0}
        p['parameters']=parameters;p['play_style']=parameters[61:63]
        p['_overall']=pc.native_overall.rating(parameters)
        p['_nation_id']=(int.from_bytes(raw,'little')>>329)&511
        p['initial_base_team_id']=club;p['initial_base_national_team_id']=nat
        p['initial_booster_id_list']=parameters[144:146]+[0]
        for field in ('_careerplan_base_parameters','original_parameters'):
            if field in p:p[field]=copy.deepcopy(parameters)
        assert len(p['_skills'])==10 and p['level_info']['level_limit']==33
        cards[str(cid)]=card
        powered=cat.power_card(copy.deepcopy(p),pc.native_overall.rating)
        buff[str(cid)]=copy.deepcopy(card)
        if powered is not None:
            buff[str(cid)]['payload']=powered
            for field in ('_careerplan_base_parameters','original_parameters'):
                if field in powered:powered[field]=copy.deepcopy(powered['parameters'])
        names[str(cid)]=name
        if str(pid) not in names:names[str(pid)]=name
        mapping.append(dict(android_id=aid,ios_id=cid,pid=pid,art=art,name=name,label=label,club=club,national=nat,
                            face_donor=model,base_overall=p['_overall'],cap_adjustment=capdelta,level_cap=p['level_info']['level_limit']))
    # Add rows to the current iOS CPK, preserving every existing row byte for byte.
    replacements={}
    F=read_cpk(original)[3]
    for key,(name,stride,at) in layouts.items():
        merged=dict(B[key]);merged.update(newrows[key])
        result=b''.join(merged[cid] for cid in sorted(merged))
        test=rows(result,stride,at)
        assert all(test[k]==v for k,v in B[key].items())
        cpkkey=next(k for k in F if k[1]==name)
        replacements[cpkkey]=wes(result)
    patched=rebuild(original,replacements)
    check=tables(patched)
    assert set(check)==set(base)
    for n,data in base.items():
        if n not in {v[0] for v in layouts.values()}:assert check[n]==data,n
    live=PREP/'livedata';live.mkdir(exist_ok=True)
    (live/'dt870_mobile_ios.cpk').write_bytes(patched)
    persisted['note']=persisted.get('note','')+' | +9 additive V18 cards (20261028), corrected subtitles, dedicated iOS faces/art.'
    dump(PREP/'legend_rows.json',persisted)
    dump(PREP/'legend_cards.json',cards);dump(PREP/'legend_cards_buffed.json',buff)
    assert all(cards[k]==v for k,v in oldcards.items())
    assert all(buff[k]==v for k,v in oldbuff.items())
    (PREP/'player_names_latin.json.gz').write_bytes(gzip.compress(json.dumps(names,ensure_ascii=False,separators=(',',':')).encode(),mtime=0))
    dump(PREP/'v18_cards.json',mapping)
    print('Prepared native rows and definitions:',len(mapping),'new;',len(cards),'total legends',flush=True)

    toc=mk.Toc(AUDIT/'extracted/assets/gateway-release/custom-resources/legends-v10/pc3700_mobile_and.utoc')
    vrel={n.split('Content/Assets/',1)[-1]:n for n in toc.files}
    source=WORK/'package-source';source.mkdir(exist_ok=True)
    expected={}
    def put(rel,data):
        pkg=mk.package_name(data)
        assert pkg=='/Game/Assets/'+rel.removesuffix('.uasset'),(rel,pkg)
        assert rel not in expected,rel
        expected[rel]=sha(data)
        path=source/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data)
    added=json.loads((AUDIT/'pc3700-added-files.json').read_bytes())
    for n in added:
        rel=n.split('Content/Assets/',1)[-1]
        if not rel.startswith('character/'):continue
        data=toc.read(toc.files[n])
        if re.search(rb'PF_[A-Z0-9_]+\x00',data):
            data,_=mk.to_bgra8(data)
            data,_=mip_trim.trim(data,1024)
        put(rel,data)
    # Exact class/variation meshes remove reliance on the game's fallback face path.
    for m in mapping:
        pid=m['pid']
        donor=f'SK_{pid}'+('lg00v0000' if pid==3758 else '')+'_Face'
        target=f'SK_{pid}ep01v0283_Face'
        data=toc.read(toc.files[vrel[RF+donor+'.uasset']])
        data,pkg,hit=clone(data,{donor:target})
        put(RF+target+'.uasset',data)
    gem=mk.Toc(EF/'tools/legends/sources/pc9294_mobile_ios.utoc')
    def gemdata(name):return gem.read(gem.files[V22+name+'.uasset'])
    def sourceimage(art,suffix):
        data=toc.read(toc.files[vrel['ui/Data/Thumbnail/Player/'+art+suffix+'.uasset']])
        tex=mk.tex_parse(data);m=tex['mips'][0]
        return Image.frombytes('RGBA',(m['x'],m['y']),mk.decode_mip(tex['fmt'],m),'raw','BGRA')
    previews=WORK/'previews';previews.mkdir(exist_ok=True)
    for m in mapping:
        cid=str(m['ios_id'])
        for suffix,art_suffix in [('_','_'),('_l','f')]:
            image=sourceimage(m['art'],art_suffix)
            data=rename_card(gemdata(TEMPLATE+suffix),TEMPLATE+suffix,cid+suffix)
            data=repixel(data,image)
            put(V22+cid+suffix+'.uasset',data)
            image.save(previews/(cid+suffix+'.png'))
        for layer in ['m01','f01','f09']:
            old=f'0501_{layer}_{TEMPLATE}_';new=f'0501_{layer}_{cid}_'
            data=rename_card(gemdata(old),old,new)
            if layer=='f09':data=repixel(data,Image.new('RGBA',(1,1),(0,0,0,0)))
            put(V22+new+'.uasset',data)
    assert len(expected)==108,len(expected)
    # Pack through the local modkit; all source payloads are read back below.
    import argparse
    mk.cmd_pack(argparse.Namespace(folder=str(source),out=str(live),name=PACK,zip=False))
    packed=mk.Toc(live/(PACK+'_mobile_ios.utoc'))
    assert len(packed.files)==len(expected)
    verification=[]
    for rel,idx in packed.files.items():
        data=packed.read(idx)
        assert sha(data)==expected[rel],rel
        if re.search(rb'PF_[A-Z0-9_]+\x00',data):
            tex=mk.tex_parse(data);assert tex['fmt']=='PF_B8G8R8A8'
            assert all(not mm['flags']&0x100 for mm in tex['mips'])
        verification.append({'path':rel,'sha256':sha(data),'bytes':len(data)})
    for r in manifest:
        if r['name']=='dt870_mobile_ios.cpk':
            r.update(size=len(patched),sha256=sha(patched),source='V18 additive port: preserved all V17 iOS rows + 9 new cards')
    for ext in ['pak','ucas','utoc']:
        path=live/(PACK+'_mobile_ios.'+ext)
        manifest.append(dict(name=path.name,size=path.stat().st_size,sha256=sha(path.read_bytes()),source='V18: 9 cards, 6 new faces, exact variation meshes, BGRA8 portraits/backgrounds'))
    dump(live/'native-manifest.json',manifest)
    livecode=(SRC/'efootxi_livedata.py').read_text(encoding='utf-8')
    assert 'REVISION = 2026102601' in livecode
    livecode=livecode.replace('REVISION = 2026102601','REVISION = 2026102801',1)
    compile(livecode,'efootxi_livedata.py','exec')
    (PREP/'efootxi_livedata.py').write_text(livecode,encoding='utf-8')
    catalogue=(SRC/'efootxi_catalogue.py').read_text(encoding='utf-8')
    old_title="91008: 'Huyền thoại - R9 / Zidane / CR7 / Neymar / Ramos / KDB / Maradona +'"
    assert catalogue.count(old_title)==1
    catalogue=catalogue.replace(old_title,"91008: 'Huyền thoại · V18 (106 thẻ)'",1)
    compile(catalogue,'efootxi_catalogue.py','exec')
    (PREP/'efootxi_catalogue.py').write_text(catalogue,encoding='utf-8')
    dump(WORK/'package-verification.json',verification)
    dump(WORK/'preparation-summary.json',dict(new_cards=mapping,legend_before=len(oldcards),legend_after=len(cards),
        native_players_before=len(B['Player']),native_players_after=len(B['Player'])+9,packages=len(expected),
        manifest_records=len(manifest),pack=PACK,preserved_old_cards=True,preserved_old_native_rows=True,
        level_cap_note='33 from the authenticated V18 E227 runtime profiles; all ten skill flags, boosters and style corrections retained'))
    print('Prepared',len(expected),'packages;',len(manifest),'livedata files',flush=True)

if __name__=='__main__':main()
