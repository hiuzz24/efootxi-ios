"""Installation identity and exact own-user views; no account/storage remapping.

Android uses public Chaquopy/Settings APIs and a noBackup nonce. Host callers
must provide a directory explicitly. Only the version/nonce file is persisted;
raw ANDROID_ID, account UID and fingerprints are never written to that file.
"""
from __future__ import annotations
from contextlib import contextmanager
from dataclasses import dataclass
import copy,errno,hashlib,json,os,re,secrets,stat,tempfile,threading,time
from pathlib import Path

FILE_NAME='installation-v1.json'
LOCK_NAME='installation.lock'
ANDROID_DIRECTORY='efootxi-lan-identity'
MAX_FILE_BYTES=512
_THREAD_LOCK=threading.Lock()
_HASH=re.compile(r'[0-9a-f]{64}\Z')
_NONCE=re.compile(r'[0-9a-f]{32}\Z')
_DOMAIN=b'efootxi/lan/installation/v1\0'


class IdentityError(ValueError):
    """Stable nonsecret error codes. Corrupt state is never silently replaced."""
    def __init__(self,code):self.code=code;super().__init__(code)


class AndroidUnavailable(IdentityError):
    """An ordinary host has no Android bridge; do not manufacture a device UID."""


@dataclass(frozen=True)
class InstallationIdentity:
    full_fingerprint:str
    native_uid:int

    def __post_init__(self):
        if (not isinstance(self.full_fingerprint,str) or not _HASH.fullmatch(self.full_fingerprint)
                or type(self.native_uid) is not int or not 1_000_000_000<=self.native_uid<2_000_000_000):
            raise IdentityError('invalid_installation_identity')

    @property
    def fingerprint(self):return self.full_fingerprint

    @property
    def uid(self):return self.native_uid


def android_application_context():
    try:from java import jclass
    except ImportError:
        error=IdentityError if 'ANDROID_ROOT' in os.environ else AndroidUnavailable
        raise error('android_bridge_unavailable') from None
    try:python=jclass('com.chaquo.python.Python')
    except Exception:
        error=IdentityError if 'ANDROID_ROOT' in os.environ else AndroidUnavailable
        raise error('android_bridge_unavailable') from None
    try:
        platform=python.getPlatform()
        app=platform.getApplication() if platform is not None else None
    except Exception:raise IdentityError('android_context_unavailable') from None
    if app is None:raise IdentityError('android_context_unavailable')
    return app


def _android_id(ctx):
    try:
        from java import jclass
        secure=jclass('android.provider.Settings$Secure')
        value=secure.getString(ctx.getContentResolver(),secure.ANDROID_ID)
        return None if value is None else str(value)
    except Exception:raise IdentityError('android_id_unavailable') from None


def _android_random(size):
    try:
        from java import jclass,jarray,jbyte
        value=jarray(jbyte)([0]*size)
        jclass('java.security.SecureRandom')().nextBytes(value)
        return bytes(int(v)&255 for v in value)
    except Exception:raise IdentityError('identity_random_unavailable') from None


def _inputs(root,ctx,android_id_reader,random_reader):
    if root is not None and not isinstance(root,(str,os.PathLike)):
        if ctx is not None:raise IdentityError('ambiguous_identity_context')
        ctx,root=root,None
    if root is not None:
        if ctx is not None:raise IdentityError('ambiguous_identity_context')
        directory=Path(root);aid=android_id_reader or (lambda:None);rng=random_reader or secrets.token_bytes
    else:
        ctx=android_application_context() if ctx is None else ctx
        try:
            base=Path(str(ctx.getNoBackupFilesDir().getAbsolutePath()))
            if not base.is_absolute() or base.as_posix().startswith('//'):raise ValueError()
            directory=base/ANDROID_DIRECTORY
        except Exception:raise IdentityError('identity_directory_unavailable') from None
        aid=android_id_reader or (lambda:_android_id(ctx));rng=random_reader or _android_random
    if directory.as_posix().startswith('//'):raise IdentityError('identity_directory_invalid')
    try:value=aid()
    except IdentityError:raise
    except Exception:raise IdentityError('android_id_unavailable') from None
    if value is None:value=''
    if not isinstance(value,str):raise IdentityError('invalid_android_id')
    try:raw=value.encode('utf8')
    except UnicodeError:raise IdentityError('invalid_android_id') from None
    if len(raw)>1024:raise IdentityError('invalid_android_id')
    return directory,raw,rng


def _identity(android_id,nonce):
    fingerprint=hashlib.sha256(_DOMAIN+len(android_id).to_bytes(4,'big')+android_id+nonce).hexdigest()
    return InstallationIdentity(fingerprint,_short_uid(fingerprint))


def _short_uid(fingerprint):return 1_000_000_000+int(fingerprint,16)%1_000_000_000


def _open_regular(path,flags):
    if path.is_symlink():raise IdentityError('identity_file_invalid')
    fd=os.open(path,flags|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0),0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):raise IdentityError('identity_file_invalid')
        return fd
    except BaseException:os.close(fd);raise


@contextmanager
def _file_lock(directory,deadline):
    fd=_open_regular(directory/LOCK_NAME,os.O_RDWR|os.O_CREAT);acquired=False
    try:
        size=os.fstat(fd).st_size
        if size==0:os.write(fd,b'\0');os.fsync(fd)
        elif size!=1:raise IdentityError('identity_lock_invalid')
        if os.name=='nt':
            import msvcrt
            def acquire():os.lseek(fd,0,os.SEEK_SET);msvcrt.locking(fd,msvcrt.LK_NBLCK,1)
            def release():os.lseek(fd,0,os.SEEK_SET);msvcrt.locking(fd,msvcrt.LK_UNLCK,1)
        else:
            import fcntl
            def acquire():fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            def release():fcntl.flock(fd,fcntl.LOCK_UN)
        while True:
            try:acquire();acquired=True;break
            except OSError as error:
                if error.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):raise
                remaining=deadline-time.monotonic()
                if remaining<=0:raise IdentityError('identity_busy') from None
                time.sleep(min(0.01,remaining))
        yield
    finally:
        try:
            if acquired:release()
        finally:os.close(fd)


def _object(pairs):
    result={}
    for key,value in pairs:
        if key in result:raise IdentityError('identity_corrupt')
        result[key]=value
    return result


def _read_nonce(path):
    fd=_open_regular(path,os.O_RDONLY)
    try:raw=os.read(fd,MAX_FILE_BYTES+1)
    finally:os.close(fd)
    try:
        if len(raw)>MAX_FILE_BYTES:raise IdentityError('identity_corrupt')
        value=json.loads(raw,object_pairs_hook=_object)
        if (not isinstance(value,dict) or set(value)!={'version','nonce'} or type(value['version']) is not int
                or value['version']!=1 or not isinstance(value['nonce'],str) or not _NONCE.fullmatch(value['nonce'])):
            raise IdentityError('identity_corrupt')
        return bytes.fromhex(value['nonce'])
    except (ValueError,UnicodeError):raise IdentityError('identity_corrupt') from None


def _random_nonce(reader,previous=None):
    for _ in range(8):
        try:value=reader(16)
        except IdentityError:raise
        except Exception:raise IdentityError('identity_random_unavailable') from None
        if not isinstance(value,bytes) or len(value)!=16:raise IdentityError('identity_random_invalid')
        if value!=previous:return value
    raise IdentityError('identity_random_repeated')


def _write_nonce(directory,nonce):
    raw=(json.dumps(dict(version=1,nonce=nonce.hex()),separators=(',',':'))+'\n').encode('ascii')
    fd,path=tempfile.mkstemp(prefix='.installation-v1.',suffix='.pending',dir=directory)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
        os.replace(path,directory/FILE_NAME)
        if os.name!='nt':
            fd=os.open(directory,os.O_RDONLY|getattr(os,'O_DIRECTORY',0))
            try:os.fsync(fd)
            finally:os.close(fd)
    finally:Path(path).unlink(missing_ok=True)


def _access(root,ctx,android_id_reader,random_reader,lock_timeout,expected=None):
    if type(lock_timeout) not in (int,float) or not 0<lock_timeout<=10:raise IdentityError('invalid_identity_timeout')
    directory,aid,rng=_inputs(root,ctx,android_id_reader,random_reader)
    deadline=time.monotonic()+lock_timeout
    if not _THREAD_LOCK.acquire(timeout=lock_timeout):raise IdentityError('identity_busy')
    try:
        if directory.is_symlink():raise IdentityError('identity_directory_invalid')
        directory.mkdir(mode=0o700,parents=True,exist_ok=True);directory=directory.resolve(strict=True)
        with _file_lock(directory,deadline):
            try:nonce=_read_nonce(directory/FILE_NAME)
            except FileNotFoundError:
                if expected is not None:raise IdentityError('identity_missing') from None
                nonce=_random_nonce(rng);_write_nonce(directory,nonce)
            current=_identity(aid,nonce)
            if expected is not None:
                if expected!=current.full_fingerprint:
                    if current.native_uid==_short_uid(expected):raise IdentityError('identity_stale')
                    return current
                new_nonce_seen=False
                for _ in range(8):
                    replacement=_random_nonce(rng)
                    if replacement==nonce:continue
                    new_nonce_seen=True;candidate=_identity(aid,replacement)
                    if candidate.native_uid==current.native_uid:continue
                    _write_nonce(directory,replacement);return candidate
                raise IdentityError('identity_uid_collision' if new_nonce_seen else 'identity_random_repeated')
            return current
    except IdentityError:raise
    except (OSError,ValueError,ImportError):raise IdentityError('identity_storage_unavailable') from None
    finally:_THREAD_LOCK.release()


def _ios_root(root,ctx):
    """iOS (x35): no Android Context. The iOS bridge names a per-install directory in its own
    support folder (never copied between phones); the random nonce alone makes the identity."""
    if root is not None or ctx is not None:return root
    value=os.environ.get('EFX_IOS_LAN_ROOT')
    if not value:return None
    try:
        from java import jclass  # noqa: F401  Android keeps its own identity.
        return None
    except ImportError:
        return value


def load_identity(root=None,*,ctx=None,android_id_reader=None,random_reader=None,lock_timeout=2.0):
    """Load/create one installation nonce. Host root is explicit; no device scan."""
    return _access(_ios_root(root,ctx),ctx,android_id_reader,random_reader,lock_timeout)


def rotate_identity(root=None,*,ctx=None,expected_fingerprint,android_id_reader=None,random_reader=None,lock_timeout=2.0):
    """CAS nonce rotation; stale expected returns latest without another write.

    Existing NativeIdentityView objects deliberately retain their old UID. The
    caller must reinitialize native login/session before adopting a new view.
    """
    if not isinstance(expected_fingerprint,str) or not _HASH.fullmatch(expected_fingerprint):raise IdentityError('invalid_expected_identity')
    return _access(_ios_root(root,ctx),ctx,android_id_reader,random_reader,lock_timeout,expected_fingerprint)


def _map(value,source,target,memo):
    if isinstance(value,(dict,list)):
        if id(value) in memo:return memo[id(value)]
        result={} if isinstance(value,dict) else [];memo[id(value)]=result
        if isinstance(value,dict):
            for key,item in value.items():
                # History/profile selectors carry the same account identity as
                # user_id. Leaving target_user_id in installation space makes
                # a query for oneself look like a foreign account after login.
                result[key]=(target if source and type(key) is str and key in ('user_id','target_user_id') and type(item) is int and item==source
                    else _map(item,source,target,memo))
        else:result.extend(_map(item,source,target,memo) for item in value)
        return result
    return copy.deepcopy(value,memo)


class NativeIdentityView:
    """Snapshot-based pure JSON projections; bind_account changes memory only."""
    def __init__(self,identity,*,account_uid=0):
        if not isinstance(identity,InstallationIdentity):raise IdentityError('invalid_installation_identity')
        self._identity=identity;self._lock=threading.Lock();self._account_uid=0;self.bind_account(account_uid)

    @property
    def native_uid(self):return self._identity.native_uid

    @property
    def full_fingerprint(self):return self._identity.full_fingerprint

    @property
    def account_uid(self):
        with self._lock:return self._account_uid

    def bind_account(self,uid):
        if type(uid) is not int or not 0<=uid<2**63:raise IdentityError('invalid_account_uid')
        with self._lock:self._account_uid=uid

    def to_account(self,value):
        uid=self.account_uid
        return _map(value,self.native_uid if uid else 0,uid,{})

    def to_native(self,value):return _map(value,self.account_uid,self.native_uid,{})
