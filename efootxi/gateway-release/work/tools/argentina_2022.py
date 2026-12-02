"""Exact Argentina 2022 author identities, durable grants and an independent box."""
from __future__ import annotations
import copy
import functools
import gzip
import hashlib
import json
from pathlib import Path

DATA_FILE=Path(__file__).resolve().parents[2]/'outputs/reference/efootxi-argentina-2022.json.gz'
PACK_KEY='argentina-2022-v1'
AGENT_ID=98011
COACH_ID=18563385626031
SOURCE='efootxi:diy:argentina-2022:v1'
BACKUP_REVISION='argentina-2022-v1'
AUTHOR_SHA='f19808377998d22614c1f1ed062c6dc0244043086eeb82af3aa1d55e45faf74e'
CARD_IDS=frozenset(('88932129805205','88932129828237','88932666699424','88932129762129',
 '90031909802226','88933740361803','90031909866196','90031909893401','88932129816269',
 '88932935112580','88932129810545','88932129819681','88932129818431','90031641337175',
 '88932129812984','88932129812408','88932129742613','88932129812496','88933203486342',
 '88933471924524','88932129813168','88932129761947','88932129743484'))

def validate(document):
    import diy_cards as diy
    import player_parameters
    if (not isinstance(document,dict) or document.get('schema')!=1
            or document.get('pack_key')!=PACK_KEY or document.get('agent_id')!=AGENT_ID
            or document.get('title')!='2022 阿根廷' or document.get('revision')!=diy.revision(document)
            or document.get('author_zip_sha256')!=AUTHOR_SHA
            or set(document.get('cards',{}))!=CARD_IDS):
        raise ValueError('invalid Argentina reviewed manifest identity')
    policy={'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),'cards':{}}
    for cid,row in document['cards'].items():
        p=row.get('payload',{});params=p.get('parameters',[]);facts=row.get('policy',[])
        code=int(cid)>>40&255
        if (code not in (80,81) or row.get('kind')!='Epic'
                or row.get('subtype')!=('BIG_TIME'if code==81 else 'EPIC')
                or row.get('native_card_type')!=(6 if code==81 else 5)
                or row.get('person_id')!=int(cid)&262143
                or p.get('gameplayer_id')!={'id':int(cid),'serial':0}
                or len(params)!=147 or any(type(v)is not int for v in params)
                or len(facts)!=7 or facts[0]!='Epic'
                or (p.get('level_info')or{}).get('level')!=1
                or p['level_info'].get('level_limit')!=facts[1]
                or facts[2:]!=[params[i]for i in (43,33,45,61,62)]
                or p.get('play_style')!=params[61:63]
                or p.get('initial_booster_id_list')!=params[144:147]
                or params[145:147]!=[136,0]
                or p.get('additional_skill_id') or p.get('additional_position')
                or not diy._sha(row.get('source_sha256')) or not diy._sha(row.get('training_sha256'))
                or not isinstance(row.get('author'),dict)
                or not isinstance(row.get('label'),list) or not row['label'][0]
                or not row.get('zh_name')):
            raise ValueError('incomplete Argentina exact card: '+cid)
        policy['cards'][cid]=facts
        motion=row.get('native_motion_source')or{}
        values=motion.get('parameters_51_60')
        if (not isinstance(values,list)or len(values)!=10 or values!=params[51:61]
                or p.get('_careerplan_base_parameters',[])[51:61]!=values
                or motion.get('template_card_id')!=(row['author'].get('spec')or{}).get('base_card_id')
                or motion.get('native_sha256')!='92e45b992879fd1ffb89a067fa693894e574934d674bd58c2b0ef6b554379548'
                or not diy._sha(motion.get('row_sha256'))):
            raise ValueError('Argentina native motion projection missing or inconsistent: '+cid)
    player_parameters.validate_policy(policy)
    covers=document.get('cover_card_ids',[])
    if len(covers)!=3 or len(set(covers))!=3 or not set(covers)<=CARD_IDS:
        raise ValueError('invalid Argentina cover identities')
    coach=document.get('coach',{});p=coach.get('payload',{})
    if (p.get('coach_id')!={'id':COACH_ID,'serial':0} or p.get('age')!=44
            or [p.get(k)for k in ('possession','short_counter','long_counter','side_attack','long_ball','overload')]
               !=[90,90,50,45,40,45] or p.get('ability_id')!=[20,15,8,33]
            or not diy._sha(coach.get('source_sha256')) or not isinstance(coach.get('author'),dict)):
        raise ValueError('invalid exact Scaloni coach/link definition')
    lineup=document.get('starter',{}).get('members',[])
    if len(lineup)!=23 or {row.get('card_id')for row in lineup}!=CARD_IDS:
        raise ValueError('Argentina starter must reference all exact twenty-three')
    return document

@functools.lru_cache(maxsize=1)
def load_data():
    if not DATA_FILE.exists():return None
    if DATA_FILE.stat().st_size>1024*1024:raise ValueError('Argentina compressed size limit')
    with gzip.open(DATA_FILE,'rb')as stream:raw=stream.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError('Argentina expanded size limit')
    return validate(json.loads(raw))

def extend_policy(base):
    import player_parameters
    import diy_feedback_balance
    data=diy_feedback_balance.definition(load_data())
    if data is None:return base
    out=dict(base,cards=dict(base['cards']),labels=dict(base.get('labels')or{}))
    for cid,row in data['cards'].items():
        if cid in out['cards'] and out['cards'][cid]!=row['policy']:
            raise ValueError('Argentina exact card policy collision: '+cid)
        if cid in out['labels'] and out['labels'][cid]!=row['label']:
            raise ValueError('Argentina exact label collision: '+cid)
        out['cards'][cid]=copy.deepcopy(row['policy']);out['labels'][cid]=copy.deepcopy(row['label'])
    return player_parameters.validate_policy(out)

def pending(conn):
    import diy_cards as diy
    import diy_feedback_balance
    data=diy_feedback_balance.definition(load_data())
    if data is None:return False
    return (not diy._table(conn,'efootxi_diy_versions') or not diy._table(conn,'managed_cards')
        or not conn.execute('SELECT 1 FROM efootxi_diy_versions WHERE revision=?',(data['revision'],)).fetchone()
        or any(not conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?',(cid,)).fetchone()for cid in CARD_IDS))

def _coach(conn,data):
    import diy_cards as diy
    row=data['coach'];definition=row['payload'];cid=str(COACH_ID)
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_grants('
                 'coach_id TEXT PRIMARY KEY,serial INTEGER NOT NULL,revision TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_catalogue('
                 'coach_id TEXT PRIMARY KEY,revision TEXT NOT NULL,payload TEXT NOT NULL,metadata TEXT NOT NULL)')
    existing=conn.execute('SELECT payload FROM efootxi_coach_catalogue WHERE coach_id=?',(cid,)).fetchone()
    if existing and json.loads(existing[0])!=definition:raise ValueError('Scaloni catalogue collision')
    receipt=conn.execute('SELECT serial FROM efootxi_coach_grants WHERE coach_id=?',(cid,)).fetchone()
    owned=conn.execute('SELECT serial FROM coaches WHERE coach_id=?',(COACH_ID,)).fetchall()
    if owned and not receipt:raise ValueError('Scaloni unregistered owned identity collision')
    conn.execute('INSERT OR IGNORE INTO efootxi_coach_catalogue VALUES(?,?,?,?)',
        (cid,data['revision'],diy.compact(definition),diy.compact(row)))
    if receipt:return {'gifted':0,'already_applied':True}
    serial=conn.execute('SELECT coalesce(max(serial),0)+1 FROM coaches').fetchone()[0]
    for table in ('efootxi_coach_grants','efootxi_coach_shop_receipts'):
        if diy._table(conn,table):
            serial=max(serial,conn.execute('SELECT coalesce(max(serial),0)+1 FROM '+table).fetchone()[0])
    if not 0<serial<2**63:raise ValueError('coach serial range exhausted')
    player=copy.deepcopy(definition);player['coach_id']['serial']=serial
    conn.execute('INSERT INTO coaches VALUES(?,?,?)',(COACH_ID,serial,diy.compact(player)))
    conn.execute('INSERT INTO efootxi_coach_grants VALUES(?,?,?)',(cid,serial,data['revision']))
    return {'gifted':1,'serial':serial,'already_applied':False}

def install(conn,*,fail_after=None):
    import diy_cards as diy
    import diy_feedback_balance
    original=load_data()
    if original is None:return {'available':False,'gifted':0,'already_applied':True}
    data=diy_feedback_balance.definition(original)
    return diy._install_reviewed(conn,data,source=SOURCE,fail_after=fail_after,balance_from=original,
                                 install_extras=lambda c:_coach(c,data))

def title(language):
    import editor_i18n
    data=load_data();names=data.get('title_translations',{})if data else {}
    code=editor_i18n.normalize(language)
    return names.get(code,names.get('en','2022 Argentina'))


def world_cup_opponent(template):
    """User-selected exact DIY CPU team; response copies only, no acquisition.

    Keep the 23 authored identities in order, with reviewed release balance.
    Quick Counter is the match plan's native style 1; the coach's original
    90/90/50/45/40/45 proficiencies and four ability slots stay unchanged.
    """
    import coach_affiliations
    import cup_opponent_bindings as binding
    import diy_feedback_balance
    data=diy_feedback_balance.definition(load_data())
    if data is None:raise ValueError('Argentina authored team is missing')
    team=50
    players=[]
    for slot,member in enumerate(data['starter']['members']):
        source=data['cards'][member['card_id']]['payload']
        player={k:copy.deepcopy(v)for k,v in source.items()if not str(k).startswith('_')}
        if player.get('initial_base_national_team_id')!=team:
            raise ValueError('Argentina authored card nationality differs')
        player['gameplayer_id']=binding.player_identity(team,int(member['card_id']),slot)
        player['uniform_number']=member['uniform_number']
        players.append(player)
    coach=coach_affiliations.apply(copy.deepcopy(data['coach']['payload']))
    coach['coach_id']=binding.coach_identity(team,COACH_ID)
    coach['team_style']=1  # Native TEAM_STYLE_SHORT_COUNTER, not PLAY_TEAM_STYLE enum.
    coordinates=((3,52),(11,64),(11,40),(13,88),(13,16),(21,52),
                 (27,71),(27,29),(41,84),(41,20),(43,52))
    geometry=[dict(role=member['role'],position_x=x,position_y=y)
              for member,(x,y)in zip(data['starter']['members'],coordinates)]
    assignments=[dict(slot=i,captain=i==8,role_flags_raw=0)for i in range(23)]
    plan=binding._gameplan(template,geometry,assignments,coach)
    plan['match_plan_settings']['set_piece_taker']=[8]*6
    team_data=copy.deepcopy(template['team_data'])
    team_data.update(base_team_id=team,team_name='Argentina',team_name_short='ARG')
    payload=dict(team_data=team_data,player_list=players,coach_data=coach,user_info=[],
        squad_data=dict(player_list=[dict(gameplayer_id=copy.deepcopy(p['gameplayer_id']),uniform_number=p['uniform_number'])for p in players],
            coach=[dict(coach_id=copy.deepcopy(coach['coach_id']))],squad_gameplan=plan),
        side='AWAY',cpu_level='NORMAL',msgid='CMD_GET_VSCOM_OPPONENT',result='NOERR')
    binding.validate_payload(payload,team,[int(m['card_id'])for m in data['starter']['members']],COACH_ID)
    return binding.match_roster(payload)


def install_starter_seed(conn,*,fresh_seed=False):
    """Build-time opt-in only. No startup/owned migration calls this function."""
    import club_store as store
    import player_identity
    import starter_team
    import diy_cards as diy
    if fresh_seed is not True or conn.in_transaction:
        raise ValueError('Argentina 2022 starter requires an isolated committed fresh seed')
    marker='efootxi_argentina_2022_factory_v1'
    if store.get_meta(conn,marker,'')=='1':return {'already_applied':True}
    data=load_data()
    if data is None:raise ValueError('Argentina factory definitions are missing')
    selected=[];report=[]
    for member in data['starter']['members']:
        cid=member['card_id']
        receipt=conn.execute('SELECT serial,status FROM efootxi_diy_gifts WHERE card_id=? AND pack_key=?',
                             (cid,PACK_KEY)).fetchone()
        if not receipt or receipt[1]!='granted':raise ValueError('exact Argentina factory gift is missing: '+cid)
        serial=receipt[0]
        if not conn.execute('SELECT 1 FROM gameplayers WHERE id=? AND serial=?',(int(cid),serial)).fetchone():
            raise ValueError('factory roster contains an absent owned identity')
        selected.append({'gameplayer_id':{'id':int(cid),'serial':serial},'uniform_number':member['uniform_number']})
        report.append(dict(member,serial=serial,name=data['cards'][cid]['label'][0]))
    coach=conn.execute('SELECT serial FROM efootxi_coach_grants WHERE coach_id=?',(str(COACH_ID),)).fetchone()
    if not coach or not conn.execute('SELECT 1 FROM coaches WHERE coach_id=? AND serial=?',(COACH_ID,coach[0])).fetchone():
        raise ValueError('exact Argentina factory Scaloni is missing')
    plans=store.squads(conn)
    if not plans:raise ValueError('factory requires the existing native gameplan schema')
    coordinates=((3,52),(11,64),(11,40),(13,88),(13,16),(21,52),
                 (27,71),(27,29),(41,84),(41,20),(43,52))
    formation=[{'role':m['role'],'position_x':x,'position_y':y}
               for m,(x,y)in zip(data['starter']['members'],coordinates)]
    base={'base_team_id':50,'base_team_license':'LICENSED','team_name':'Argentina','team_name_short':'ARG'}
    conn.execute('BEGIN IMMEDIATE')
    try:
        for plan in plans:
            plan['name']='Argentina 2022' if plan['squad_id']==1 else 'Argentina 2022 '+str(plan['squad_id'])
            plan['base_team']=[dict(base)]
            squad=plan['squad_data'];squad['player_list']=copy.deepcopy(selected)
            squad['coach']=[{'coach_id':{'id':COACH_ID,'serial':coach[0]}}]
            if 'coach' in plan:plan['coach']=copy.deepcopy(squad['coach'])
            gameplan=squad['squad_gameplan']
            for item in gameplan['formation']:
                item['formation_offensive']=copy.deepcopy(formation)
                item['formation_defensive']=copy.deepcopy(formation)
                item['team_style']=starter_team.POSSESSION_STYLE
                item['is_position_edited']=['YES','YES']
                item['use_multi_formation']='NO'
                for link in item.get('coach_link_data',[]):
                    link['link_member_Id']=255;link['key_member_Id']=255
            settings=gameplan['match_plan_settings']
            settings['order']=list(range(23))+[255]*17
            settings['captain']=8
            settings['set_piece_taker']=[8]*len(settings['set_piece_taker'])
            player_identity.validate_squad(conn,squad)
            store.save_squad(conn,plan)
        store.set_meta(conn,'base_team',diy.compact(base));store.set_meta(conn,'base_team_id','50')
        store.set_meta(conn,'main_squad_id','1');store.set_uniforms(conn,store.default_uniforms(50))
        store.set_meta(conn,marker,'1');store.set_meta(conn,starter_team.STYLE_MARKER,'1')
        conn.commit()
    except Exception:
        conn.rollback();raise
    return {'already_applied':False,'players':report,'plans':len(plans),'team_id':50,
            'coach_id':str(COACH_ID),'coach_age':44,'team_style':0,'team_style_name':'Possession Game',
            'possession_proficiency':90,'formation':'4-3-3'}
