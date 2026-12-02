"""Build isolated CPU squads from official assignments and reviewed card choices.

This module owns no inventory and never develops cards. A successful binding
means its source identity and native JSON/index layout have been checked; it
does not mean the squad has already been observed in a running game.
"""
from __future__ import annotations

import copy
import hashlib
import json

from player_identity import PERSON_MASK, lineup_person_id

UNSET = 255
PLAYER_SERIAL_BASE = 97_000_000_000_000_000
COACH_SERIAL_BASE = 98_000_000_000_000_000


class BindingError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def player_identity(team_id, card_id, slot):
    # CPU-only wire references, disjoint from the existing AI serial namespace.
    # These are never written to inventory or treated as an owned copy.
    return dict(id=int(card_id),serial=PLAYER_SERIAL_BASE+team_id*100+slot+1)


def coach_identity(team_id, coach_id):
    return dict(id=int(coach_id),serial=COACH_SERIAL_BASE+team_id)


def _parameters(value):
    if (not isinstance(value,list) or len(value)!=147
            or any(type(item)is not int for item in value)):
        raise BindingError('incomplete_native_147_parameters')
    return list(value)


def _geometry(tactics):
    variants=tactics.get('variants') if isinstance(tactics,dict) else None
    if (not isinstance(variants,list) or len(variants)!=2
            or not tactics.get('paired_geometry_equal')
            or variants[0].get('slots')!=variants[1].get('slots')):
        raise BindingError('reviewed_single_official_formation_unavailable')
    slots=variants[0]['slots']
    if not isinstance(slots,list) or [row.get('index')for row in slots]!=list(range(11)):
        raise BindingError('invalid_official_formation_slots')
    geometry=[]
    for row in slots:
        role,x,y=(row.get(key)for key in ('role','position_x','position_y'))
        if (type(role)is not int or not 0<=role<=12 or type(x)is not int or not 0<=x<=52
                or type(y)is not int or not 0<=y<=104):
            raise BindingError('invalid_official_formation_geometry')
        geometry.append(dict(role=role,position_x=x,position_y=y))
    return geometry


def _gameplan(template, geometry, assignments, coach, *, set_piece_mapping=None):
    try:
        source=template['squad_data']['squad_gameplan']
        single=next(row for row in source['formation'] if row.get('use_multi_formation')=='NO')
        settings=source['match_plan_settings']
    except (KeyError,TypeError,StopIteration) as error:
        raise BindingError('missing_reviewed_native_gameplan_template') from error
    if (not isinstance(settings,dict) or not isinstance(settings.get('set_piece_taker'),list)
            or len(settings['set_piece_taker'])!=6):
        raise BindingError('unknown_native_set_piece_shape')
    style=coach.get('team_style')
    if type(style)is not int or not 0<=style<=5:
        raise BindingError('missing_exact_coach_team_style')
    out=copy.deepcopy(source)
    formation=copy.deepcopy(single)
    formation.update(formation_offensive=copy.deepcopy(geometry),formation_defensive=copy.deepcopy(geometry),
                     use_multi_formation='NO',is_position_edited=['NO','NO'],team_style=style,
                     coach_link_data=[])
    # The inspected template's neutral instruction shape is reused; no old
    # player indices or enabled individual instructions survive the binding.
    instructions=formation.get('team_tactics')
    if not isinstance(instructions,list) or any(not isinstance(row,dict) for row in instructions):
        raise BindingError('unknown_native_team_tactics_shape')
    for row in instructions:
        if row.get('value_id')!=[0,0] or row.get('data')!=[255,255]:
            raise BindingError('native_template_individual_tactics_not_neutral')
    out['formation']=[copy.deepcopy(formation) for _ in source['formation']]
    count=len(assignments)
    out['match_plan_settings']['order']=list(range(count))+[UNSET]*(40-count)
    captains=[row['slot']for row in assignments if row.get('captain')is True]
    if len(captains)!=1:
        raise BindingError('official_captain_not_unique')
    out['match_plan_settings']['captain']=captains[0]
    out['match_plan_settings']['df_overlap_setplay']=[UNSET]*len(settings.get('df_overlap_setplay',[]))
    mapping=[None]*6 if set_piece_mapping is None else set_piece_mapping
    if (not isinstance(mapping,(list,tuple)) or len(mapping)!=6
            or any(bit is not None and (type(bit)is not int or not 0<=bit<=4)for bit in mapping)):
        raise BindingError('unreviewed_set_piece_mapping')
    takers=[]
    for bit in mapping:
        candidates=[] if bit is None else [row['slot']for row in assignments if row['role_flags_raw']&(1<<bit)]
        if len(candidates)>1:
            raise BindingError('official_set_piece_taker_not_unique')
        takers.append(candidates[0]if candidates else UNSET)
    out['match_plan_settings']['set_piece_taker']=takers
    return out


def validate_payload(payload, team_id, selected_ids, coach_id):
    """Validate the concrete native-side shape, not match execution."""
    try:
        players=payload['player_list'];squad=payload['squad_data'];plan=squad['squad_gameplan']
        coach=payload['coach_data'];references=squad['player_list']
    except (KeyError,TypeError) as error:
        raise BindingError('incomplete_cpu_payload') from error
    if (payload.get('team_data',{}).get('base_team_id')!=team_id
            or not isinstance(players,list) or not 11<=len(players)<=40
            or len(players)!=len(selected_ids) or len(references)!=len(players)):
        raise BindingError('cpu_payload_team_or_roster_mismatch')
    expected=[player_identity(team_id,cid,slot)for slot,cid in enumerate(selected_ids)]
    if ([row.get('gameplayer_id')for row in players]!=expected
            or [row.get('gameplayer_id')for row in references]!=expected):
        raise BindingError('cpu_payload_reference_mismatch')
    if len({lineup_person_id(cid) for cid in selected_ids})!=len(players):
        raise BindingError('cpu_payload_repeats_a_person')
    for player in players:
        _parameters(player.get('parameters'))
        uniform=player.get('uniform_number')
        if type(uniform)is not int or not 1<=uniform<=256:
            raise BindingError('invalid_official_uniform_number')
    if (coach.get('coach_id')!=coach_identity(team_id,coach_id)
            or squad.get('coach')!=[dict(coach_id=coach_identity(team_id,coach_id))]):
        raise BindingError('cpu_coach_reference_mismatch')
    settings=plan.get('match_plan_settings',{})
    if settings.get('order')!=list(range(len(players)))+[UNSET]*(40-len(players)):
        raise BindingError('cpu_order_does_not_match_official_roster')
    if (not isinstance(settings.get('set_piece_taker'),list) or len(settings['set_piece_taker'])!=6
            or not isinstance(settings.get('df_overlap_setplay'),list) or len(settings['df_overlap_setplay'])!=3):
        raise BindingError('unknown_native_set_piece_shape')
    for field in ('set_piece_taker','df_overlap_setplay'):
        if any(type(value)is not int or value!=UNSET and not 0<=value<len(players)
               for value in settings.get(field,[])):
            raise BindingError('cpu_set_piece_reference_out_of_range')
    if type(settings.get('captain'))is not int or not 0<=settings['captain']<len(players):
        raise BindingError('cpu_captain_reference_out_of_range')
    if not isinstance(plan.get('formation'),list) or not plan['formation']:
        raise BindingError('cpu_formation_missing')
    for formation in plan['formation']:
        if (formation.get('use_multi_formation')!='NO'
                or formation.get('formation_offensive')!=formation.get('formation_defensive')
                or len(formation.get('formation_offensive',[]))!=11):
            raise BindingError('cpu_formation_not_reviewed_single_geometry')
    json.dumps(payload,allow_nan=False)
    return True


def match_roster(payload):
    """Project a full official mother roster into the native 23 match slots.

    Native 7a81658/7a81688 returns slot zero for indices >=23. Keep the
    original XI and first twelve substitutes; never feed extra slots to it.
    The 40-element plan order is a different native structure.
    """
    result=copy.deepcopy(payload)
    players=result['player_list']
    if not isinstance(players,list) or not 11<=len(players)<=40:
        raise BindingError('invalid_native_match_roster')
    for player in players:
        parameters=_parameters(player.get('parameters'))
        # Full vs-COM DTO parses this independent vector into Business+bc/c0;
        # its final 147-field writer replaces slots 61/62 from those enums.
        # Keep this response projection aligned without editing definitions.
        player['play_style']=copy.deepcopy(parameters[61:63])
    if len(players)<=23:
        return result
    result['player_list']=players[:23]
    squad=result['squad_data']
    squad['player_list']=squad['player_list'][:23]
    plan=squad['squad_gameplan'];settings=plan['match_plan_settings']
    settings['order']=[index if index==UNSET or 0<=index<23 else UNSET for index in settings['order']]
    for key in ('set_piece_taker','df_overlap_setplay'):
        settings[key]=[index if index==UNSET or 0<=index<23 else UNSET for index in settings[key]]
    if not 0<=settings['captain']<23:
        # Project fallback only when the official captain is outside the match
        # squad: first retained starting outfield player, never another card.
        formation=next(row for row in plan['formation'] if row.get('use_multi_formation')=='NO')
        settings['captain']=next((settings['order'][slot] for slot,row in enumerate(formation['formation_offensive'])
                                  if row['role']!=0 and settings['order'][slot]!=UNSET),settings['order'][0])
    return result


def build_team_binding(team_id, *, mode, roster, base_players, choices, selector,
                       tactics, coach, template, affiliation_resolver,
                       display_name, short_name='', set_piece_mapping=None):
    originals=roster.get('player_ids') if isinstance(roster,dict) else None
    assignments=tactics.get('official_roster_slots')if isinstance(tactics,dict)else None
    if (type(team_id)is not int or team_id<=0 or mode not in ('UCL','WORLD_CUP','EURO')
            or not isinstance(originals,list) or not 11<=len(originals)<=40):
        raise BindingError('missing_official_base_roster')
    if (not isinstance(assignments,list) or len(assignments)!=len(originals)
            or [row.get('slot')for row in assignments]!=list(range(len(originals)))
            or [int(row['player_id'])for row in assignments]!=originals
            or [row.get('sort_key_raw')for row in assignments[:11]]!=[slot*4 for slot in range(11)]):
        raise BindingError('official_assignment_order_not_verified')
    if any(type(row.get('shirt_number'))is not int or not 1<=row['shirt_number']<=256
           or type(row.get('role_flags_raw'))is not int or not 0<=row['role_flags_raw']<=63
           for row in assignments):
        raise BindingError('invalid_official_assignment_fields')
    if not isinstance(choices,list) or len(choices)!=len(originals):
        raise BindingError('missing_reviewed_card_choices')
    coach_id=int(roster.get('native_coach_id')or 0)
    if not isinstance(coach,dict) or (coach.get('coach_id')or{}).get('id')!=coach_id or coach_id<=0:
        raise BindingError('exact_team_coach_definition_missing')
    national=mode in ('WORLD_CUP','EURO')
    if bool(roster.get('national'))!=national:
        raise BindingError('cup_and_official_team_kind_mismatch')
    players=[];audit=[]
    for index,(original,choice,assignment)in enumerate(zip(originals,choices,assignments)):
        if choice.get('slot')!=index or int(choice.get('original_card_id',0))!=original:
            raise BindingError('reviewed_choices_changed_original_slots')
        selected=int(choice.get('card_id',0))
        if selected<=0 or selected & PERSON_MASK != original & PERSON_MASK:
            raise BindingError('selected_card_is_a_different_person')
        if choice.get('choice')=='original_standard':
            if selected!=original:
                raise BindingError('standard_fallback_not_original_card')
            base=base_players.get(str(original))
            if not isinstance(base,dict):
                raise BindingError('official_standard_parameters_missing')
            player=dict(gameplayer_id=player_identity(team_id,original,index),parameters=_parameters(base.get('parameters')),
                        initial_base_team_id=0 if national else team_id,
                        initial_base_national_team_id=team_id if national else 0)
            source='official_native_base_parameters'
        elif choice.get('choice')=='other_card':
            raw=selector.selected_payload(selected)
            player={key:copy.deepcopy(value)for key,value in raw.items()if not str(key).startswith('_')}
            player['parameters']=_parameters(player.get('parameters'))
            club,nation=affiliation_resolver(raw)
            if not national and (club!=team_id or nation==team_id):
                raise BindingError('selected_card_belongs_to_another_club')
            player['initial_base_team_id']=club
            player['initial_base_national_team_id']=nation
            source='reviewed_existing_nonstandard_definition'
        else:
            raise BindingError('unknown_card_choice_policy')
        player['gameplayer_id']=player_identity(team_id,selected,index)
        player['uniform_number']=assignment['shirt_number']
        players.append(player)
        audit.append(dict(slot=index,original_card_id=str(original),selected_card_id=str(selected),
                          choice=choice['choice'],source=source,parameters_sha256=digest(player['parameters'])))
    geometry=_geometry(tactics)
    manager=copy.deepcopy(coach)
    manager['coach_id']=coach_identity(team_id,coach_id)
    if not manager.get('initial_base_team_id'):
        manager['initial_base_team_id']=team_id
    plan=_gameplan(template,geometry,assignments,manager,set_piece_mapping=set_piece_mapping)
    # Only native structural wrappers are reused. Captured players, their
    # levels/skills/boosters, names and unrelated manager definitions are not.
    team_data=copy.deepcopy(template.get('team_data')or{})
    team_data.update(base_team_id=team_id,team_name=display_name,team_name_short=short_name)
    payload=dict(team_data=team_data,player_list=players,coach_data=manager,user_info=[],
        squad_data=dict(player_list=[dict(gameplayer_id=copy.deepcopy(row['gameplayer_id']),
                                         uniform_number=row['uniform_number'])for row in players],
                        coach=[dict(coach_id=coach_identity(team_id,coach_id))],squad_gameplan=plan),
        side='AWAY',cpu_level='NORMAL',msgid='CMD_GET_VSCOM_OPPONENT',result='NOERR')
    selected_ids=[row['gameplayer_id']['id']for row in players]
    validate_payload(payload,team_id,selected_ids,coach_id)
    source_count=len(players)
    payload=match_roster(payload)
    audit=audit[:len(payload['player_list'])]
    selected_ids=[row['gameplayer_id']['id'] for row in payload['player_list']]
    validate_payload(payload,team_id,selected_ids,coach_id)
    return dict(official_roster_verified=True,native_tactics_verified=True,
        selected_card_rule='highest_existing_eligible_overall',schema_validated=True,match_binding_ready=True,
        allowed_modes=['WORLD_CUP','EURO']if national else['UCL'],opponent=payload,card_choices=audit,
        verification=dict(scope='static_official_geometry_card_identity_and_native_json_layout',
            player_slot_alignment='inferred_from_official_assignment_first_eleven_sort_keys',
            set_piece_mapping_verified=set_piece_mapping is not None,
            level_cap_lookup_required=False,card_training_applied=False,device_verified=False,
            cpu_serial_scope='stable_cup_only_wire_references_never_owned'),
        provenance=dict(native_coach_id=str(coach_id),native_team_record_sha256=roster.get('native_record_sha256'),
                        tactics_keys=[row['key']for row in tactics['variants']],payload_sha256=digest(payload),
                        source_roster_count=source_count,native_match_roster_limit=23,
                        match_roster_policy='official_first_XI_then_first_twelve_substitutes'))
