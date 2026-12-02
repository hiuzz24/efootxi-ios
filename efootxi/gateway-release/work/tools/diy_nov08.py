"""Independent reviewed November DIY source definitions and durable grants.

Existing DIY26/Argentina23 definitions, owned records and receipts stay separate.
Author preview panels are provenance only; payloads always contain level-one
parameters. Gifts use the same native recommendation as prior DIY imports.
"""
from __future__ import annotations
import copy,functools,gzip,hashlib,json
from pathlib import Path

DATA_FILE=Path(__file__).resolve().parents[2]/'outputs/reference/efootxi-diy-20261108.json.gz'
PACK_KEY='diy-20261108-v1'
AGENT_ID=98021
COACH_ID=18566069878916
SOURCE='efootxi:diy:20261108:v1'
BACKUP_REVISION='diy-20261108-v1'
AUTHOR_SHA='1601e79c4fa62e57571ae168d7440df472ee1f46392e6abc8d7a8ed8516480e8'
RIVERA_SHA='f83eb32580510c232860d5fa764bf5c30ea4c6531054255b2a8d024e9b6cadce'
DAEI_SHA='8019412232ea8d6d63936e7dc55b3a2f8d67d20e0320f04697241cddaada504e'
DAEI_ID='90035937286968'
DAEI_PROFILE_SHA='e86e136f0ec1219bc8e6f2b7f3577c28dc4faeda9b698fe4f51ae89de2b9d10f'
DAEI_AUTHOR_PARAMETERS_SHA='635e53a29bc3dc208a2e2ac0ce63de07657001626c162afccc926000e2a17dd7'
DAEI_INNATE_SKILLS=(7,16,23,29,30,31,60,72)
CARD_IDS=frozenset(('89136409345806','89136409088426','89136409345906','89136409345907',
 '89136409345908','89136409345909','89136409345910','89136409345911','89136409345912',
 '89136409345913','89136409345004','90034863545140','90034594126992','90033789803313',
 '90034326674227','90034058238770','90035131980597','89037624970692','89037356445480',
 '89037893318839','89038161711530','90035668851511',DAEI_ID))
LEGACY_BT_IDS=frozenset(('90137136598468','90136868073256'))
MAX_BYTES=1024*1024
# Same full-CID author Player.bin rows, captured by the original normal-mode
# constructor. Only the explicitly pinned unrepresentable author fields are
# repaired; this is not a claim about all author intent or special-AI activation.
REPAIR_SLOTS=tuple(range(51,61))+tuple(range(63,70))
SCALAR_REPAIRS={
 '89136409345910':{50:(40,1)},
 '89136409345911':{50:(40,1)},
 '89136409345004':{49:(10,7),50:(40,1)}}
ENCODING_MAP_SHA='33717e80476e142a08c013108ff0712a00c0cd88ece0123f7351add54c3862e3'
# Normal-mode constructor fields DATA_PARAMETER_STAR / DATA_PARAMETER_COOL.
# The reproduced native map permits only 3 / 2 bits respectively. These values
# come from the same full-CID author row, not a clamp or an invented player stat.
SCALAR_BITS={49:[572,573,574],50:[446,447]}
REPAIR_PINS={
 '89136409345910':('ad043f0f242f315d67bfdfdcda71cbf12c660cbd00deccae0e3b3ba340feece3',
                  '7ef6091667a2b603a4b1edbc258e88b2d12c44af28a98b79d81a636dfd62f1ad'),
 '89136409345911':('27c2ef7dc96ae566c3d5cda3650c98b5e50f33a788b50cd9b17e6d83697ec3ba',
                  '662817b6dffa10923f1436d94ba91ed18c7e20e9209f0a05779fd092e705cd02'),
 '89136409345004':('360e91682868df9c885c30cd5f7545cbe56297aafa4d896e36457dd4e4c38e67',
                  'acea6386e8bf2b9580cec78a9c17582093ae34353263670c98217b7aeaf48d67')}
COM_NAMES=('trickster','mazing_run','speeding_bullet','incisive_run',
           'long_ball_expert','early_cross','long_ranger')
COM_WHITELISTS={
 '90034863545140':('mazing_run','speeding_bullet'),
 '90033789803313':('long_ball_expert',),
 '90034326674227':('trickster',),
 '90034058238770':(),
 '90035131980597':('trickster','long_ball_expert')}
AFFILIATION_AUDIT_SHA='81c6f32088fa4b00fc4533a000e2fc0704c05c0550ceb0f5434368bc58ba22d9'
AFFILIATION_CHANGES={
 '90034863545140':{'_nation_id':(236,144)},
 '90034326674227':{'_nation_id':(146,148)},
 '90034058238770':{'_nation_id':(215,7)},
 '90035131980597':{'_nation_id':(232,237),'initial_base_national_team_id':(0,17)},
 '90034594126992':{'initial_base_national_team_id':(0,45)}}
REQUESTED_MOTION_CID='89038161711530'
REQUESTED_MOTION_VALUES=(2,2,3,2,3,7,2,0,109,0)
REQUESTED_MOTION_AUTHOR_SHA='6960b78929117e2d264921d5781176c552ad480985c65057b874646e9672b0f6'
REQUESTED_MOTION_JSON_SHA='fa6860c25b85cfc1f74f65bb13fe641032a1aed5bb94e1e6d075a3b36cfd7a10'


def compact(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def digest(value):return hashlib.sha256(compact(value).encode('utf8')).hexdigest()
def revision(document):return digest({k:v for k,v in document.items()if k!='revision'})


def requested_motion_projection(cid,parameters,source_sha256):
    """User-requested CR motions only; author COM zero is never inheritance."""
    out=list(parameters)
    if cid!=REQUESTED_MOTION_CID:return out,None
    if (source_sha256!=REQUESTED_MOTION_JSON_SHA or len(out)!=147
            or digest(out)!=REQUESTED_MOTION_AUTHOR_SHA or out[51:61]!=[0]*10):
        raise ValueError('invalid requested CR motion author source')
    projection=dict(authority='user_explicit_2026-11-08_CR_signature_motions',
        source_card_id='17592186048938',
        source_cpk_sha256='cd60c12f98dea47d3cad22aa02ae4a40e4aadebe887652d0522229c04b2e3187',
        source_row_sha256='6096b9ad468f438e8392ea5cb3dff69098ee59fdf4719891ca18dc3b19927d8d',
        native_sha256='2cea0c85344d7d7f295aea1c2353621f02db78dbccd888a0a21a0508ac330659',
        source_constructor_parameters_sha256='a7862bdbc55e8b2b1c0eda433631f3fbad5ac5b665b2e87f641754193ebab8ef',
        source_json_sha256=source_sha256,original_author_parameters=list(out),
        original_author_parameters_sha256=REQUESTED_MOTION_AUTHOR_SHA,
        slots=list(range(51,61)),before=out[51:61],after=list(REQUESTED_MOTION_VALUES),
        COM_and_other_parameters_unchanged=True)
    out[51:61]=REQUESTED_MOTION_VALUES
    return out,projection


def daei_skill_projection(parameters,source_sha256):
    """Apply the author's explicit eight-skill list instead of stale template flags."""
    import player_skills
    before=list(parameters)
    if (source_sha256!=DAEI_PROFILE_SHA or len(before)!=147
            or digest(before)!=DAEI_AUTHOR_PARAMETERS_SHA):
        raise ValueError('invalid exact Daei author definition')
    after=list(before)
    for index in player_skills.PARAMETER_BY_SKILL.values():after[index]=0
    for skill in DAEI_INNATE_SKILLS:after[player_skills.PARAMETER_BY_SKILL[skill]]=1
    changed=[i for i,(old,new)in enumerate(zip(before,after))if old!=new]
    return after,dict(authority='exact_author_spec_innate_skills',source_profile_sha256=source_sha256,
        original_author_parameters=before,original_author_parameters_sha256=DAEI_AUTHOR_PARAMETERS_SHA,
        native_skill_ids=list(DAEI_INNATE_SKILLS),slots=changed,before=[before[i]for i in changed],
        after=[after[i]for i in changed],template_skill_cache_removed=True,
        abilities_COM_motions_boosters_unchanged=True)


def validate(document):
    import diy_cards as diy
    import argentina_2022
    import player_parameters
    if (not isinstance(document,dict)or document.get('schema')!=1
            or document.get('pack_key')!=PACK_KEY or document.get('agent_id')!=AGENT_ID
            or document.get('author_zip_sha256')!=AUTHOR_SHA
            or document.get('rivera_zip_sha256')!=RIVERA_SHA
            or document.get('daei_zip_sha256')!=DAEI_SHA
            or document.get('affiliation_evidence_sha256')!=AFFILIATION_AUDIT_SHA
            or digest(document.get('affiliation_native_evidence',{}))!=
                'eee2f3283ed88328bfa7756f8e0d2949c35fafe5acec245a8465c90df775da66'
            or document.get('revision')!=revision(document)
            or set(document.get('cards',{}))!=CARD_IDS
            or CARD_IDS&(diy.CARD_IDS|argentina_2022.CARD_IDS)):
        raise ValueError('invalid November DIY exact source identity')
    policy={'schema':1,'columns':list(player_parameters.POLICY_COLUMNS),'cards':{}}
    for cid,row in document['cards'].items():
        p=row.get('payload',{});a=p.get('parameters',[]);facts=row.get('policy',[])
        code=(int(cid)>>40)&255
        if (code not in(80,81)or row.get('kind')!='Epic'
                or row.get('subtype')!=('EPIC'if code==80 else'BIG_TIME')
                or row.get('native_card_type')!=(5 if code==80 else 6)
                or row.get('person_id')!=int(cid)&262143
                or p.get('gameplayer_id')!={'id':int(cid),'serial':0}
                or len(a)!=147 or any(type(v)is not int for v in a)
                or (p.get('level_info')or{}).get('level')!=1
                or len(facts)!=7 or facts[0]!='Epic'
                or facts[1]!=p['level_info']['level_limit']
                or facts[2:]!=[a[i]for i in(43,33,45,61,62)]
                or p.get('play_style')!=a[61:63]
                or p.get('initial_booster_id_list')!=a[144:147]
                or not 1<=a[144]<=255 or not 0<=a[145]<=1023 or a[146]!=0
                or p.get('additional_skill_id')or p.get('additional_position')
                or any(k.startswith('offline_')for k in p)
                or any(a[i]not in(0,1)for i in range(63,70))
                or any(p.get(k,0)!=0 for k in('games','goal','assist','red_card'))
                or not diy._sha(row.get('source_sha256'))or not diy._sha(row.get('training_sha256'))
                or not isinstance(row.get('label'),list)or len(row['label'])!=2
                or not row['label'][0]or not row.get('zh_name')or not isinstance(row.get('author'),dict)):
            raise ValueError('invalid November DIY level-one definition: '+cid)
        if (not 1<=p.get('default_rarity',0)<=5 or not 0<=a[0]<=12
                or any(not 0<=a[i]<=127 for i in set(range(14,33))|set(range(34,41)))):
            raise ValueError('invalid November DIY ability/rarity: '+cid)
        if cid in REPAIR_PINS:
            repair=row['author'].get('native_wire_repair',{})
            captured=repair.get('captured_parameters',[])
            if (repair.get('native_sha256')!='2cea0c85344d7d7f295aea1c2353621f02db78dbccd888a0a21a0508ac330659'
                    or repair.get('row_sha256')!=REPAIR_PINS[cid][0]
                    or len(captured)!=147 or digest(captured)!=REPAIR_PINS[cid][1]
                    or repair.get('before')!=[40]*17
                    or repair.get('slots')!=list(REPAIR_SLOTS)
                    or repair.get('source_json_sha256')!=row['source_sha256']
                    or not diy._sha(repair.get('audit_sha256'))
                    or any(a[i]!=captured[i]for i in REPAIR_SLOTS)):
                raise ValueError('invalid exact author wire repair: '+cid)
            expected={str(i):dict(before=before,after=after,bits=SCALAR_BITS[i])
                      for i,(before,after)in SCALAR_REPAIRS[cid].items()}
            if (repair.get('scalar_repairs')!=expected or repair.get('encoding_map_sha256')!=ENCODING_MAP_SHA
                    or any(a[i]!=after or captured[i]!=after for i,(_,after)in SCALAR_REPAIRS[cid].items())):
                raise ValueError('invalid exact author scalar repair: '+cid)
        if not 0<=a[49]<=7 or not 0<=a[50]<=3:
            raise ValueError('unrepresentable November DIY native scalar: '+cid)
        motion=row['author'].get('requested_motion_projection')
        if cid==REQUESTED_MOTION_CID:
            original=(motion or{}).get('original_author_parameters',[])
            projected,expected=requested_motion_projection(cid,original,row['source_sha256'])
            if motion!=expected or a!=projected:
                raise ValueError('invalid requested CR motion projection')
        elif motion is not None:
            raise ValueError('unexpected requested CR motion projection')
        if cid==DAEI_ID:
            projection=row['author'].get('declared_innate_skill_projection',{})
            original=projection.get('original_author_parameters',[])
            projected,expected=daei_skill_projection(original,row['source_sha256'])
            if (projection!=expected or a!=projected or '_skills'in p
                    or p.get('_nation_id')!=11 or p.get('initial_base_team_id')!=49207
                    or p.get('initial_base_national_team_id')!=0 or p.get('_league_id')!=192
                    or p['level_info']['level_limit']!=34 or a[144:]!=[36,136,0]):
                raise ValueError('invalid exact Daei projection')
        if cid in COM_WHITELISTS:
            projection=row['author'].get('standard_com_projection',{})
            declared=list(COM_WHITELISTS[cid]);after=[int(name in declared)for name in COM_NAMES]
            if (projection.get('declared')!=declared or projection.get('after')!=after
                    or projection.get('source_profile_sha256')!=row['source_sha256']
                    or len(projection.get('before',[]))!=7 or a[63:70]!=after):
                raise ValueError('invalid explicit author COM projection: '+cid)
        if cid in AFFILIATION_CHANGES:
            projection=row['author'].get('affiliation_projection',{})
            expected={key:dict(before=before,after=after)
                      for key,(before,after)in AFFILIATION_CHANGES[cid].items()}
            if (projection.get('changes')!=expected
                    or projection.get('source_profile_sha256')!=row['source_sha256']
                    or projection.get('evidence_sha256')!=AFFILIATION_AUDIT_SHA
                    or any(p.get(key)!=after for key,(_,after)in AFFILIATION_CHANGES[cid].items())):
                raise ValueError('invalid exact author affiliation projection: '+cid)
        policy['cards'][cid]=facts
    player_parameters.validate_policy(policy)
    covers=document.get('cover_card_ids',[])
    if len(covers)!=3 or len(set(covers))!=3 or not set(covers)<=CARD_IDS:
        raise ValueError('invalid November DIY covers')
    exclusive=document.get('exclusive_boosters',{})
    expected={'242':('89136409345806',8),'243':('89136409088426',5),
              '244':('89136409345907',8),'245':('89136409345912',4),
              '246':('89136409345004',4)}
    if set(exclusive)!=set(expected):raise ValueError('invalid November exclusive boosters')
    for bid,(owner,strength)in expected.items():
        row=exclusive[bid];attributes=row.get('attributes',[])
        if (row.get('exclusive_card_id')!=int(owner)or row.get('selectable')is not False
                or row.get('strength')!=strength or row.get('category')!=3
                or row.get('group_id')!=134 or row.get('type')!=0
                or row.get('native_name_branch')!='special-subtype'
                or len(attributes)!=26 or not any(attributes)
                or any(type(v)is not int or v not in(0,strength)for v in attributes)
                or document['cards'][owner]['payload']['initial_booster_id_list'][0]!=int(bid)):
            raise ValueError('invalid fixed November exclusive booster: '+bid)
    coach=document.get('coach',{});p=coach.get('payload',{})
    if (p.get('coach_id')!={'id':COACH_ID,'serial':0}
            or p.get('initial_base_team_id')!=101 or coach.get('replace_team_default')is not False
            or p.get('age')!=54 or p.get('ability_id')!=[31,16,17,10]
            or [p.get(k)for k in('possession','short_counter','long_counter','side_attack','long_ball','overload')]
                !=[90,90,50,45,40,90]or not diy._sha(coach.get('source_sha256'))):
        raise ValueError('invalid exact Wenger definition/affiliation')
    vvd=document['cards']['89037356445480']['payload']
    kane=document['cards']['89037893318839']['payload']
    rivera=document['cards']['90035668851511']['payload']
    if (vvd.get('initial_base_team_id')!=103 or vvd['initial_booster_id_list']!=[185,136,0]
            or vvd['parameters'][62]!=32 or kane.get('initial_base_team_id')!=0
            or kane.get('initial_base_national_team_id')!=5
            or [kane['parameters'][i]for i in(34,38)]!=[74,75]
            or kane['parameters'][120]!=1 or kane['parameters'][130]!=0
            or kane['parameters'][63:70]!=[0,0,0,1,0,1,0]
            or rivera['parameters'][63:70]!=[1,1,0,0,1,0,0]
            or rivera.get('initial_base_team_id')!=121 or rivera.get('initial_base_national_team_id')!=12
            or rivera.get('_nation_id')!=215 or rivera['initial_booster_id_list']!=[37,136,0]
            or rivera['level_info']['level_limit']!=34):
        raise ValueError('November exact team/skill/empty-booster constraint')
    return document


@functools.lru_cache(maxsize=1)
def load_data():
    if not DATA_FILE.is_file():return None
    if DATA_FILE.stat().st_size>MAX_BYTES:raise ValueError('November DIY compressed bound')
    with gzip.open(DATA_FILE,'rb')as stream:raw=stream.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('November DIY expanded bound')
    return validate(json.loads(raw))


def extend_policy(base):
    import player_parameters
    data=load_data()
    if data is None:return base
    out=dict(base,cards=dict(base['cards']),labels=dict(base.get('labels')or{}))
    for cid,row in data['cards'].items():
        if cid in out['cards']and out['cards'][cid]!=row['policy']:
            raise ValueError('November DIY policy collision: '+cid)
        if cid in out['labels']and out['labels'][cid]!=row['label']:
            raise ValueError('November DIY name collision: '+cid)
        out['cards'][cid]=copy.deepcopy(row['policy']);out['labels'][cid]=copy.deepcopy(row['label'])
    return player_parameters.validate_policy(out)


def pending(conn):
    import diy_cards as diy
    import diy_feedback_balance
    data=diy_feedback_balance.definition(load_data())
    if data is None:return False
    return (not diy._table(conn,'efootxi_diy_versions')or not diy._table(conn,'managed_cards')
        or not conn.execute('SELECT 1 FROM efootxi_diy_versions WHERE revision=?',(data['revision'],)).fetchone()
        or any(not conn.execute('SELECT 1 FROM managed_cards WHERE card_id=?',(cid,)).fetchone()for cid in CARD_IDS))


def approved_pool_extension(data,actual_ids,members):
    """The exact reviewed22 ->23 append keeps the same finite pool and ledgers."""
    if (data.get('pack_key')!=PACK_KEY or data.get('agent_id')!=AGENT_ID
            or set(actual_ids)!=CARD_IDS-{DAEI_ID} or set(members)!=CARD_IDS):return False
    import diy_feedback_balance
    return data==diy_feedback_balance.definition(load_data()) or data==validate(data)


def _extras(conn,data):
    import diy_cards as diy
    # These source predecessors were never in the reviewed formal seed. Do not
    # invent a migration, delete an owned object, or grant a second Epic copy.
    for table,key in(('gameplayers','id'),('warehouse','id'),('managed_cards','card_id'),
                     ('efootxi_released_players','id'),('efootxi_diy_gifts','card_id')):
        if diy._table(conn,table):
            marks=','.join('?'for _ in LEGACY_BT_IDS)
            if conn.execute('SELECT 1 FROM '+table+' WHERE '+key+' IN('+marks+') LIMIT 1',tuple(LEGACY_BT_IDS)).fetchone():
                raise ValueError('superseded November BT identity exists; reviewed migration required')
    definition=data['coach']['payload'];cid=str(COACH_ID)
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_grants('
                 'coach_id TEXT PRIMARY KEY,serial INTEGER NOT NULL,revision TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_catalogue('
                 'coach_id TEXT PRIMARY KEY,revision TEXT NOT NULL,payload TEXT NOT NULL,metadata TEXT NOT NULL)')
    old=conn.execute('SELECT payload FROM efootxi_coach_catalogue WHERE coach_id=?',(cid,)).fetchone()
    receipt=conn.execute('SELECT serial FROM efootxi_coach_grants WHERE coach_id=?',(cid,)).fetchone()
    owned=conn.execute('SELECT serial FROM coaches WHERE coach_id=?',(COACH_ID,)).fetchall()
    if old and json.loads(old[0])!=definition:raise ValueError('Wenger catalogue identity collision')
    if owned and not receipt:raise ValueError('Wenger unregistered owned identity collision')
    meta=dict(data['coach'],id=cid,source=SOURCE,native_verified=False)
    conn.execute('INSERT OR IGNORE INTO efootxi_coach_catalogue VALUES(?,?,?,?)',
        (cid,data['revision'],compact(definition),compact(meta)))
    if receipt:return {'gifted':0,'already_applied':True}
    serial=conn.execute('SELECT coalesce(max(serial),0)+1 FROM coaches').fetchone()[0]
    for table in('efootxi_coach_grants','efootxi_coach_shop_receipts'):
        if diy._table(conn,table):serial=max(serial,conn.execute('SELECT coalesce(max(serial),0)+1 FROM '+table).fetchone()[0])
    if not 0<serial<2**63:raise ValueError('coach serial range exhausted')
    player=copy.deepcopy(definition);player['coach_id']['serial']=serial
    conn.execute('INSERT INTO coaches VALUES(?,?,?)',(COACH_ID,serial,compact(player)))
    conn.execute('INSERT INTO efootxi_coach_grants VALUES(?,?,?)',(cid,serial,data['revision']))
    return {'gifted':1,'serial':serial,'already_applied':False}


def install(conn,*,fail_after=None):
    import diy_cards as diy
    import diy_feedback_balance
    original=load_data()
    if original is None:return {'available':False,'gifted':0,'already_applied':True}
    data=diy_feedback_balance.definition(original)
    return diy._install_reviewed(conn,data,source=SOURCE,fail_after=fail_after,balance_from=original,
                                 install_extras=lambda c:_extras(c,data))
