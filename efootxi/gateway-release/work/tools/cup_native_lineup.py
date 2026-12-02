"""Publish the stock Game Plan restrictions for the three offline cups."""
from functools import lru_cache
import os

import native_cup_capability as native


ANCHORS = {
    0x7B81D48: (0xB4B0000, bytes.fromhex('aeb8e414')),
    0x7B82BEC: (0xB4B0100, bytes.fromhex('45b5e414')),
    0x330C408: (0xB4B0300, bytes.fromhex('300d049010020c9100021fd6')),
}


@lru_cache(maxsize=1)
def _available(pid):
    try:
        maps = native._maps()
        base, ranges = native._image_maps(maps, allow_houdini=True)
        kind = 'prefix' if any('x' in row[2] for row in ranges) else 'rodata'
        if not all(native._covered(base, ranges, address, len(code), kind)
                   and native._covered(base, ranges, target, 4, kind)
                   for address, (target, code) in ANCHORS.items()):
            return False
        fd = native._open_mem()
        try:
            return all(os.pread(fd, len(code), base + address) == code
                       for address, (_, code) in ANCHORS.items())
        finally:
            os.close(fd)
    except (AttributeError, OSError, ValueError):
        return False


def match_entry(mode, state):
    team = state['user_team_id'] if state else None
    # The stock CLUB predicate looks up Team.bin. A future logical club with
    # only a generic native carrier still uses the gateway's exact validation.
    enabled = (team is None or team < 1 << 18) and _available(os.getpid())
    entry_type = ('CLUB' if mode == 'UCL' else 'TEAM_NATIONAL') if enabled else 'NONE'
    return dict(entry_type=entry_type, entity_id_list=[team] if enabled and team is not None else [],
                extra_entity_id=[], player_num=11 if enabled else 0, range_low=0, range_high=0)
