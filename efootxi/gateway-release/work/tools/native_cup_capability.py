"""Read-only recognition of this process's complete native cup bridge.

The reference is covered by the normal protected reference-payload index.
A match means code/mapping recognition, never Android/football acceptance.
There is no process selector, arbitrary-address API, native call or memory write.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading

from game_language import _image_maps

CONTRACT = Path(__file__).resolve().parents[2]/'outputs/reference/native-cup-capability.json'
SOURCE_SHA256 = '28d32b4d69f9791e297bdf69fce267b2840e4b15e9b7cff5b366f31e91c1d3a0'
SIDE_SHA256 = 'b9e4a02e27d294881c34c3bc81d970abebeb919790e585837b301ae1b9e634d4'
MAX_DOCUMENT_BYTES, MAX_READ_BYTES, MAX_RVA = 1024*1024, 256*1024, 0x10000000
MAX_SPANS=256
SCHEMA3_DOCUMENT_BYTES=4*1024*1024
ELF_PREFIX = bytes.fromhex('7f454c460201010000000000000000000300b700')
_SHA = re.compile(r'[0-9a-f]{64}')


def _load_contract():
    with CONTRACT.open('rb') as stream:
        raw = stream.read(SCHEMA3_DOCUMENT_BYTES+1)
    if len(raw)>SCHEMA3_DOCUMENT_BYTES: raise ValueError('cup contract size')
    document=json.loads(raw)
    if document.get('schema')!=3 and len(raw)>MAX_DOCUMENT_BYTES:raise ValueError('legacy cup contract size')
    return document


def _integer(value, minimum, maximum):
    return type(value) is int and minimum<=value<=maximum


def validate_contract(document,feature='aggregate'):
    """Validate the bounded, protected schema; return approved read spans."""
    if isinstance(document,dict) and type(document.get('schema')) is int and document['schema']==3:
        try:from native_cup_capability_schema3 import validate
        except ImportError as error:raise ValueError('schema3 validator unavailable') from error
        return validate(document,feature)
    if (not isinstance(document,dict) or type(document.get('schema')) is not int or document['schema'] not in (1,2)
            or document.get('capability')!=('cup-native-extension-v3' if document['schema']==1 else 'cup-native-extension-v4')
            or document.get('abi')!='arm64-v8a' or document.get('elf_machine')!=183
            or document.get('source_sha256')!=SOURCE_SHA256):
        raise ValueError('cup contract identity')
    side = document.get('physical_side') or {}
    if (side.get('contract_sha256')!=SIDE_SHA256 or side.get('verified') is not True
            or side.get('side0')!='HOME' or side.get('side1')!='AWAY'):
        raise ValueError('cup physical side contract')
    proof = document.get('verification') or {}
    if (proof.get('coach_cases')!=42 or proof.get('aggregate_cases')!=106
            or proof.get('aggregate_real_unpacker_cases')!=8
            or proof.get('all_original_unwind_keys_preserved') is not True
            or proof.get('other_original_fde_targets_unchanged') is not True):
        raise ValueError('cup verification contract')
    if document['schema']==2 and (proof.get('cpu_cases')!=50 or proof.get('cpu_copy_cases')!=7
            or proof.get('helper_count')!=60 or proof.get('cpu_helper_count')!=28
            or proof.get('cpu_prefix_patch_count')!=10 or proof.get('cpu_runtime_observed') is not False):
        raise ValueError('CPU verification contract')
    for key in ('plan_sha256','verification_sha256'):
        if not isinstance(document.get(key),str) or not _SHA.fullmatch(document[key]):
            raise ValueError('cup provenance digest')
    serialized=json.dumps(proof,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode('ascii')
    if hashlib.sha256(serialized).hexdigest()!=document['verification_sha256']:
        raise ValueError('cup verification digest')
    if feature not in ('aggregate','cpu_roster'):raise ValueError('unknown native feature')
    selected=document
    size=0x800
    expected_counts=dict(elf=1,helper=32,prefix=27,original=4,rodata=1,physical_side=28)
    if feature=='cpu_roster':
        if document['schema']!=2:raise ValueError('no CPU feature')
        selected=(document.get('features') or {}).get(feature) or {}
        size=0x100
        expected_counts=dict(elf=1,helper=28,prefix=10,rodata=1,native=47)
    state = selected.get('state') or {}
    if (not _integer(state.get('offset'),0,MAX_RVA-size) or state['offset']%0x4000
            or state.get('bytes')!=size or state.get('permissions')!='rw-'):
        raise ValueError('cup state reservation')
    if feature=='cpu_roster' and (state.get('enable_offset')!=4 or state.get('quarantine_offset')!=60
            or state.get('admission_offset')!=56 or type(selected.get('configured_enabled')) is not bool
            or selected['configured_enabled'] is not proof.get('cpu_plan_configured_enabled')):
        raise ValueError('CPU mutable readiness contract')
    if feature=='cpu_roster':state=dict(state,configured_enabled=selected['configured_enabled'])
    spans = selected.get('spans')
    if not isinstance(spans,list) or not 1<=len(spans)<=MAX_SPANS:
        raise ValueError('cup read span budget')
    result=[];names=set();counts={};total=0
    for span in spans:
        if not isinstance(span,dict): raise ValueError('cup read span')
        name, category = span.get('name'),span.get('category')
        if not isinstance(name,str) or not 1<=len(name)<=128 or name in names:
            raise ValueError('cup span name')
        if category not in expected_counts:
            raise ValueError('cup span category')
        offset,size = span.get('offset'),span.get('bytes')
        if not _integer(size,1,MAX_READ_BYTES) or not _integer(offset,0,MAX_RVA-size):
            raise ValueError('cup span bounds')
        if not isinstance(span.get('expected'),str) or len(span['expected'])!=2*size:
            raise ValueError('cup span encoding')
        try: expected=bytes.fromhex(span['expected'])
        except (KeyError,TypeError,ValueError): raise ValueError('cup span bytes') from None
        if len(expected)!=size or hashlib.sha256(expected).hexdigest()!=span.get('sha256'):
            raise ValueError('cup span digest')
        if offset<state['offset']+state['bytes'] and state['offset']<offset+size:
            raise ValueError('cup code overlaps state')
        if category=='elf' and (offset!=0 or expected!=ELF_PREFIX):
            raise ValueError('cup ELF ABI')
        names.add(name);counts[category]=counts.get(category,0)+1;total+=size
        result.append((offset,expected,category))
    if total>MAX_READ_BYTES or counts!=expected_counts:
        raise ValueError('cup incomplete bridge coverage')
    # Redundant prefix/full-function spans must agree at their intersections.
    for index,(offset,expected,_) in enumerate(result):
        for other,content,_ in result[index+1:]:
            left,right=max(offset,other),min(offset+len(expected),other+len(content))
            if left<right and expected[left-offset:right-offset]!=content[left-other:right-other]:
                raise ValueError('cup overlapping evidence differs')
    return result,state


def _maps():
    with open('/proc/self/maps',encoding='utf8') as stream: result=stream.read(MAX_DOCUMENT_BYTES+1)
    if len(result)>MAX_DOCUMENT_BYTES:raise ValueError('cup maps size')
    return result


def _open_mem():
    return os.open('/proc/self/mem',os.O_RDONLY|getattr(os,'O_CLOEXEC',0))


def _covered(base,ranges,offset,size,kind):
    start,end=base+offset,base+offset+size
    for a,b,permissions,_,identity in sorted(ranges):
        if b<=start: continue
        if a>start: break
        allowed=('r' in permissions and len(permissions)==4 and permissions[3]=='p'
                 and identity[1]!='0')
        if kind=='state': allowed=allowed and 'w' in permissions and 'x' not in permissions
        else: allowed=allowed and 'w' not in permissions and (kind in ('elf','rodata','front','fde','cie','lsda','unwind_header','unwind_entry') or 'x' in permissions)
        if not allowed: return False
        start=min(end,b)
        if start==end: return True
    return False


class CapabilityChecker:
    """Dependency injection is for bounded mapped-memory tests, not wire input."""
    def __init__(self, *, contract_loader=_load_contract, maps_reader=_maps,
                 mem_open=_open_mem, mem_read=os.pread if hasattr(os,'pread') else None,
                 mem_close=os.close, pid_getter=os.getpid):
        self._contract_loader,self._maps_reader=contract_loader,maps_reader
        self._mem_open,self._mem_read,self._mem_close=mem_open,mem_read,mem_close
        self._pid_getter=pid_getter;self._pid=None;self._verified={}
        self._lock=threading.Lock()

    def is_available(self,feature='aggregate'):
        with self._lock:
            pid=self._pid_getter()
            if pid!=self._pid:self._pid,self._verified=pid,{}
            if feature not in ('aggregate','cpu_roster','widget'):return False
            if feature=='aggregate' and feature in self._verified:return True
            descriptor=None;available=False
            try:
                cached=self._verified.get(feature)
                if cached:
                    base,ranges,state=cached;spans=[]
                    if _image_maps(self._maps_reader())!=(base,ranges):raise ValueError('native mapping changed')
                else:
                    spans,state=validate_contract(self._contract_loader(),feature)
                    base,ranges=_image_maps(self._maps_reader())
                if (feature=='cpu_roster' or state.get('schema3')) and not state['configured_enabled']:return False
                states=state.get('all_states',[state])
                if (self._mem_read is not None and _covered(base,ranges,state['offset'],state['bytes'],'state')
                        and all(_covered(base,ranges,s['offset'],s['bytes'],'state') for s in states)
                        and all(_covered(base,ranges,offset,len(expected),kind) for offset,expected,kind in spans)):
                    descriptor=self._mem_open()
                    if all(self._mem_read(descriptor,len(expected),base+offset)==expected for offset,expected,_ in spans):
                        # Reject a mapping replacement/unload observed during the read.
                        available=_image_maps(self._maps_reader())==(base,ranges)
                        if available and state.get('schema3'):
                            available=all(self._mem_read(descriptor,len(expected),base+offset)==expected
                                for offset,expected in state['word_checks'])
                            if available:available=_image_maps(self._maps_reader())==(base,ranges)
                        elif available and feature=='cpu_roster':
                            # These words can change after recognition. A busy or
                            # quarantined owner must not make the gateway promise
                            # another full-CPU consumer; no positive state cache.
                            available=all(self._mem_read(descriptor,4,base+state['offset']+offset)==expected
                                for offset,expected in ((4,b'\1\0\0\0'),(56,b'\0'*4),(60,b'\0'*4)))
            except (OSError,ValueError,TypeError,KeyError,AttributeError,OverflowError):
                available=False
            finally:
                if descriptor is not None:
                    try:self._mem_close(descriptor)
                    except OSError:available=False
            if available and not state.get('schema3'):self._verified[feature]=(base,ranges,state)
            else:self._verified.pop(feature,None)
            return available


_checker=CapabilityChecker()


def is_available():
    return _checker.is_available()


def is_cpu_available():
    """CPU readiness is independent of the existing aggregate start guard."""
    return _checker.is_available('cpu_roster')


def is_widget_available():
    """Schema3 code/config recognition only; never a rendering acceptance claim."""
    return _checker.is_available('widget')
