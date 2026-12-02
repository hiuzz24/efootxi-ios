"""Publish current lineup and scheduled fixture cohesion to native Sprint views."""
from __future__ import annotations

from functools import lru_cache
import json
import os
from pathlib import Path
import struct

import native_cup_capability as native


CONTRACT = Path(__file__).resolve().parents[2]/'outputs/reference/sprint-native-display.json'
ANCHORS = (0x73bf4f4, 0x3fe5318, 0x7a2b5a4)
MAGIC = b'SPR2\0\0\0\0'


@lru_cache(maxsize=1)
def _contract():
    raw = CONTRACT.read_bytes()
    if len(raw) > 1024:
        raise ValueError('Invalid Sprint display contract size')
    doc = json.loads(raw)
    state = doc['state_va']
    if (doc['schema'] != 2 or bytes.fromhex(doc['magic']) != MAGIC
            or type(state) is not int or state % 16 or not 0 < state < 0x10000000
            or tuple(item['va'] for item in doc['anchors']) != ANCHORS):
        raise ValueError('Invalid Sprint display contract')
    anchors = [(item['va'], bytes.fromhex(item['expected'])) for item in doc['anchors']]
    if any(len(data) != 4 for _,data in anchors):
        raise ValueError('Invalid Sprint display anchor')
    return state, anchors


def publish(team, fixture, cohesion, *, fixture_cohesion=None):
    if fixture_cohesion is None:
        fixture_cohesion = cohesion
    if os.name != 'posix' or not all(type(value) is int for value in (team, fixture, cohesion, fixture_cohesion)):
        return False
    if not (0 < team < 1 << 18 and 0 < fixture < 1 << 16
            and 0 <= cohesion < 1 << 16 and 0 <= fixture_cohesion < 1 << 16):
        return False
    try:
        state, anchors = _contract()
        base, ranges = native._image_maps(native._maps(), allow_houdini=True)
        code = 'prefix' if any('x' in row[2] for row in ranges) else 'rodata'
        if (not native._covered(base,ranges,state,24,'state')
                or any(not native._covered(base,ranges,at,4,code) for at,_ in anchors)):
            return False
        fd = os.open('/proc/self/mem', os.O_RDWR | getattr(os, 'O_CLOEXEC', 0))
        try:
            if (os.pread(fd,8,base+state) != MAGIC
                    or any(os.pread(fd,4,base+at) != data for at,data in anchors)):
                return False
            match = (team << 32) | (fixture << 16)
            values = struct.pack('<QQ', match | cohesion, match | fixture_cohesion)
            return os.pwrite(fd, values, base+state+8) == len(values)
        finally:
            os.close(fd)
    except (AttributeError, OSError, KeyError, TypeError, ValueError):
        return False
