"""Apply the PES - No Public changes to a CHECKOUT COPY of pes2027-mod (never commit them to a public repo).

    python apply_pnp_patch.py <path-to-pes2027-mod-checkout>

Everything new is inside #ifdef PES_NO_PUBLIC, so a build without -DPES_NO_PUBLIC is byte-for-byte the
offline dylib behaviour. Build the online dylib with: -DEFOOTXI_IOS -DPES_NO_PUBLIC (see HUONG-DAN-GEMINI.md).
"""
import shutil
import sys
from pathlib import Path

repo = Path(sys.argv[1]).resolve()
mm = repo / "ios" / "ZiruOffline.mm"
src = mm.read_text(encoding="utf-8")
if "PES_NO_PUBLIC" in src:
    sys.exit("Da va roi (ZiruOffline.mm da co PES_NO_PUBLIC).")


def swap(old, new, count=1):
    global src
    n = src.count(old)
    if n != count:
        sys.exit("Khong tim thay dung %d cho can sua (thay %d): %r" % (count, n, old[:80]))
    src = src.replace(old, new)


# 1. watermark text: "Zero??" in the private build, unchanged offline
swap('#define ZIRU_MOD_VERSION "1.1.1"\n', '''#define ZIRU_MOD_VERSION "1.1.1"
#ifdef PES_NO_PUBLIC
#define ZIRU_WATERMARK @"⚡ Zero??"
#define ZIRU_WATERMARK_KEY @"Zero??"
#else
#define ZIRU_WATERMARK @"⚡ Made by iOSVN"
#define ZIRU_WATERMARK_KEY @"Made by iOSVN"
#endif
''')
swap('![self.watermarkLabel.text containsString:@"Made by iOSVN"]) {',
     '![self.watermarkLabel.text containsString:ZIRU_WATERMARK_KEY]) {')
swap('NSLog(@"[CRITICAL ERROR] Integrity failure: Watermark Made by iOSVN was modified or removed.");',
     'NSLog(@"[CRITICAL ERROR] Integrity failure: Watermark %@ was modified or removed.", ZIRU_WATERMARK_KEY);')
swap('self.watermarkLabel.text = @"⚡ Made by iOSVN";', 'self.watermarkLabel.text = ZIRU_WATERMARK;')

# 2. STUN redirect (after fishhook, before the file I/O hooks)
swap('// ---------------------------------------------------------------- file I/O interception & BLV protection\n', '''#ifdef PES_NO_PUBLIC
#include "PnpStun.inc"
// Reads stun_host / stun_port from PESmobile.app/efootxi/online.json (written by build_online_ipa.py).
static void pnpInstallStun() {
  NSString* path = [NSBundle.mainBundle.bundlePath stringByAppendingPathComponent:@"efootxi/online.json"];
  NSData* data = [NSData dataWithContentsOfFile:path];
  NSDictionary* cfg = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
  NSString* host = [cfg isKindOfClass:NSDictionary.class] ? cfg[@"stun_host"] : nil;
  int port = [cfg isKindOfClass:NSDictionary.class] ? [cfg[@"stun_port"] intValue] : 0;
  if (![host isKindOfClass:NSString.class] || !pnpstun::configure(host.UTF8String, port)) {
    ZLog(@"[PNP] STUN redirect OFF (online.json missing stun_host IPv4)");
    return;
  }
  pnpstun::real_gai = (int (*)(const char*, const char*, const struct addrinfo*, struct addrinfo**))dlsym(RTLD_DEFAULT, "getaddrinfo");
  pnpstun::real_ghn = (struct hostent * (*)(const char*))dlsym(RTLD_DEFAULT, "gethostbyname");
  pnpstun::real_sendto = (ssize_t (*)(int, const void*, size_t, int, const struct sockaddr*, socklen_t))dlsym(RTLD_DEFAULT, "sendto");
  pnpstun::real_recvfrom = (ssize_t (*)(int, void*, size_t, int, struct sockaddr*, socklen_t*))dlsym(RTLD_DEFAULT, "recvfrom");
  struct z_rebinding stun[] = {
    {"getaddrinfo", (void*)pnpstun::hook_gai, nullptr},
    {"gethostbyname", (void*)pnpstun::hook_ghn, nullptr},
    {"sendto", (void*)pnpstun::hook_sendto, nullptr},
    {"recvfrom", (void*)pnpstun::hook_recvfrom, nullptr},
  };
  z_rebind_symbols(stun, sizeof(stun) / sizeof(stun[0]));
  ZLog(@"[PNP] STUN *.stun.service.konami.net -> %@:%d", host, port ?: 3478);
}
#endif

// ---------------------------------------------------------------- file I/O interception & BLV protection
''')
swap('''    z_rebind_symbols(rebindings, sizeof(rebindings) / sizeof(rebindings[0]));
''', '''    z_rebind_symbols(rebindings, sizeof(rebindings) / sizeof(rebindings[0]));
#ifdef PES_NO_PUBLIC
    pnpInstallStun();
#endif
''')
mm.write_text(src, encoding="utf-8")
shutil.copyfile(Path(__file__).with_name("PnpStun.inc"), repo / "ios" / "PnpStun.inc")
wf = repo / ".github" / "workflows"
if wf.is_dir():
    for old in wf.glob("*.yml"):
        old.unlink()          # the public workflows publish releases; the private copy only builds
    shutil.copyfile(Path(__file__).with_name("pnp-build.yml"), wf / "pnp-build.yml")
print("XONG: da va ios/ZiruOffline.mm, them ios/PnpStun.inc, workflow chi con pnp-build.yml")
