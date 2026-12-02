"""Recover V18's literal card profiles and reproduce its reviewed corrections.

Only literal construction opcodes and dict construction are accepted. No code
object from the donor is executed or imported.
"""
import copy, dis, json, marshal, sys, types
from pathlib import Path
WORK=Path(r'D:\Efootxi2027-iOS\review\v18-port-20261028')

def literal(code,start,end):
    stack=[];kwargs=();null=object();dict_tag=object()
    for op in dis.get_instructions(code):
        if not start<=op.offset<=end:continue
        kind=op.opname
        if kind=='EXTENDED_ARG':continue
        if kind=='LOAD_CONST':stack.append(op.argval)
        elif kind in ('BUILD_MAP','BUILD_LIST','BUILD_TUPLE'):
            n=2*op.arg if kind=='BUILD_MAP' else op.arg
            values=stack[-n:] if n else []
            if n:del stack[-n:]
            stack.append(dict(zip(values[::2],values[1::2])) if kind=='BUILD_MAP' else list(values) if kind=='BUILD_LIST' else tuple(values))
        elif kind=='BUILD_CONST_KEY_MAP':
            keys=stack.pop();values=stack[-op.arg:];del stack[-op.arg:]
            stack.append(dict(zip(keys,values)))
        elif kind=='MAP_ADD':
            value=stack.pop();key=stack.pop();stack[-op.arg][key]=value
        elif kind=='DICT_UPDATE':
            value=stack.pop();stack[-op.arg].update(value)
        elif kind=='LIST_EXTEND':
            value=stack.pop();stack[-op.arg].extend(value)
        elif kind=='PUSH_NULL':stack.append(null)
        elif kind=='LOAD_NAME':
            assert op.argval=='dict'
            stack.append(dict_tag)
        elif kind=='KW_NAMES':kwargs=code.co_consts[op.arg]
        elif kind=='CALL':
            values=stack[-op.arg:];del stack[-op.arg:]
            assert stack.pop() is dict_tag and stack.pop() is null
            assert len(kwargs)==len(values)
            stack.append(dict(zip(kwargs,values)));kwargs=()
        elif kind=='STORE_NAME':
            assert len(stack)==1
            return stack.pop()
        else:raise ValueError('Nonliteral opcode '+kind)
    raise ValueError('No literal result')

def main():
    sys.stdout.reconfigure(encoding='utf-8')
    outer=marshal.loads((WORK/'static-decrypted-v18/e227_card_extension.pyc').read_bytes()[16:])
    code=marshal.loads(next(x for x in outer.co_consts if isinstance(x,bytes)))
    definitions=literal(code,26,1672)
    rules=literal(code,5216,5430)
    skill_parameters=literal(code,5462,5974)
    skill_labels=literal(code,5976,6284)
    assert len(definitions)==len(rules)==9
    result={}
    for cid,original in definitions.items():
        player=copy.deepcopy(original);rule=rules[cid]
        for field in ('parameters','_careerplan_base_parameters','original_parameters'):
            if field not in player:continue
            values=player[field];assert len(values)==147
            for at in skill_parameters.values():values[at]=0
            for sid in rule['skills']:values[skill_parameters[sid]]=1
            if 'style' in rule:values[61:63]=[rule['style'],rule.get('defense_style',0)]
            if 'position' in rule:values[0]=rule['position']
            for at,delta in rule.get('deltas',{}).items():values[at]+=delta
        if 'style' in rule:player['play_style']=[rule['style'],rule.get('defense_style',0)]
        if 'name' in rule:
            for field in ('name','name_en','player_name'):
                if field in player:player[field]=rule['name']
        player['_skills']=[skill_labels[sid] for sid in rule['skills']]
        player['_e227_nine_profile_revision']='e227_nine_profiles_20261027_v2'
        assert len(rule['skills'])==10
        result[str(cid)]={'original':original,'rule':rule,'payload':player}
    out={'cards':result,'skill_parameters':skill_parameters,'skill_labels':skill_labels,
         'method':'Literal-only bytecode parser; correction reproduced from static disassembly, no donor execution'}
    (WORK/'v18-runtime-card-profiles.json').write_text(json.dumps(out,ensure_ascii=False,indent=1),encoding='utf-8')
    print(json.dumps({k:{'name':v['payload']['name'],'level':v['payload']['level_info'],'skills':v['payload']['_skills'],'style':v['payload']['play_style'],'boosters':v['payload']['initial_booster_id_list']} for k,v in result.items()},ensure_ascii=False,indent=2))

if __name__=='__main__':main()
