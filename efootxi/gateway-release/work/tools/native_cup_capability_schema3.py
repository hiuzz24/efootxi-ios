"""Strict schema3 validation for an explicitly approved local test graph.

Pure protected-JSON validation. No file discovery, native generation, process
selector, memory access, native calls or writes live in this module.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import re
import struct

SOURCE_SHA256='28d32b4d69f9791e297bdf69fce267b2840e4b15e9b7cff5b366f31e91c1d3a0'
SIDE_SHA256='b9e4a02e27d294881c34c3bc81d970abebeb919790e585837b301ae1b9e634d4'
MAX_DOCUMENT_BYTES=4*1024*1024
MAX_READ_BYTES=1024*1024
MAX_SPANS=2048
MAX_HELPERS=512
MAX_RVA=0x10000000
FEATURES=('aggregate','cpu_roster','widget')
CATEGORIES={'elf','front','helper','prefix','original','native','rodata','physical_side',
            'fde','cie','lsda','unwind_header','unwind_entry'}
READONLY={'elf','front','rodata','fde','cie','lsda','unwind_header','unwind_entry'}
MANDATORY_SOURCES=('gateway/work/tools/native_cup_capability.py',
    'gateway/work/tools/native_cup_capability_schema3.py',
    'tools/export_native_cup_capability.py','docs/reference/cup-native-physical-side.json')
_SHA=re.compile(r'[0-9a-f]{64}\Z')
_NAME=re.compile(r'[A-Za-z0-9_./+-]{1,160}\Z')


def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True,allow_nan=False).encode('ascii')
def digest(value):return hashlib.sha256(canonical(value)).hexdigest()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def integer(value,low,high):return type(value) is int and low<=value<=high
def name(value):
    if not isinstance(value,str) or not _NAME.fullmatch(value) or any(p in ('','.','..') for p in value.split('/')):
        raise ValueError('schema3 unsafe identity')
    return value


def permissions(document):
    """Never reinterpret a review-only/forbidden plan as local approval."""
    if (document.get('allowed_for_local_test') is not True or document.get('assembly_input_allowed') is not True
            or document.get('activation_forbidden') is not False or document.get('scope')!='local-validation'
            or document.get('published') is not False or document.get('android_runtime_verified') is not False):
        raise ValueError('schema3 explicit local-test approval required')
    def walk(obj):
        if isinstance(obj,dict):
            for key,value in obj.items():
                if key in ('activation_forbidden','activationForbidden','assembly_forbidden') and value is not False:
                    raise ValueError('schema3 forbidden activation/assembly')
                if key=='assembly_input_allowed' and value is not True:
                    raise ValueError('schema3 assembly not allowed')
                walk(value)
        elif isinstance(obj,list):
            for value in obj:walk(value)
    walk(document)


def sources_checked(sources):
    if not isinstance(sources,dict) or not 4<=len(sources)<=512 or not set(MANDATORY_SOURCES)<=sources.keys():
        raise ValueError('schema3 complete producer sources required')
    for path,value in sources.items():
        name(path)
        if not isinstance(value,str) or not _SHA.fullmatch(value):raise ValueError('schema3 source digest')
    if sources[MANDATORY_SOURCES[-1]]!=SIDE_SHA256:raise ValueError('schema3 physical-side source digest')


def descriptor(span):
    return {k:span[k] for k in ('name','component','category','offset','bytes','sha256')}
def state_descriptor(state):
    return {k:state[k] for k in ('name','component','offset','bytes','permissions','sha256')}


def inspect_plan(plan):
    if (not isinstance(plan,dict) or plan.get('schema')!='cup-native-local-test-recognition-plan-v1'
            or plan.get('source_sha256')!=SOURCE_SHA256
            or not isinstance(plan.get('producer_schema'),str) or 'review' in plan['producer_schema'].lower()):
        raise ValueError('schema3 approved recognition plan identity')
    permissions(plan);sources_checked(plan.get('source_files'))
    graph=plan['recognition'];spans=graph['spans'];states=graph['states'];components=graph['components']
    if not isinstance(components,dict) or not 1<=len(components)<=64:raise ValueError('schema3 component budget')
    for component,row in components.items():
        name(component)
        if type(row.get('configured_enabled')) is not bool or not isinstance(row.get('source_files'),dict) or not row['source_files']:
            raise ValueError('schema3 component/source declaration')
        if any(plan['source_files'].get(p)!=v for p,v in row['source_files'].items()):
            raise ValueError('schema3 mixed component source')
    if not isinstance(spans,list) or not 1<=len(spans)<=MAX_SPANS:raise ValueError('schema3 span budget')
    by_name={};result=[];total=0
    for span in spans:
        if not isinstance(span,dict) or set(span)!={'name','component','category','offset','bytes','expected','sha256'}:
            raise ValueError('schema3 exact span record required')
        identity=name(span['name']);size=span['bytes'];offset=span['offset'];encoded=span['expected']
        if identity in by_name or span['component'] not in components or span['category'] not in CATEGORIES:
            raise ValueError('schema3 duplicate/orphan span')
        if not integer(size,1,MAX_READ_BYTES) or not integer(offset,0,MAX_RVA-size):raise ValueError('schema3 read bounds')
        if not isinstance(encoded,str) or len(encoded)!=size*2 or not re.fullmatch('[0-9a-f]+',encoded):raise ValueError('schema3 exact byte encoding')
        raw=bytes.fromhex(encoded)
        if sha(raw)!=span['sha256']:raise ValueError('schema3 span digest')
        by_name[identity]=span;result.append((offset,raw,span['category']));total+=size
    counts=dict(Counter(s['category'] for s in spans))
    if not 1<=counts.get('helper',0)<=MAX_HELPERS or counts.get('elf')!=1 or counts.get('unwind_header')!=1:
        raise ValueError('schema3 complete helper/header inventory')
    if total>MAX_READ_BYTES:raise ValueError('schema3 total read budget')
    for i,(offset,raw,_) in enumerate(result):
        for other,content,_ in result[i+1:]:
            first,last=max(offset,other),min(offset+len(raw),other+len(content))
            if first<last and raw[first-offset:last-offset]!=content[first-other:last-other]:raise ValueError('schema3 mixed overlapping bytes')
    if not isinstance(states,list) or not 1<=len(states)<=64:raise ValueError('schema3 state budget')
    state_by_name={};state_total=0
    for state in states:
        if set(state)!={'name','component','offset','bytes','permissions','initial','sha256'}:raise ValueError('schema3 exact state record')
        identity=name(state['name']);size=state['bytes'];offset=state['offset']
        if identity in state_by_name or state['component'] not in components or state['permissions']!='rw-' or not integer(size,4,65536) or not integer(offset,0,MAX_RVA-size) or offset%16:
            raise ValueError('schema3 independent RW state')
        initial=state['initial']
        if not isinstance(initial,str) or len(initial)!=2*size or not re.fullmatch('[0-9a-f]+',initial) or sha(bytes.fromhex(initial))!=state['sha256']:
            raise ValueError('schema3 initial state digest')
        if any(offset<s['offset']+s['bytes'] and s['offset']<offset+size for s in state_by_name.values()):raise ValueError('schema3 overlapping state')
        if any(offset<s['offset']+s['bytes'] and s['offset']<offset+size for s in spans):raise ValueError('schema3 code/metadata overlaps state')
        state_by_name[identity]=state;state_total+=size
    if state_total>256*1024:raise ValueError('schema3 total state budget')
    # The selected front table is itself recognized; an old appended table or
    # another component's address cannot borrow the front-PHDR attestation.
    front=graph['front_phdr'];header=by_name[front['header_span']];table=by_name[front['table_span']]
    raw=bytes.fromhex(header['expected']);phdr=bytes.fromhex(table['expected'])
    if (header['category']!='elf' or header['offset']!=0 or len(raw)!=64 or raw[:6]!=b'\x7fELF\x02\x01'
            or struct.unpack_from('<HH',raw,16)!=(3,183) or struct.unpack_from('<Q',raw,32)[0]!=64
            or struct.unpack_from('<H',raw,54)[0]!=56 or table['category']!='front' or table['offset']!=64
            or len(phdr)!=56*struct.unpack_from('<H',raw,56)[0] or front.get('validated') is not True):
        raise ValueError('schema3 exact front-PHDR binding')
    loads=[]
    for at in range(0,len(phdr),56):
        record=struct.unpack_from('<IIQQQQQQ',phdr,at)
        if record[0]!=1:continue
        flags=record[1];address=record[3];size=record[6]
        if flags not in (4,5,6) or not integer(size,1,MAX_RVA) or not integer(address,0,MAX_RVA-size):raise ValueError('schema3 bounded W^X LOAD')
        loads.append(dict(offset=address,bytes=size,permissions={4:'r--',5:'r-x',6:'rw-'}[flags]))
    if canonical(graph['loads'])!=canonical(loads) or len(loads)>64:raise ValueError('schema3 LOAD layout differs')
    for span in spans:
        allowed=('r--','r-x') if span['category'] in READONLY else ('r-x',)
        if not any(r['offset']<=span['offset'] and span['offset']+span['bytes']<=r['offset']+r['bytes'] and r['permissions'] in allowed for r in loads):
            raise ValueError('schema3 span outside its typed LOAD')
    for state in states:
        if not any(r['offset']<=state['offset'] and state['offset']+state['bytes']<=r['offset']+r['bytes'] and r['permissions']=='rw-' for r in loads):raise ValueError('schema3 state outside RW LOAD')
    # Read only the index header and the selected8-byte entries, never the old
    # full EH index. Every emitted helper/override owns exactly one entry/FDE.
    unwind=graph['unwind'];owners={s['name'] for s in spans if s['category'] in ('helper','original')}
    if not isinstance(unwind,list) or {r['owner'] for r in unwind}!=owners or len(unwind)!=len(owners):raise ValueError('schema3 incomplete unwind owners')
    eh=next(s for s in spans if s['category']=='unwind_header');ehraw=bytes.fromhex(eh['expected'])
    if len(ehraw)!=12 or ehraw[:4]!=b'\x01\x1b\x03\x3b':raise ValueError('schema3 unwind header encoding')
    entries=struct.unpack_from('<I',ehraw,8)[0];referenced={'fde':set(),'cie':set(),'lsda':set(),'unwind_entry':set()}
    index_end=eh['offset']+12+entries*8
    if index_end>MAX_RVA or not any(r['offset']<=eh['offset'] and index_end<=r['offset']+r['bytes'] and r['permissions'] in ('r--','r-x') for r in loads):
        raise ValueError('schema3 declared unwind index extent outside RO LOAD')
    selected_entries=[]
    for record in unwind:
        owner=by_name[record['owner']];fde=by_name[record['fde']];cie=by_name[record['cie']];entry=by_name[record['index']]
        if fde['component']!=owner['component'] or entry['component']!=owner['component']:
            raise ValueError('schema3 unwind metadata belongs to another component')
        for category,span in (('fde',fde),('cie',cie),('unwind_entry',entry)):
            if span['category']!=category:raise ValueError('schema3 wrong unwind category')
            referenced[category].add(span['name'])
        index=(entry['offset']-eh['offset']-12)
        if entry['bytes']!=8 or index<0 or index%8 or index//8>=entries or struct.unpack('<ii',bytes.fromhex(entry['expected']))!=(owner['offset']-eh['offset'],fde['offset']-eh['offset']):
            raise ValueError('schema3 wrong selected unwind entry')
        selected_entries.append((index,owner['offset']))
        data=bytes.fromhex(fde['expected'])
        if len(data)<16 or struct.unpack_from('<I',data)[0]+4!=len(data) or fde['offset']+4-struct.unpack_from('<I',data,4)[0]!=cie['offset'] or fde['offset']+8+struct.unpack_from('<i',data,8)[0]!=owner['offset'] or struct.unpack_from('<I',data,12)[0]!=owner['bytes']:
            raise ValueError('schema3 FDE owner/CIE mismatch')
        if record.get('lsda') is not None:
            lsda=by_name[record['lsda']]
            if lsda['category']!='lsda' or lsda['component']!=owner['component']:raise ValueError('schema3 wrong LSDA owner')
            referenced['lsda'].add(lsda['name'])
    ordered=sorted(selected_entries)
    if any(a[0]>=b[0] or a[1]>=b[1] for a,b in zip(ordered,ordered[1:])):
        raise ValueError('schema3 selected unwind keys not sorted/unique')
    for category,names in referenced.items():
        if names!={s['name'] for s in spans if s['category']==category}:raise ValueError('schema3 orphan unwind metadata')
    features=graph['features']
    if not isinstance(features,dict) or 'aggregate' not in features or set(features)-set(FEATURES):raise ValueError('schema3 explicit known features')
    for feature,row in features.items():
        state=state_by_name[row['state']];component=components[state['component']]
        if type(row.get('configured_enabled')) is not bool or row['configured_enabled'] is not component['configured_enabled']:
            raise ValueError('schema3 feature/component enable mismatch')
        words=row['words']
        if not isinstance(words,list) or len(words)>16:raise ValueError('schema3 bounded readiness words')
        roles=set()
        for word in words:
            role=word['role'];offset=word['offset'];expected=word['expected']
            if role not in ('enable','admission','quarantine') or role in roles or not integer(offset,0,state['bytes']-4) or offset%4 or not isinstance(expected,str) or not re.fullmatch('[0-9a-f]{8}',expected):raise ValueError('schema3 readiness word')
            roles.add(role);value=struct.unpack('<I',bytes.fromhex(expected))[0]
            if value!=(int(row['configured_enabled']) if role=='enable' else 0):raise ValueError('schema3 enable/quarantine expectation')
            if state['initial'][offset*2:(offset+4)*2]!=expected:raise ValueError('schema3 readiness differs from composed initial state')
        if feature=='cpu_roster' and {(w['role'],w['offset']) for w in words}!={('enable',4),('admission',56),('quarantine',60)}:
            raise ValueError('schema3 CPU readiness ABI mismatch')
        if feature=='widget' and 'enable' not in roles:raise ValueError('schema3 widget enable word required')
    configuration=plan['local_test_configuration']
    if (configuration.get('scope')!='local-validation' or configuration.get('published') is not False
            or configuration.get('runtime_gate_bypassed') is not False
            or not isinstance(configuration.get('before_plan_sha256'),str) or not _SHA.fullmatch(configuration['before_plan_sha256'])
            or not isinstance(configuration.get('changes'),list) or len(configuration['changes'])>2):
        raise ValueError('schema3 explicit bounded local configuration proof')
    changed_features=set()
    for change in configuration['changes']:
        feature=change['feature']
        if feature not in ('cpu_roster','widget') or feature in changed_features or feature not in features:
            raise ValueError('schema3 unapproved configuration feature')
        target=features[feature];state=state_by_name[target['state']]
        if (not target['configured_enabled'] or change.get('state')!=state['name'] or change.get('offset')!=4
                or change.get('before')!='00000000' or change.get('after')!='01000000'
                or state['initial'][8:16]!='01000000' or change.get('after_state_sha256')!=state['sha256']):
            raise ValueError('schema3 exact local enable-word change required')
        before=bytearray.fromhex(state['initial']);before[4:8]=b'\0'*4
        if change.get('before_state_sha256')!=sha(before):raise ValueError('schema3 source state differs beyond enable word')
        changed_features.add(feature)
    if changed_features!={f for f,r in features.items() if f in ('cpu_roster','widget') and r['configured_enabled']}:
        raise ValueError('schema3 configured feature lacks explicit local change')
    records={}
    for component,row in components.items():
        own=[s for s in spans if s['component']==component];own_states=[s for s in states if s['component']==component]
        if not own:raise ValueError('schema3 empty/omitted component')
        records[component]=dict(configured_enabled=row['configured_enabled'],source_files=row['source_files'],
            spans=sorted((descriptor(s) for s in own),key=lambda x:x['name']),
            states=sorted((state_descriptor(s) for s in own_states),key=lambda x:x['name']))
    binding=dict(plan_sha256=digest(plan),source_sha256=SOURCE_SHA256,source_files_sha256=digest(plan['source_files']),
        recognition_sha256=digest(graph),component_records=records,counts=counts,
        configuration_sha256=digest(configuration),
        span_records=sorted((descriptor(s) for s in spans),key=lambda x:x['name']),
        state_records=sorted((state_descriptor(s) for s in states),key=lambda x:x['name']))
    return result,state_by_name,binding


def _validate(document,feature='aggregate'):
    if (not isinstance(document,dict) or document.get('schema')!=3 or document.get('capability')!='cup-native-local-test-v1'
            or document.get('abi')!='arm64-v8a' or document.get('elf_machine')!=183 or feature not in FEATURES):
        raise ValueError('schema3 contract identity')
    if len(canonical(document))>MAX_DOCUMENT_BYTES:raise ValueError('schema3 document budget')
    plan=document['plan'];spans,states,binding=inspect_plan(plan)
    if document['source_files']!=plan['source_files']:raise ValueError('schema3 mixed producer files')
    side=document['physical_side']
    if (side.get('contract_sha256')!=SIDE_SHA256 or side.get('verified') is not True or side.get('side0')!='HOME' or side.get('side1')!='AWAY'):
        raise ValueError('schema3 physical-side provenance')
    pins=[{k:s[k] for k in ('offset','bytes','sha256')} for s in plan['recognition']['spans'] if s['category']=='physical_side']
    if canonical(sorted(pins,key=lambda x:x['offset']))!=canonical(side['functions']) or len(pins)!=28:raise ValueError('schema3 complete physical-side functions')
    composition=document['composition'];readback=document['readback']
    for proof,kind in ((composition,'cup-native-local-composition-proof-v1'),(readback,'cup-native-local-readback-proof-v1')):
        permissions(proof)
        if proof.get('schema')!=kind or any(canonical(proof.get(k))!=canonical(v) for k,v in binding.items()):raise ValueError('schema3 component/readback evidence mismatch')
        for key in ('complete_inventory','one_original_source','one_composition','front_phdr_verified','all_original_unwind_keys_preserved','other_original_fde_targets_unchanged'):
            if proof.get(key) is not True:raise ValueError('schema3 missing complete composition evidence')
    if readback.get('composition_sha256')!=digest(composition):raise ValueError('schema3 readback from another composition')
    if document.get('plan_sha256')!=binding['plan_sha256'] or document.get('composition_sha256')!=digest(composition) or document.get('readback_sha256')!=digest(readback):raise ValueError('schema3 proof digest')
    selected=plan['recognition']['features'][feature];state=states[selected['state']]
    words=[(state['offset']+w['offset'],bytes.fromhex(w['expected'])) for w in selected['words']]
    if sum(len(raw) for _,raw,_ in spans)+sum(len(raw) for _,raw in words)>MAX_READ_BYTES:raise ValueError('schema3 readiness read budget')
    result=dict(offset=state['offset'],bytes=state['bytes'],permissions='rw-',configured_enabled=selected['configured_enabled'],
        schema3=True,all_states=[{k:s[k] for k in ('offset','bytes','permissions')} for s in states.values()],word_checks=words)
    return spans,result


def validate(document,feature='aggregate'):
    try:return _validate(document,feature)
    except (KeyError,TypeError,AttributeError,IndexError,struct.error,OverflowError,RecursionError) as error:
        raise ValueError('schema3 malformed protected contract') from error
