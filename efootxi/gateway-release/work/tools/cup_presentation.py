"""Competition-scoped presentation scheduling with durable restoration.

This is an independent state interface, not an Android/Unreal loader. Backends
must capture stable resource-selection identifiers, never process pointers,
and complete each operation before returning. Current old cooked candidates
fail readiness and leave the baseline selected.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import threading

MODES=frozenset(('UCL','WORLD_CUP','EURO'))
SLOTS=frozenset(('background','scoreboard','stadium'))
READY_REQUIREMENTS=('converted_for_target_engine','dependency_closure_verified',
                    'script_classes_verified','namespace_references_verified',
                    'native_selector_verified','restore_selection_verified')
MAX_JOURNAL_BYTES=65536


class PresentationError(ValueError):pass


@dataclass(frozen=True)
class MatchKey:
    mode:str
    instance:str
    game_id:int

    def __post_init__(self):
        if (not isinstance(self.mode,str) or self.mode not in MODES or not isinstance(self.instance,str) or len(self.instance)!=32
                or any(c not in '0123456789abcdef' for c in self.instance)
                or type(self.game_id) is not int or not 0<self.game_id<2**63):
            raise PresentationError('Invalid frozen cup match identity')

    @classmethod
    def from_game(cls,game):
        if not isinstance(game,dict):raise PresentationError('Frozen cup game required')
        return cls(game.get('mode'),game.get('instance'),game.get('game_id'))

    def document(self):return dict(mode=self.mode,instance=self.instance,game_id=self.game_id)


def _canonical(value):return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False)


def _selections(value):
    if (not isinstance(value,dict) or not value or not set(value)<=SLOTS or
            any(not isinstance(v,str) or not 0<len(v)<=2048 for v in value.values())):
        raise PresentationError('Stable resource-selection identifiers required')
    return copy.deepcopy(value)


def readiness(candidate,mode):
    """Trusted reviewed manifest only; native DTO fields cannot open this gate."""
    if not isinstance(candidate,dict) or candidate.get('mode')!=mode:
        return 'competition_mismatch'
    if candidate.get('schema')!='cup-presentation-ready-v1':return 'engine_conversion_not_verified'
    if (candidate.get('scope')!='competition_session' or candidate.get('runtime_enabled') is not True
            or candidate.get('target_version_code')!=311010101):
        return 'runtime_review_not_ready'
    if any(candidate.get(key) is not True for key in READY_REQUIREMENTS):
        return 'required_conversion_or_native_review_missing'
    try:assets=_selections(candidate.get('assets'))
    except PresentationError:return 'isolated_asset_selection_missing'
    prefix='/Game/Efootxi/Cups/'+mode+'/'
    if any(not v.startswith(prefix) or '..' in v.split('/') or '\\' in v for v in assets.values()):
        return 'assets_outside_competition_namespace'
    revision=candidate.get('revision')
    body={k:v for k,v in candidate.items() if k!='revision'}
    if revision!=hashlib.sha256(_canonical(body).encode()).hexdigest():return 'review_manifest_changed'
    return None


class FileJournal:
    """One private resource-state journal; no save database or profile files."""
    def __init__(self,path):self.path=Path(path)

    def load(self):
        if not self.path.exists():return None
        with self.path.open('rb') as stream:data=stream.read(MAX_JOURNAL_BYTES+1)
        if len(data)>MAX_JOURNAL_BYTES:raise PresentationError('Presentation journal exceeds limit')
        try:return json.loads(data)
        except (ValueError,UnicodeDecodeError) as error:raise PresentationError('Invalid presentation journal') from error

    def save(self,value):
        data=(_canonical(value)+'\n').encode()
        if len(data)>MAX_JOURNAL_BYTES:raise PresentationError('Presentation journal exceeds limit')
        self.path.parent.mkdir(parents=True,exist_ok=True)
        temporary=self.path.with_name(self.path.name+'.pending')
        with temporary.open('wb') as stream:
            stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,self.path)

    def clear(self):self.path.unlink(missing_ok=True)


class PresentationSession:
    """Serialize begin/end/recovery. A stale game cannot restore a newer game.

    backend.capture() returns stable selections; activate(mode, assets) and
    restore(selections) are synchronous. A failed restoration leaves the
    durable receipt intact and prevents subsequent resource activation.
    """
    def __init__(self,backend,journal,is_current):
        self.backend,self.journal,self.is_current=backend,journal,is_current
        self._lock=threading.RLock()
        self.recover()

    def _receipt(self):
        value=self.journal.load()
        if value is None:return None
        if (not isinstance(value,dict) or value.get('schema')!=1 or
                value.get('phase') not in ('prepared','active','restore_pending')):
            raise PresentationError('Invalid presentation restoration receipt')
        MatchKey.from_game(value.get('match'))
        _selections(value.get('baseline'))
        if not isinstance(value.get('bundle_revision'),str):raise PresentationError('Missing presentation revision')
        return value

    def _restore(self,receipt):
        pending=dict(receipt,phase='restore_pending')
        try:self.journal.save(pending)
        except Exception:
            # The previous prepared/active receipt is already durable. Even a
            # journal write failure must not prevent restoring the backend.
            self.backend.restore(copy.deepcopy(receipt['baseline']))
            raise
        try:self.backend.restore(copy.deepcopy(receipt['baseline']))
        except Exception as error:raise PresentationError('Presentation restore remains pending') from error
        # Clearing comes last: a crash during restore is safely replayed.
        self.journal.clear()

    def recover(self):
        with self._lock:
            receipt=self._receipt()
            if receipt is None:return False
            self._restore(receipt);return True

    def begin(self,game,candidate):
        key=MatchKey.from_game(game)
        with self._lock:
            if not self.is_current(key):
                return dict(state='rejected',match=key.document(),guard='not_current_match')
            candidate=copy.deepcopy(candidate)
            receipt=self._receipt()
            reason=readiness(candidate,key.mode)
            if (receipt and receipt['phase']=='active' and receipt['match']==key.document()
                    and not reason and receipt['bundle_revision']==candidate['revision']):
                return dict(state='active',match=key.document(),reused=True)
            if receipt:self._restore(receipt)
            if reason:return dict(state='baseline',match=key.document(),guard=reason)
            snapshot=_selections(self.backend.capture())
            receipt=dict(schema=1,phase='prepared',match=key.document(),baseline=snapshot,
                         bundle_revision=candidate['revision'])
            self.journal.save(receipt)
            try:
                self.backend.activate(key.mode,copy.deepcopy(candidate['assets']))
                self.journal.save(dict(receipt,phase='active'))
            except Exception:
                self._restore(receipt)
                raise
            return dict(state='active',match=key.document(),reused=False)

    def end(self,game):
        key=MatchKey.from_game(game)
        with self._lock:
            receipt=self._receipt()
            if receipt is None or receipt['match']!=key.document():return False
            self._restore(receipt);return True

    def leave_cups(self,outgoing_game):
        """Call before another mode takes ownership, with the outgoing match.

        An old queued exit cannot clear a newer competition's presentation.
        Startup recovery is the separate unconditional restoration operation.
        """
        return self.end(outgoing_game)
