"""Fill missing wire team IDs from the reviewed official manager data."""

import json
from functools import lru_cache
from pathlib import Path


DATA = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-coach-team-affiliations.json'
FIELD = 'initial_base_team_id'
# User-confirmed project metadata, not an official coach-table inference.
# The authored Argentina 2022 Scaloni omitted its team (zero). Do not alter
# the immutable author pack, owned coach instance, tactics or link-up slots.
PROJECT_TEAMS = {18563385626031: 50,18566069878916:101}


@lru_cache(maxsize=1)
def team_ids():
    if not DATA.is_file():
        return {}
    document = json.loads(DATA.read_text(encoding='utf-8'))
    entries = document.get('coach_team_ids')
    if document.get('schema') != 1 or not isinstance(entries, dict) or not entries:
        raise ValueError('invalid coach team affiliations')
    teams = {}
    for key, team_id in entries.items():
        coach_id = int(key)
        if (key != str(coach_id) or not 0 < coach_id < 2**63
                or type(team_id) is not int or not 0 < team_id < 2**31):
            raise ValueError('invalid coach or team ID in affiliations')
        teams[coach_id] = team_id
    return teams


def apply(coach):
    """Project an exact version's team without rewriting the stored coach."""
    if coach.get(FIELD) not in (None, 0):
        return coach
    identity = coach.get('coach_id')
    coach_id = identity.get('id') if isinstance(identity, dict) else identity
    team_id = (PROJECT_TEAMS.get(coach_id, team_ids().get(coach_id))
               if type(coach_id) is int else None)
    if team_id is None:
        return coach
    return {**coach, FIELD: team_id}
