#!/usr/bin/env python3
"""PES - No Public: temporary TLS front for TURN, to see what the game's TURN client really sends.

Terminates TLS on 0.0.0.0:5349 with the TURN certificate, forwards the plain STUN/TURN stream to
coturn's TCP port, and writes one JSON line per STUN message (both directions) to the log file.
Passwords never cross the wire (TURN uses MESSAGE-INTEGRITY), and the NONCE/MI values are not logged.
Run: sudo timeout 600 python3 pnp_turn_tls_log.py   (Ctrl+C or the timeout stops it)
"""
import asyncio, json, os, ssl, struct, sys, time

LISTEN = ("0.0.0.0", int(os.environ.get("PNP_LISTEN_PORT", 5349)))
UP_PORT = int(os.environ.get("PNP_UPSTREAM_PORT", 3478))
CERT = os.environ.get("PNP_CERT", "/etc/pes-no-public/cert.pem")
KEY = os.environ.get("PNP_KEY", "/etc/pes-no-public/key.pem")
LOG = sys.argv[1] if len(sys.argv) > 1 else "/home/ubuntu/turnlog.jsonl"

METHODS = {1: "BINDING", 3: "ALLOCATE", 4: "REFRESH", 6: "SEND", 7: "DATA", 8: "CREATE_PERMISSION", 9: "CHANNEL_BIND"}
CLASSES = {0: "request", 1: "indication", 2: "success", 3: "error"}
ATTRS = {0x0006: "USERNAME", 0x0008: "MESSAGE-INTEGRITY", 0x0009: "ERROR-CODE", 0x000c: "CHANNEL-NUMBER",
         0x000d: "LIFETIME", 0x0012: "XOR-PEER-ADDRESS", 0x0013: "DATA", 0x0014: "REALM", 0x0015: "NONCE",
         0x0016: "XOR-RELAYED-ADDRESS", 0x0019: "REQUESTED-TRANSPORT", 0x001a: "DONT-FRAGMENT",
         0x0020: "XOR-MAPPED-ADDRESS", 0x8022: "SOFTWARE", 0x8028: "FINGERPRINT", 0x802f: "ORIGIN",
         0x8030: "MOBILITY-TICKET"}
SHOW = {"USERNAME", "REALM", "SOFTWARE", "ORIGIN", "LIFETIME", "REQUESTED-TRANSPORT", "ERROR-CODE"}
out = open(LOG, "a", buffering=1)


def log(**kw):
    kw["t"] = round(time.time(), 3)
    out.write(json.dumps(kw, ensure_ascii=False) + "\n")


def describe(msg):
    mtype, length = struct.unpack("!HH", msg[:4])
    method = (mtype & 0x000F) | ((mtype & 0x00E0) >> 1) | ((mtype & 0x3E00) >> 2)
    cls = ((mtype >> 4) & 1) | ((mtype >> 7) & 2)
    attrs, i = [], 20
    while i + 4 <= len(msg):
        at, al = struct.unpack("!HH", msg[i:i + 4])
        val = msg[i + 4:i + 4 + al]
        name = ATTRS.get(at, hex(at))
        item = {"a": name, "len": al}
        if name == "ERROR-CODE" and al >= 4:
            item["v"] = "%d%02d %s" % (val[2] & 7, val[3], val[4:].decode("latin-1"))
        elif name in ("LIFETIME",) and al == 4:
            item["v"] = struct.unpack("!I", val)[0]
        elif name == "REQUESTED-TRANSPORT" and al >= 1:
            item["v"] = val[0]
        elif name in SHOW:
            item["v"] = val.decode("latin-1")
        attrs.append(item)
        i += 4 + al + ((4 - al % 4) % 4)
    return {"m": METHODS.get(method, hex(method)), "c": CLASSES[cls], "type": hex(mtype), "len": length,
            "tid": msg[8:20].hex()[:8], "attrs": attrs}


async def pump(reader, writer, direction, peer):
    buf = b""
    try:
        while True:
            data = await reader.read(65536)
            if not data:
                break
            writer.write(data)
            await writer.drain()
            buf += data
            while len(buf) >= 4:
                first = buf[0]
                if first < 0x40:                       # STUN message
                    if len(buf) < 20:
                        break
                    n = 20 + struct.unpack("!H", buf[2:4])[0]
                    if len(buf) < n:
                        break
                    log(dir=direction, peer=peer, **describe(buf[:n]))
                elif 0x40 <= first < 0x80:              # ChannelData (padded to 4 over TCP)
                    ln = struct.unpack("!H", buf[2:4])[0]
                    n = 4 + ln + ((4 - ln % 4) % 4)
                    if len(buf) < n:
                        break
                    log(dir=direction, peer=peer, m="CHANNEL_DATA", ch=hex(struct.unpack("!H", buf[:2])[0]), len=ln)
                else:
                    log(dir=direction, peer=peer, m="UNKNOWN_BYTES", head=buf[:16].hex())
                    n = len(buf)
                buf = buf[n:]
    except Exception as error:
        log(dir=direction, peer=peer, m="PUMP_ERROR", error=repr(error))
    finally:
        try:
            writer.close()
        except Exception:
            pass


async def handle(creader, cwriter):
    peer = "%s:%d" % cwriter.get_extra_info("peername")[:2]
    tls = cwriter.get_extra_info("ssl_object")
    log(dir="conn", peer=peer, tls=tls.version() if tls else None, cipher=tls.cipher()[0] if tls else None)
    try:
        sreader, swriter = await asyncio.open_connection(UPSTREAM, UP_PORT)
    except Exception as error:
        log(dir="conn", peer=peer, m="UPSTREAM_FAILED", error=repr(error))
        cwriter.close()
        return
    await asyncio.gather(pump(creader, swriter, "C>S", peer), pump(sreader, cwriter, "S>C", peer))
    log(dir="conn", peer=peer, m="CLOSED")


async def main():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(CERT, KEY)
    server = await asyncio.start_server(handle, *LISTEN, ssl=ctx)
    log(dir="start", listen=LISTEN, upstream=UPSTREAM)
    print("dang nghe TLS %s:%d -> coturn %s:%d, log: %s" % (LISTEN + (UPSTREAM, UP_PORT, LOG)), flush=True)
    async with server:
        await server.serve_forever()


def private_ip():
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(("1.1.1.1", 53))
    ip = s.getsockname()[0]
    s.close()
    return ip


UPSTREAM = os.environ.get("PNP_UPSTREAM") or private_ip()
try:
    asyncio.run(main())
except KeyboardInterrupt:
    pass
