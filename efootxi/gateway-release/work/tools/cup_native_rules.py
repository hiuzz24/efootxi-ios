"""Project only the match-environment members observed in the native parser.

Native 11.1.1 parser 0x7578bc8 independently reads exTime and pk strings.
Group-stage rules still use the activity cache. The knockout configuration
hook consumes the separate, identity-bound START records below.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re

NATIVE_SHA256 = '2cea0c85344d7d7f295aea1c2353621f02db78dbccd888a0a21a0508ac330659'
ENV_PARSER = dict(address='0x7578bc8', bytes=1636,
    sha256='50ab2c3687f023693c386b410bc447f52715caa2e855937424f73d3932161cac')
ENV_LAYOUT = {'condition_home':0,'condition_away':0x18,'cpu_level':0x30,
    'match_time':0x48,'injury':0x50,'ball_type':0x68,'exTime':0x70,'pk':0x88,
    'substitution_times':0xa0,'substitution':0xa4,'exSubstitution':0xa8,
    'limitTime':0xc0,'equalization':0xd8,'regulation':0xf0,'can_use_mobile_controller':0x108}


def event_environment(template, fixture):
    """Keep native settings and express a normal tie-break or direct shoot-out."""
    out = copy.deepcopy(template) if isinstance(template,dict) else {}
    extra = bool(fixture and fixture.get('needs_extra_time'))
    direct = bool(fixture and fixture.get('direct_group_penalties') is True)
    out.update(exTime='YES' if extra and not direct else 'NO',
               pk='YES' if extra or direct else 'NO')
    return out


def aggregate_hook_required(fixture):
    """Identify the second-leg cases single-match draw flags cannot express."""
    prior = fixture.get('aggregate') if isinstance(fixture,dict) else None
    return bool(fixture and fixture.get('needs_extra_time') and isinstance(prior,dict)
                and prior.get('home_goals') != prior.get('away_goals'))


def ui_context_payload(game):
    """Publish only frozen cup identity; never a resource path or ready flag."""
    from cup_service import EVENTS
    if not isinstance(game,dict) or game.get('mode') not in EVENTS:
        raise ValueError('invalid_cup_ui_mode')
    instance=game.get('instance');gid=game.get('game_id');fixture=game.get('match_context')
    if (not isinstance(instance,str) or not re.fullmatch('[0-9a-f]{32}',instance)
            or type(gid) is not int or not 0<gid<2**63 or not isinstance(fixture,dict)
            or not isinstance(fixture.get('stage'),str) or not fixture['stage']
            or game.get('fixture')!=fixture.get('id')):
        raise ValueError('invalid_cup_ui_frozen_identity')
    event=EVENTS[game['mode']][0 if fixture['stage'] in ('group','league') else 1]
    if game.get('native_event_id',event)!=event:
        raise ValueError('cup_ui_frozen_event_mismatch')
    return dict(schema=1,mode=game['mode'],instance=instance,game_id=gid,event_id=event)


def final_context_payload(game):
    """Project our frozen final/physical-side identity for a private consumer.

    This is not an official START field, a winner claim, or activation proof.
    In the 48-team format both medal games share one stage: only match 104
    decides the title. The native ending must independently observe a real
    decided winner on this same physical side before selecting a trophy.
    """
    out = ui_context_payload(game)
    fixture = game['match_context']
    side = game.get('user_side')
    if side not in ('HOME', 'AWAY'):
        raise ValueError('invalid_cup_final_physical_side')
    leg, legs = fixture.get('leg'), fixture.get('legs')
    if (type(leg) is not int or type(legs) is not int or not 1 <= leg <= legs <= 2):
        raise ValueError('invalid_cup_final_frozen_leg')
    mode, stage, mid = game['mode'], fixture['stage'], fixture['id']
    final = ((mode in ('EURO', 'UCL') and stage == 'final' and mid == 'final:1')
             or (mode == 'WORLD_CUP' and stage == 'medal_matches' and mid == 'medal_matches:104'))
    if final and (leg != 1 or legs != 1):
        raise ValueError('invalid_cup_final_frozen_leg')
    out.update(is_final=int(final), user_side=0 if side == 'HOME' else 1)
    return out


def binding_payload(game):
    """Project the first-leg score from the frozen fixture.

    The native bridge validates these project fields against its START identity.
    """
    if not isinstance(game, dict) or game.get('mode') != 'UCL':
        return None
    fixture = game.get('match_context')
    if not isinstance(fixture, dict) or fixture.get('leg') != 2 or fixture.get('legs') != 2:
        return None
    instance, gid = game.get('instance'), game.get('game_id')
    if (not isinstance(instance, str) or len(instance) != 32
            or any(c not in '0123456789abcdef' for c in instance)
            or type(gid) is not int or not 0 < gid < 2**63):
        raise ValueError('invalid_cup_native_binding_identity')
    if game.get('fixture') != fixture.get('id'):
        raise ValueError('conflicting_cup_native_binding_fixture')
    names = [fixture.get('id'), fixture.get('first_leg_id')]
    if (any(not isinstance(name, str) or not 0 < len(name.encode('utf8')) <= 128 for name in names)
            or names[0] == names[1] or game.get('user_side') not in ('HOME', 'AWAY')):
        raise ValueError('invalid_cup_native_binding_fixture')
    prior = fixture.get('aggregate')
    if (not isinstance(prior, dict) or any(type(prior.get(key)) is not int or not 0 <= prior[key] <= 100
            for key in ('home_goals', 'away_goals'))):
        raise ValueError('invalid_cup_native_binding_seed')
    out = dict(schema=1, game_id=gid, instance=instance, fixture=names[0], first_leg_fixture=names[1],
        competition='ucl', leg=2, physical_side=0 if game['user_side'] == 'HOME' else 1,
        seed_side0=prior['home_goals'], seed_side1=prior['away_goals'])
    out['snapshot_digest'] = hashlib.sha256(json.dumps(out, sort_keys=True,
        separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf8')).hexdigest()
    return out
